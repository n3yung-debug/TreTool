import pytest
from conftest import ITEMS, item_text
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from craftplanner.clipboard_watch import ClipboardWatcher
from craftplanner.ui.main_window import MainWindow


@pytest.fixture
def window(db):
    app = QApplication.instance() or QApplication([])
    app.clipboard().clear()
    window = MainWindow(db, ClipboardWatcher(app.clipboard()))
    window.watcher_app = app
    yield window
    window.close()


def copy(window, text):
    window.watcher_app.clipboard().setText(text)
    QTest.qWait(150)


def test_copied_item_loads_and_other_text_is_ignored(window):
    copy(window, item_text("ring_rare_brood_finger"))
    assert window.item.name == "Brood Finger"
    copy(window, "just some chat text")
    assert window.item.name == "Brood Finger"


def test_listener_can_be_switched_off(window):
    window.listen.setChecked(False)
    copy(window, item_text("ring_rare_brood_finger"))
    assert window.item is None


def test_every_fixture_renders(window):
    for path in ITEMS.glob("*.txt"):
        window.load_text(path.read_text(encoding="utf-8"))
        assert window.item is not None and window.item.base in window.item_box.toPlainText()


def test_bad_paste_shows_a_message(window):
    window.load_text("nonsense")
    assert "Couldn't read that item" in window.item_box.toPlainText()
