"""Watches the clipboard for copied items. Read-only: it never sends input anywhere."""

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QClipboard

from .item_parser import looks_like_item


class ClipboardWatcher(QObject):
    item_copied = Signal(str)

    def __init__(self, clipboard: QClipboard, parent: QObject | None = None):
        super().__init__(parent)
        self.enabled = True
        self._clipboard = clipboard
        # One copy can fire dataChanged several times, and Windows may still have the
        # clipboard locked on the first. Wait for it to settle, then read once.
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(50)
        self._settle.timeout.connect(self._read)
        clipboard.dataChanged.connect(self._settle.start)

    def _read(self) -> None:
        if not self.enabled:
            return
        text = self._clipboard.text()
        if looks_like_item(text):
            self.item_copied.emit(text)
