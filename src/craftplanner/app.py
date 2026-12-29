"""Entry point: python -m craftplanner.app

With --self-test FILE [IMAGE] it loads everything once without showing a window, writes what it found
to FILE and exits, reading IMAGE with OCR too if given. The packaging workflow uses this to prove the built exe works.
"""

import json
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QMessageBox

from . import __version__
from .clipboard_watch import ClipboardWatcher
from .moddb import default_db
from .ocr import read_image
from .paths import user_dir
from .planner import target_families
from .prices import NinjaClient
from .ui.main_window import MainWindow

_SAMPLE = """Item Class: Rings
Rarity: Rare
Self Test
Topaz Ring
--------
Item Level: 81
--------
{ Suffix Modifier "of Magma" (Tier: 2) — Elemental, Fire, Resistance }
+38(36-40)% to Fire Resistance
"""


def _report_crash(kind, error, trace) -> None:
    """A windowed exe has no console, so keep the details in a file and tell the user."""
    text = "".join(traceback.format_exception(kind, error, trace))
    log = user_dir() / "error.log"
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as file:
            file.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S} version {__version__}\n{text}\n")
    except OSError:
        pass
    if QApplication.instance():
        QMessageBox.critical(None, "PoE2 Craft Planner", f"Something went wrong: {error}\n\nDetails: {log}")


def self_test(app: QApplication, output: Path, image: Path | None = None) -> int:
    try:
        db = default_db()
        with tempfile.TemporaryDirectory() as folder:
            window = MainWindow(db, ClipboardWatcher(app.clipboard()), Path(folder), NinjaClient())
            window.load_text(_SAMPLE)
            tiers = sum(len(ladder.tiers) for name in db.classes for ladder in db.get(name).ladders)
            report = {
                "ok": window.item is not None and window.item.mods[0].matches != [] and len(db.classes) == 22,
                "version": __version__,
                "game_version": db.version["game_version"],
                "classes": len(db.classes),
                "tiers": tiers,
                "targets": len(target_families(db.get("Rings"), 81)),
                "frozen": getattr(sys, "frozen", False),
            }
        if image:
            report["ocr_lines"] = read_image(QImage(str(image)))
            report["ok"] = report["ok"] and bool(report["ocr_lines"])
    except Exception:
        report = {"ok": False, "error": traceback.format_exc()}
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["ok"] else 1


def main() -> int:
    app = QApplication(sys.argv)
    if len(sys.argv) in (3, 4) and sys.argv[1] == "--self-test":
        return self_test(app, *map(Path, sys.argv[2:]))
    sys.excepthook = _report_crash
    watcher = ClipboardWatcher(app.clipboard())
    window = MainWindow(default_db(), watcher, user_dir(), NinjaClient())
    window.show()
    window.prices.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
