"""Target picker, keep list and routes table."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import rules
from ..moddb import ModDb
from ..models import Item, ModKind, Side
from ..planner import Plan, Route, Target, TargetFamily, make_plan, target_families
from ..prices import PriceBook, format_amount
from ..settings import Settings

_SIDE_NAME = {Side.PREFIX: "Prefix", Side.SUFFIX: "Suffix", None: "Socket"}


class PlanView:
    """Owns two widgets: `picker` (right of the item) and `routes` (below it)."""

    def __init__(self, db: ModDb, settings: Settings, get_book):
        self.db = db
        self.settings = settings
        self.get_book = get_book  # current PriceBook, asked for at planning time
        self.item: Item | None = None
        self.families: list[TargetFamily] = []
        self.targets: list[Target] = []
        self.plan = Plan([])

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search mods, e.g. melee skills")
        self.search.textChanged.connect(self._filter)
        self.mod_list = QListWidget()
        self.mod_list.currentItemChanged.connect(lambda *_: self._show_tiers())
        self.mod_list.itemDoubleClicked.connect(lambda *_: self._add())
        self.tier_box = QComboBox()
        self.add_button = QPushButton("Add target")
        self.add_button.clicked.connect(self._add)
        self.target_list = QListWidget()
        self.target_list.setMaximumHeight(90)
        self.target_list.itemDoubleClicked.connect(lambda *_: self._remove_target())
        remove = QPushButton("Remove target")
        remove.clicked.connect(self._remove_target)
        self.keep_list = QListWidget()
        self.keep_list.setMaximumHeight(130)
        self.keep_list.itemChanged.connect(lambda *_: self.replan())

        self.picker = QWidget()
        layout = QVBoxLayout(self.picker)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Mods this item can get"))
        layout.addWidget(self.search)
        layout.addWidget(self.mod_list, 1)
        layout.addWidget(QLabel("Minimum tier"))
        layout.addWidget(self.tier_box)
        layout.addWidget(self.add_button)
        row = QHBoxLayout()
        row.addWidget(QLabel("What you want"))
        row.addStretch()
        row.addWidget(remove)
        layout.addLayout(row)
        layout.addWidget(self.target_list)
        layout.addWidget(QLabel("Keep these (untick any you're willing to lose)"))
        layout.addWidget(self.keep_list)

        self.message = QLabel("Copy an item, then pick the mods you want.")
        self.message.setWordWrap(True)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Route", "Exalted", "Divine", "Type", "Steps"])
        self.tree.setWordWrap(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.itemExpanded.connect(self._open_steps)
        self.routes = QWidget()
        below = QVBoxLayout(self.routes)
        below.setContentsMargins(0, 0, 0, 0)
        below.addWidget(self.message)
        below.addWidget(self.tree)

        # Ticking several boxes quickly should plan once.
        self._soon = QTimer(self.routes)
        self._soon.setSingleShot(True)
        self._soon.setInterval(30)
        self._soon.timeout.connect(self.plan_now)

    # --- item ---

    def set_item(self, item: Item | None) -> None:
        # Re-copying the item after a craft keeps the targets that still apply to its class.
        wanted = self.targets if self.item and item and item.data_class == self.item.data_class else []
        self.item = item
        usable = item is not None and item.item_level is not None and rules.blocked_reason(item) is None
        self.families = (
            target_families(self.db.get(item.data_class), item.item_level, self.settings.include_bonded)
            if usable
            else []
        )
        by_key = {(f.side, f.template): f for f in self.families}
        self.targets = [
            Target(by_key[key], t.minimum) for t in wanted if (key := (t.family.side, t.family.template)) in by_key
        ]
        self.families.sort(key=lambda f: ({Side.PREFIX: 0, Side.SUFFIX: 1, None: 2}[f.side], f.template))
        self.mod_list.clear()
        for family in self.families:
            label = family.template.replace("##", "#").replace("#", "x")
            entry = QListWidgetItem(f"{_SIDE_NAME[family.side]}: {label}")
            entry.setData(Qt.ItemDataRole.UserRole, family)
            self.mod_list.addItem(entry)
        self._filter()

        self.keep_list.blockSignals(True)
        self.keep_list.clear()
        for index, mod in enumerate(item.mods if usable else []):
            if mod.kind is not ModKind.EXPLICIT:
                continue
            text = "Unrevealed desecrated mod" if mod.unrevealed else " / ".join(mod.lines)
            entry = QListWidgetItem(f"{_SIDE_NAME[mod.side]}: {text}" + (" (fractured)" if mod.fractured else ""))
            entry.setData(Qt.ItemDataRole.UserRole, index)
            entry.setCheckState(Qt.CheckState.Checked)
            if mod.fractured:  # can't be lost, so there is nothing to decide
                entry.setFlags(entry.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.keep_list.addItem(entry)
        self.keep_list.blockSignals(False)
        self._show_targets()

    # --- targets ---

    def _filter(self) -> None:
        words = self.search.text().lower().split()
        for row in range(self.mod_list.count()):
            entry = self.mod_list.item(row)
            entry.setHidden(not all(w in entry.text().lower() for w in words))

    def _family(self) -> TargetFamily | None:
        entry = self.mod_list.currentItem()
        return entry.data(Qt.ItemDataRole.UserRole) if entry else None

    def _show_tiers(self) -> None:
        self.tier_box.clear()
        if family := self._family():
            for label, tier in family.options():
                self.tier_box.addItem(label, tier)

    def _add(self) -> None:
        family = self._family()
        if family and self.tier_box.currentIndex() >= 0:
            self.add_target(Target(family, self.tier_box.currentData()))

    def add_target(self, target: Target) -> None:
        same = (target.family.side, target.family.template)
        self.targets = [t for t in self.targets if (t.family.side, t.family.template) != same] + [target]
        self._show_targets()

    def _remove_target(self) -> None:
        row = self.target_list.currentRow()
        if row >= 0:
            del self.targets[row]
            self._show_targets()

    def _show_targets(self) -> None:
        self.target_list.clear()
        self.target_list.addItems([f"{_SIDE_NAME[t.side]}: {t.text} or better" for t in self.targets])
        self.replan()

    # --- planning ---

    def kept(self) -> list[int]:
        entries = [self.keep_list.item(row) for row in range(self.keep_list.count())]
        return [e.data(Qt.ItemDataRole.UserRole) for e in entries if e.checkState() is Qt.CheckState.Checked]

    def replan(self) -> None:
        self._soon.start()

    def plan_now(self) -> None:
        self._soon.stop()
        self.tree.clear()
        if self.item is None:
            self.plan = Plan([])
            self.message.setText("Copy an item, then pick the mods you want.")
            return
        book = self.get_book()
        owns = self.settings.owns_greater_annulment
        self.plan = make_plan(self.item, self.targets, self.kept(), self.db.get, book, owns)
        if self.plan.message:
            self.message.setText(self.plan.message)
            return
        sure = sum(r.guaranteed for r in self.plan.routes)
        gambles = len(self.plan.routes) - sure
        self.message.setText(
            f"{sure} guaranteed, {gambles} with gambles. Gamble costs are for one attempt at each step: "
            "success odds are unknown (no published weights)."
        )
        for title, routes in (
            ("Guaranteed routes: total cost", [r for r in self.plan.routes if r.guaranteed]),
            ("Routes with gambles: cost per attempt", [r for r in self.plan.routes if not r.guaranteed]),
        ):
            if routes:
                header = QTreeWidgetItem([title])
                font = header.font(0)
                font.setBold(True)
                header.setFont(0, font)
                self.tree.addTopLevelItem(header)
                for route in routes:
                    header.addChild(self._route_row(route, book))
                header.setExpanded(True)

    @staticmethod
    def _open_steps(row: QTreeWidgetItem) -> None:
        """Opening a route shows every step's details, using the full width."""
        if row.parent() is None:
            return
        for index in range(row.childCount()):
            child = row.child(index)
            child.setExpanded(True)
            if not child.childCount():
                child.setFirstColumnSpanned(True)

    def _route_row(self, route: Route, book: PriceBook) -> QTreeWidgetItem:
        kind = "guaranteed" if route.guaranteed else "gamble"
        if route.risky:
            kind += " ⚠ risk"
        if route.unpriced:
            exalted = divine = "price needed"
        else:
            exalted = format_amount(route.divine * book.exalted_per_divine)
            divine = format_amount(route.divine)
        row = QTreeWidgetItem(["  →  ".join(s.title for s in route.steps), exalted, divine, kind, str(len(route.steps))])
        for number, step in enumerate(route.steps, 1):
            child = QTreeWidgetItem([f"{number}. {step.title}", "", "", "guaranteed" if step.guaranteed else "gamble"])
            row.addChild(child)
            lines = [step.detail]
            if step.risks:
                lines.append(f"⚠ RISK: could destroy {', '.join(step.risks)}.")
            lines += step.notes
            lines += [self._price_line(name, book) for name in step.uses]
            for line in lines:
                child.addChild(QTreeWidgetItem([line]))
        return row

    def _price_line(self, name: str, book: PriceBook) -> str:
        price = book.get(name)
        if price is None:
            return f"{name}: price needed. Add it under Prices > Manual prices."
        if price.source == "manual":
            source = f"manual price {price.as_of:%d %b %Y}"
        else:
            source = f"poe.ninja {self.settings.league}, {price.as_of.astimezone():%d %b %H:%M}"
        thin = " · thin market, may be off" if price.is_thin(self.settings.thin_market_units) else ""
        return f"{name}: {format_amount(book.exalted(price))} ex / {format_amount(price.divine)} div ({source}){thin}"
