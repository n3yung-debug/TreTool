"""Main window: item and routes, prices, settings."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QInputDialog,
    QLabel,
    QMainWindow,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..clipboard_watch import ClipboardWatcher
from ..item_parser import parse_item
from ..moddb import ModDb
from ..models import Item, ModKind
from ..prices import NinjaClient
from ..settings import Settings
from .item_view import item_html
from .plan_view import PlanView
from .price_view import PriceView

_HELP = "<p>Hover over an item in game and press Ctrl+Alt+C. It will show up here.</p>"
_ABOUT = f"""<p><b>PoE2 Craft Planner {__version__}</b></p>
<p>Modifier data: <a href="https://poe2db.tw">poe2db.tw</a>, CC BY-NC-SA 3.0.<br>
Prices: <a href="https://poe.ninja">poe.ninja</a>.</p>
<p>This app only reads the clipboard. It never touches the game.<br>
Not affiliated with Grinding Gear Games.</p>"""


class MainWindow(QMainWindow):
    def __init__(self, db: ModDb, watcher: ClipboardWatcher, folder: Path, client: NinjaClient):
        super().__init__()
        self.db = db
        self.folder = folder
        self.settings = Settings.load(folder)
        self.item: Item | None = None
        self.setWindowTitle("PoE2 Craft Planner")
        self.resize(1100, 850)

        self.item_box = QTextBrowser()
        self.item_box.setStyleSheet("background:#1b1b1f; color:#dddddd; font-size:13px;")
        self.item_box.setHtml(_HELP)
        paste = QPushButton("Paste item text…")
        paste.clicked.connect(self._paste)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.item_box)
        left_layout.addWidget(paste)

        self.prices = PriceView(self.settings, folder, client)
        self.planner = PlanView(db, self.settings, lambda: self.prices.book)
        self.prices.prices_changed.connect(self.planner.replan)
        top = QSplitter(Qt.Orientation.Horizontal)
        top.addWidget(left)
        top.addWidget(self.planner.picker)
        top.setSizes([520, 580])
        page = QSplitter(Qt.Orientation.Vertical)
        page.addWidget(top)
        page.addWidget(self.planner.routes)
        page.setSizes([530, 320])

        self.tabs = QTabWidget()
        self.tabs.addTab(page, "Item")
        self.tabs.addTab(self.prices, "Prices")
        self.tabs.addTab(self._settings_page(), "Settings")
        self.setCentralWidget(self.tabs)

        self.listen = QCheckBox("Watch clipboard")
        self.listen.setChecked(watcher.enabled)
        self.listen.toggled.connect(lambda on: setattr(watcher, "enabled", on))
        self.statusBar().addWidget(self.listen)
        self.price_status = QLabel(self.prices.summary())
        self.prices.status_changed.connect(self.price_status.setText)
        self.statusBar().addPermanentWidget(self.price_status)
        version = db.version
        self.statusBar().addPermanentWidget(
            QLabel(f"poe2db.tw data: game {version['game_version']}, {version['extracted']}")
        )
        watcher.item_copied.connect(self.load_text)

    def _settings_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.option_boxes: dict[str, QCheckBox] = {}
        for name, label in (
            ("always_on_top", "Keep this window on top"),
            ("include_bonded", "Include Bonded lines (needs Wisdom of the Maji or a Fox Idol)"),
            ("owns_greater_annulment", "I own an Omen of Greater Annulment"),
        ):
            box = QCheckBox(label)
            box.setChecked(getattr(self.settings, name))
            box.toggled.connect(lambda on, n=name: self._set_option(n, on))
            self.option_boxes[name] = box
            layout.addWidget(box)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.settings.always_on_top)
        layout.addWidget(QLabel("League, thin-market threshold and manual prices are on the Prices tab."))
        about = QLabel(_ABOUT)
        about.setOpenExternalLinks(True)
        layout.addWidget(about)
        layout.addStretch()
        return page

    def _set_option(self, name: str, on: bool) -> None:
        setattr(self.settings, name, on)
        self.settings.save(self.folder)
        if name == "always_on_top":
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
            self.show()  # changing the flag hides the window
        elif name == "include_bonded":
            self.planner.set_item(self.item)
        else:
            self.planner.replan()

    def _paste(self) -> None:
        text, accepted = QInputDialog.getMultiLineText(self, "Paste item text", "Item text:")
        if accepted:
            self.load_text(text)

    def load_text(self, text: str) -> None:
        try:
            item = parse_item(text, self.db)
        except Exception as error:  # a bad paste must never take the window down
            self.item = None
            self.item_box.setPlainText(f"Couldn't read that item.\n\n{error}")
            self.planner.set_item(None)
            return
        self.item = item
        sources = {}
        if item.data_class:
            mods = self.db.get(item.data_class)
            for mod in item.mods:
                if mod.kind is ModKind.RUNE:
                    sources[mod.text] = mods.socket_sources(mod.text, item.sockets)
        self.item_box.setHtml(item_html(item, sources))
        self.planner.set_item(item)
