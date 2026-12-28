"""Prices tab: league, live price list, and the manual price table."""

from datetime import UTC, date, datetime

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..prices import (
    MANUAL_ITEMS,
    MAX_AGE,
    ManualPrices,
    NinjaClient,
    PriceBook,
    PriceCache,
    PriceError,
    Snapshot,
    format_amount,
    refresh_due,
)
from ..settings import DEFAULT_LEAGUE, Settings


def local_time(moment: datetime) -> str:
    return moment.astimezone().strftime("%d %b %H:%M")


class _Signals(QObject):
    done = Signal(object, object, object)  # snapshot, leagues, error text


class _Fetch(QRunnable):
    def __init__(self, client: NinjaClient, league: str, previous: Snapshot | None, want_leagues: bool):
        super().__init__()
        self.signals = _Signals()
        self._work = (client, league, previous, want_leagues)

    def run(self) -> None:
        client, league, previous, want_leagues = self._work
        snapshot = leagues = error = None
        try:
            if want_leagues:
                leagues = client.leagues()
            snapshot = client.snapshot(league, previous)
        except PriceError as problem:
            error = str(problem)
        except Exception as problem:  # must always report back, or Refresh stays disabled
            error = f"unexpected problem: {problem}"
        self.signals.done.emit(snapshot, leagues, error)


class _Number(QTableWidgetItem):
    def __init__(self, text: str, value: float | None):
        super().__init__(text)
        self._value = -1.0 if value is None else value
        self.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def __lt__(self, other: QTableWidgetItem) -> bool:
        return self._value < other._value


