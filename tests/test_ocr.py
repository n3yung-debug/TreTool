"""Screenshots. The image and OCR texts here are made up: no real game screenshot was available."""

import sys
from pathlib import Path

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from craftplanner.item_parser import parse_item
from craftplanner.models import Side
from craftplanner.ocr import OcrError, compose, correct_line, fix_numbers, join_rows, make_draft, read_image
from craftplanner.ui.screenshot_dialog import ScreenshotDialog

IMAGE = Path(__file__).parent / "fixtures" / "screens" / "made_up_ring.png"
MISREAD = [
    "Brood Finger", "Topaz Ring", "Ring", "Requires: Level 56", "Item Leve1: 8l", "+2l% to Lightning Resistance",
    "+lll to maximurn Mana", "+287 to Accuracy Ratlng", "+38 % to Fire Resistance", "+35% to Co1d Resistance", "Xq zz9",
]  # fmt: skip


@pytest.mark.parametrize(
    ("raw", "fixed"),
    [
        ("+l3l to maximum Life", "+131 to maximum Life"),
        ("4S% increased Armour", "45% increased Armour"),
        ("+ 38 % to Fire Resistance", "+38% to Fire Resistance"),
        ("131(120—139)", "131(120-139)"),
        ("Leech 7.29% of Physical", "Leech 7.29% of Physical"),
        ("Socketed Items I like", "Socketed Items I like"),
        ("Break Bone", "Break Bone"),
    ],
)
def test_fix_numbers(raw, fixed):
    assert fix_numbers(raw) == fixed


def test_only_wording_is_corrected():
    known = {"+#% to Cold Resistance", "+#% to Fire Resistance"}
    assert correct_line("+35% to Co1d Reslstance", known) == ("+35% to Cold Resistance", True)
    assert correct_line("+999% to Cold Resistance", known) == ("+999% to Cold Resistance", True)
    assert correct_line("something else entirely", known) == ("something else entirely", False)


def test_words_on_one_row_are_joined():
    words = [(10, 8, 90, "Life"), (11, 8, 5, "+75"), (30, 8, 5, "Next")]
    assert join_rows(words) == ["+75 Life", "Next"]


def test_draft_from_misread_text(db):
    draft = make_draft(MISREAD, db)
    assert (draft.data_class, draft.name, draft.base, draft.item_level) == ("Rings", "Brood Finger", "Topaz Ring", 81)
    assert draft.mods[:5] == [
        "+21% to Lightning Resistance", "+111 to maximum Mana", "+287 to Accuracy Rating",
        "+38% to Fire Resistance", "+35% to Cold Resistance",
    ]  # fmt: skip
    assert draft.unsure == ["Xq zz9"]


def test_composed_text_parses(db):
    draft = make_draft(MISREAD[:-1], db)
    draft.mods[0] += " (implicit)"
    draft.mods[-1] += " (fractured)"
    item = parse_item(compose(draft), db)
    assert (item.base, item.item_level, item.data_class) == ("Topaz Ring", 81, "Rings")
    assert [(m.side, m.tier) for m in item.mods if m.side] == [
        (Side.PREFIX, 4), (Side.PREFIX, 2), (Side.SUFFIX, 2), (Side.SUFFIX, 3),
    ]  # fmt: skip
    assert item.mods[-1].fractured


def test_side_hint_settles_an_unclear_mod(db):
    draft = make_draft(["Topaz Ring", "Item Level: 81", "16% increased Rarity of Items found"], db, "Rings")
    assert parse_item(compose(draft), db).mods[0].side is None
    draft.mods = ["16% increased Rarity of Items found (prefix)"]
    mod = parse_item(compose(draft), db).mods[0]
    assert (mod.side, mod.name) == (Side.PREFIX, "Hoarder's")


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["Boots", "Armour: 424"], "Boots_str"),
        (["Body Armour", "Evasion Rating: 10", "Energy Shield: 5"], "Body_Armours_dex_int"),
        (["Vivid Desire", "Emerald"], "Emerald"),
        (["One Hand Mace"], "One_Hand_Maces"),
        (["Boots", "Evasion Rating: 10"], None),  # not covered
        (["Bow"], None),
    ],
)
def test_class_guess(db, lines, expected):
    assert make_draft(lines, db).data_class == expected


def test_every_class_survives_compose(db):
    for stem in db.classes:
        draft = make_draft(["Some Base", "Item Level: 80"], db, stem)
        assert parse_item(compose(draft), db).data_class == stem


def test_dialog_needs_type_and_level(db):
    app = QApplication.instance() or QApplication([])
    dialog = ScreenshotDialog(QImage(str(IMAGE)), ["Topaz Ring", "+38% to Fire Resistance"], db)
    assert app and not dialog.ok.isEnabled()
    dialog.class_box.setCurrentIndex(dialog.class_box.findData("Rings"))
    dialog.level_box.setValue(81)
    assert dialog.ok.isEnabled()
    assert parse_item(dialog.item_text(), db).mods[0].tier == 2


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has OCR")
def test_other_systems_say_so():
    with pytest.raises(OcrError, match="only works on Windows"):
        read_image(QImage(str(IMAGE)))


@pytest.mark.skipif(sys.platform != "win32", reason="needs Windows OCR")
def test_windows_ocr_reads_the_sample(db):
    lines = read_image(QImage(str(IMAGE)))
    print(lines)
    draft = make_draft(lines, db)
    assert (draft.data_class, draft.item_level) == ("Rings", 81), lines
    assert "+38% to Fire Resistance" in draft.mods and "+287 to Accuracy Rating" in draft.mods, lines
