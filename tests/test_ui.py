import json
from datetime import timedelta

import pytest
from conftest import ITEMS, fake_client, item_text
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from craftplanner.app import self_test
from craftplanner.clipboard_watch import ClipboardWatcher
from craftplanner.prices import MANUAL_ITEMS, ManualPrices
from craftplanner.settings import Settings
from craftplanner.ui.main_window import MainWindow


@pytest.fixture
def window(db, tmp_path):
    app = QApplication.instance() or QApplication([])
    app.clipboard().clear()
    window = MainWindow(db, ClipboardWatcher(app.clipboard()), tmp_path, fake_client())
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


def wait_for_prices(window):
    window.prices.refresh(manual=True)
    for _ in range(100):
        QTest.qWait(20)
        if window.prices._job is None:
            return
    raise AssertionError("price fetch never finished")


def test_price_list_loads_and_filters(window):
    wait_for_prices(window)
    view = window.prices
    assert view.table.rowCount() == 3
    assert view.table.item(1, 0).text() == "Divine Orb" and view.table.item(1, 2).text() == "165"
    assert "1 Divine = 165 Exalted" in view.status.text()
    assert window.price_status.text().startswith("HC Conquerors of Wraeclast: prices ")
    assert "HC Conquerors of Wraeclast" in [view.league_box.itemText(i) for i in range(view.league_box.count())]
    view.search.setText("omen")
    assert [view.table.isRowHidden(r) for r in range(3)].count(False) == 1


def test_works_offline_from_cache(window, db, tmp_path):
    wait_for_prices(window)
    offline = MainWindow(db, ClipboardWatcher(window.watcher_app.clipboard()), tmp_path, fake_client(status=404))
    assert offline.prices.table.rowCount() == 3
    offline.prices.snapshot.checked_at -= timedelta(hours=3)
    wait_for_prices(offline)
    assert offline.prices.table.rowCount() == 3
    assert "Using saved prices from" in offline.prices.status.text()


def test_manual_price_is_saved_and_shown(window, tmp_path):
    wait_for_prices(window)
    view = window.prices
    row = MANUAL_ITEMS.index("Sovereign Alloy")
    view.manual_table.item(row, 1).setText("330")
    assert view.book.get("sovereign alloy").divine == 2
    assert ManualPrices.load(tmp_path).get("Sovereign Alloy").amount == 330
    view.manual_table.item(row, 1).setText("lots")
    assert view.manual_table.item(row, 1).text() == "330"
    view.manual_table.item(row, 1).setText("")
    assert view.book.get("Sovereign Alloy") is None


def test_settings_survive_a_restart(window, tmp_path):
    window.prices.thin_box.setValue(25)
    assert Settings.load(tmp_path).thin_market_units == 25


def pick(planner, search, tier):
    planner.search.setText(search)
    row = next(r for r in range(planner.mod_list.count()) if not planner.mod_list.item(r).isHidden())
    planner.mod_list.setCurrentRow(row)
    index = next(i for i in range(planner.tier_box.count()) if tier in planner.tier_box.itemText(i))
    planner.tier_box.setCurrentIndex(index)
    planner.add_button.click()


def test_plan_from_picker_to_routes(window):
    wait_for_prices(window)
    window.load_text(item_text("one_hand_sword_rare_phoenix_stinger"))
    planner = window.planner
    pick(planner, "prefix increased physical damage", "T1")
    QTest.qWait(80)
    assert planner.plan.routes and "one attempt" in planner.message.text()
    assert planner.tree.topLevelItemCount() == 1
    assert planner.tree.topLevelItem(0).child(0).text(1) == "1"  # one Exalted Orb
    route = planner.tree.topLevelItem(0).child(0)
    route.setExpanded(True)
    details = [route.child(0).child(i).text(0) for i in range(route.child(0).childCount())]
    assert route.child(0).isExpanded() and any("(poe.ninja HC Conquerors of Wraeclast, " in d for d in details)
    planner.target_list.setCurrentRow(0)
    planner._remove_target()
    QTest.qWait(80)
    assert planner.message.text() == "Pick at least one mod you want."


def test_unticking_a_mod_opens_up_routes(window):
    window.load_text(item_text("boots_str_rare_oblivion_sole_fractured"))
    planner = window.planner
    pick(planner, "prefix increased movement speed", "30%")
    QTest.qWait(80)
    assert not planner.plan.routes and "marked keep" in planner.message.text()
    row = next(r for r in range(planner.keep_list.count()) if "Movement" in planner.keep_list.item(r).text())
    planner.keep_list.item(row).setCheckState(Qt.CheckState.Unchecked)
    QTest.qWait(80)
    assert planner.plan.routes
    assert "price needed" in planner.tree.topLevelItem(0).child(0).text(1)


def test_corrupted_item_explains_itself(window):
    window.load_text(item_text("body_armour_dex_int_rare_onslaught_skin_desecrated_corrupted"))
    QTest.qWait(80)
    assert "corrupted" in window.planner.message.text() and window.planner.mod_list.count() == 0


def test_self_test_report(window, tmp_path):
    report = tmp_path / "report.json"
    assert self_test(window.watcher_app, report) == 0
    assert json.loads(report.read_text(encoding="utf-8"))["classes"] == 22


def test_ask_tab_uses_the_loaded_item(window):
    window.load_text(item_text("ring_rare_brood_finger"))
    window.ask.box.setText("omen of sinistral crystallisation with essence of the abyss <b>")
    QTest.keyClick(window.ask.box, Qt.Key.Key_Return)
    shown = window.ask.output.toPlainText()
    assert "Yes." in shown and "Brood Finger" in shown and "<b>" in shown
    assert window.ask.box.text() == ""