class PriceView(QWidget):
    status_changed = Signal(str)
    prices_changed = Signal()

    def __init__(self, settings: Settings, folder, client: NinjaClient):
        super().__init__()
        self.settings = settings
        self.folder = folder
        self.client = client
        self.cache = PriceCache(folder)
        self.manual = ManualPrices.load(folder)
        self.snapshot = self.cache.load(settings.league)
        self.book = PriceBook(self.snapshot, self.manual)
        self.error: str | None = None
        self._last_try: datetime | None = None
        self._job: _Fetch | None = None
        self._have_leagues = False

        self.league_box = QComboBox()
        self.league_box.addItems(dict.fromkeys([settings.league, DEFAULT_LEAGUE]))
        self.league_box.currentTextChanged.connect(self._change_league)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(lambda: self.refresh(manual=True))
        self.thin_box = QDoubleSpinBox()
        self.thin_box.setDecimals(0)
        self.thin_box.setMaximum(1_000_000)
        self.thin_box.setValue(settings.thin_market_units)
        self.thin_box.valueChanged.connect(self._change_threshold)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search prices")
        self.search.textChanged.connect(self._filter)

        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Item", "Type", "Exalted", "Divine", "Units traded", "Source"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(3, Qt.SortOrder.DescendingOrder)

        top = QHBoxLayout()
        top.addWidget(QLabel("League"))
        top.addWidget(self.league_box, 1)
        top.addWidget(QLabel("Thin market below"))
        top.addWidget(self.thin_box)
        top.addWidget(self.refresh_button)
        live = QWidget()
        live_layout = QVBoxLayout(live)
        live_layout.addWidget(self.search)
        live_layout.addWidget(self.table)
        tabs = QTabWidget()
        tabs.addTab(live, "All prices")
        tabs.addTab(self._manual_tab(), "Manual prices")
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addWidget(tabs)

        self._timer = QTimer(self)
        self._timer.setInterval(60_000)
        self._timer.timeout.connect(self.tick)
        self._show()

    # --- fetching ---

    def start(self) -> None:
        self._timer.start()
        self.refresh()

    def tick(self) -> None:
        self.refresh()
        self._show_status()  # the age warning depends on the time

    def refresh(self, manual: bool = False) -> None:
        now = datetime.now(UTC)
        if self._job or not refresh_due(self.snapshot, self._last_try, now, manual):
            return
        self._last_try = now
        self.refresh_button.setEnabled(False)
        self._job = _Fetch(self.client, self.settings.league, self.snapshot, not self._have_leagues)
        self._job.setAutoDelete(False)
        self._job.signals.done.connect(self._fetched)
        self._show_status()
        QThreadPool.globalInstance().start(self._job)

    def _fetched(self, snapshot: Snapshot | None, leagues: list[str] | None, error: str | None) -> None:
        self._job = None
        self.refresh_button.setEnabled(True)
        if leagues:
            self._have_leagues = True
            self.league_box.blockSignals(True)
            self.league_box.clear()
            self.league_box.addItems(dict.fromkeys([*leagues, self.settings.league]))
            self.league_box.setCurrentText(self.settings.league)
            self.league_box.blockSignals(False)
        if snapshot:
            self.cache.save(snapshot)
        if snapshot and snapshot.league != self.settings.league:
            self._last_try = None  # the league was changed while this was loading
            self.refresh()
            return
        self.error = error
        if snapshot:
            self.snapshot = snapshot
        self._show()

    # --- user changes ---

    def _change_league(self, league: str) -> None:
        self.settings.league = league
        self.settings.save(self.folder)
        self.snapshot = self.cache.load(league)
        self.error = None
        self._last_try = None
        self._show()
        self.refresh()

    def _change_threshold(self, value: float) -> None:
        self.settings.thin_market_units = value
        self.settings.save(self.folder)
        self._show()

    # --- display ---

    def _show(self) -> None:
        self.book = PriceBook(self.snapshot, self.manual)
        self.table.setSortingEnabled(False)
        prices = self.book.all()
        self.table.setRowCount(len(prices))
        for row, price in enumerate(prices):
            thin = price.is_thin(self.settings.thin_market_units)
            source = (
                f"manual price, entered {price.as_of:%d %b %Y}"
                if price.source == "manual"
                else f"poe.ninja, {local_time(price.as_of)}"
            )
            exalted = self.book.exalted(price)
            cells = [
                QTableWidgetItem(price.name),
                QTableWidgetItem(price.category),
                _Number(format_amount(exalted), exalted),
                _Number(format_amount(price.divine), price.divine),
                _Number("" if price.units is None else f"{price.units:,.0f}", price.units),
                QTableWidgetItem(source + (" · thin market, may be off" if thin else "")),
            ]
            for column, cell in enumerate(cells):
                if thin:
                    cell.setForeground(Qt.GlobalColor.darkYellow)
                self.table.setItem(row, column, cell)
        self.table.setSortingEnabled(True)
        self._filter()
        self._show_status()
        self.prices_changed.emit()

    def _filter(self) -> None:
        needle = self.search.text().strip().lower()
        for row in range(self.table.rowCount()):
            self.table.setRowHidden(row, needle not in self.table.item(row, 0).text().lower())

    def _show_status(self) -> None:
        snapshot = self.snapshot
        if snapshot:
            text = (
                f"Prices from {local_time(snapshot.checked_at)} · "
                f"1 Divine = {format_amount(snapshot.exalted_per_divine)} Exalted"
            )
            if self.error:
                text = f"⚠ {self.error}. Using saved prices from {local_time(snapshot.checked_at)}."
            elif datetime.now(UTC) - snapshot.checked_at > 2 * MAX_AGE:
                text = "⚠ These are old. " + text
            if snapshot.failed:
                text += f" · ⚠ couldn't update: {', '.join(snapshot.failed)}"
        else:
            text = f"⚠ No prices yet: {self.error}." if self.error else "No prices yet."
        if self._job:
            text += " · updating…"
        self.status.setText(text)
        self.status_changed.emit(self.summary())

    def summary(self) -> str:
        """Short version for the status bar."""
        if not self.snapshot:
            return f"{self.settings.league}: no prices yet"
        old = self.error or datetime.now(UTC) - self.snapshot.checked_at > 2 * MAX_AGE
        return f"{'⚠ ' if old else ''}{self.settings.league}: prices {local_time(self.snapshot.checked_at)}"

    # --- manual prices ---

    def _manual_tab(self) -> QWidget:
        self.manual_table = QTableWidget(0, 4)
        self.manual_table.setHorizontalHeaderLabels(["Item", "Price", "Currency", "Entered"])
        self.manual_table.verticalHeader().hide()
        self.manual_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        extra = [e.name for e in self.manual.entries if e.name not in MANUAL_ITEMS]
        for name in (*MANUAL_ITEMS, *extra):
            self._add_manual_row(name)
        self.manual_table.cellChanged.connect(self._manual_edited)

        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText("Add another item, e.g. a Bloodvial")
        add = QPushButton("Add")
        add.clicked.connect(self._add_manual_item)
        self.new_name.returnPressed.connect(self._add_manual_item)
        row = QHBoxLayout()
        row.addWidget(self.new_name)
        row.addWidget(add)
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel("For items poe.ninja doesn't list. Clear a price to remove it.")
        layout.addWidget(note)
        layout.addWidget(self.manual_table)
        layout.addLayout(row)
        return page

    def _add_manual_row(self, name: str) -> None:
        entry = self.manual.get(name)
        row = self.manual_table.rowCount()
        self.manual_table.blockSignals(True)
        self.manual_table.insertRow(row)
        label = QTableWidgetItem(name)
        date_cell = QTableWidgetItem(f"{entry.entered:%d %b %Y}" if entry else "")
        for cell in (label, date_cell):
            cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
        self.manual_table.setItem(row, 0, label)
        self.manual_table.setItem(row, 1, QTableWidgetItem(f"{entry.amount:g}" if entry else ""))
        currency = QComboBox()
        currency.addItems(["exalted", "divine"])
        currency.setCurrentText(entry.currency if entry else "exalted")
        currency.currentTextChanged.connect(lambda _, r=row: self._manual_edited(r, 1))
        self.manual_table.setCellWidget(row, 2, currency)
        self.manual_table.setItem(row, 3, date_cell)
        self.manual_table.blockSignals(False)

    def _add_manual_item(self) -> None:
        name = self.new_name.text().strip()
        names = [self.manual_table.item(r, 0).text().lower() for r in range(self.manual_table.rowCount())]
        if not name:
            return
        if name.lower() not in names:
            self._add_manual_row(name)
            names.append(name.lower())
        self.new_name.clear()
        self.manual_table.setCurrentCell(names.index(name.lower()), 1)

    def _manual_edited(self, row: int, column: int) -> None:
        if column != 1:
            return
        name = self.manual_table.item(row, 0).text()
        cell = self.manual_table.item(row, 1)
        try:
            amount = float(cell.text().replace(",", ".")) if cell.text().strip() else None
            valid = amount is None or 0 < amount < float("inf")
        except ValueError:
            valid = False
        self.manual_table.blockSignals(True)
        if valid:
            today = date.today()
            self.manual.set(name, amount, self.manual_table.cellWidget(row, 2).currentText(), today)
            self.manual.save(self.folder)
            self.manual_table.item(row, 3).setText("" if amount is None else f"{today:%d %b %Y}")
        else:  # put the saved price back
            entry = self.manual.get(name)
            cell.setText(f"{entry.amount:g}" if entry else "")
        self.manual_table.blockSignals(False)
        if valid:
            self._show()
