"""Entry point: python -m craftplanner.app"""

import sys

from PySide6.QtWidgets import QApplication

from .clipboard_watch import ClipboardWatcher
from .moddb import default_db
from .paths import user_dir
from .prices import NinjaClient
from .ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    watcher = ClipboardWatcher(app.clipboard())
    window = MainWindow(default_db(), watcher, user_dir(), NinjaClient())
    window.show()
    window.prices.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
