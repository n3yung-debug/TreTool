"""Main window: the parsed item and the price list. Targets and routes come in Phase 3."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..clipboard_watch import ClipboardWatcher
from ..item_parser import parse_item
from ..moddb import ModDb
from ..models import Item, ModKind
from ..prices import NinjaClient
from ..settings import Settings
from .item_view import item_html
from .price_view import PriceView

_HELP = "<p>Hover over an item in game and press Ctrl+Alt+C. It will show up here.</p>"


class MainWindow(QMainWindow):
    def __init__(self, db: ModDb, watcher: ClipboardWatcher, folder: Path, client: NinjaClient):
        super().__init__()
        self.db = db
        self.folder = folder
        self.settings = Settings.load(folder)
        self.item: Item | None = None
        self.setWindowTitle("PoE2 Craft Planner")
        self.resize(900, 700)

        self.item_box = QTextBrowser()
        self.item_box.setStyleSheet("background:#1b1b1f; color:#dddddd; font-size:13px;")
        self.item_box.setHtml(_HELP)
        self.paste_box = QPlainTextEdit()
        self.paste_box.setPlaceholderText("Or paste an item's text here")
        read_button = QPushButton("Read pasted item")
        read_button.clicked.connect(lambda: self.load_text(self.paste_box.toPlainText()))

        right = QVBoxLayout()
        right.addWidget(self.paste_box)
        right.addWidget(read_button)
        layout = QHBoxLayout()
        layout.addWidget(self.item_box, 3)
        layout.addLayout(right, 2)
        item_page = QWidget()
        item_page.setLayout(layout)
        self.prices = PriceView(self.settings, folder, client)
        self.tabs = QTabWidget()
        self.tabs.addTab(item_page, "Item")
        self.tabs.addTab(self.prices, "Prices")
        self.setCentralWidget(self.tabs)

        self.listen = QCheckBox("Watch clipboard")
        self.listen.setChecked(watcher.enabled)
        self.listen.toggled.connect(lambda on: setattr(watcher, "enabled", on))
        self.on_top = QCheckBox("Always on top")
        self.on_top.setChecked(self.settings.always_on_top)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.settings.always_on_top)
        self.on_top.toggled.connect(self._set_on_top)
        version = db.version
        self.statusBar().addWidget(self.listen)
        self.statusBar().addWidget(self.on_top)
        self.price_status = QLabel(self.prices.summary())
        self.prices.status_changed.connect(self.price_status.setText)
        self.statusBar().addPermanentWidget(self.price_status)
        self.statusBar().addPermanentWidget(
            QLabel(f"poe2db.tw data: game {version['game_version']}, {version['extracted']}")
        )
        watcher.item_copied.connect(self.load_text)

    def _set_on_top(self, on: bool) -> None:
        self.settings.always_on_top = on
        self.settings.save(self.folder)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.show()  # changing the flag hides the window

    def load_text(self, text: str) -> None:
        try:
            item = parse_item(text, self.db)
        except Exception as error:  # a bad paste must never take the window down
            self.item = None
            self.item_box.setPlainText(f"Couldn't read that item.\n\n{error}")
            return
        self.item = item
        sources = {}
        if item.data_class:
            mods = self.db.get(item.data_class)
            for mod in item.mods:
                if mod.kind is ModKind.RUNE:
                    sources[mod.text] = mods.socket_sources(mod.text, item.sockets)
        self.item_box.setHtml(item_html(item, sources))
