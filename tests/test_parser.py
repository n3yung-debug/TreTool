"""Parser cases with no real copy behind them.

The plain (header-less) texts are made by stripping headers from real copies. No genuine plain
copy has been seen: Nick's client gives the advanced text for Ctrl+C too.
"""

import re

import pytest
from conftest import item_text

from craftplanner.item_parser import NotAnItem, looks_like_item, parse_item
from craftplanner.models import ModKind, Side
from craftplanner.rules import open_slots, slot_cap


def plain(stem: str) -> str:
    text = re.sub(r"^\{ (Prefix|Suffix|Fractured|Desecrated|Crafted).*\}\n", "", item_text(stem), flags=re.M)
    text = re.sub(r"^\{ Implicit.*\}\n(.*)$", r"\1 (implicit)", text, flags=re.M)
    return re.sub(r"(\d)\(-?[\d.]+-[\d.]+\)", r"\1", text)


@pytest.mark.parametrize("text", ["", "hello", "Rarity: Rare", "see Item Class: Rings\nRarity: Rare"])
def test_ignores_other_clipboard_text(text):
    assert not looks_like_item(text)
    with pytest.raises(NotAnItem):
        parse_item(text)


def test_currency_is_rejected_cleanly():
    with pytest.raises(NotAnItem, match="Currency"):
        parse_item("Item Class: Stackable Currency\nRarity: Currency\nExalted Orb\n--------\nStack Size: 1/20")


def test_windows_line_endings(db):
    text = item_text("ring_rare_brood_finger")
    assert parse_item(text.replace("\n", "\r\n"), db) == parse_item(text, db)


def test_plain_copy_infers_sides_and_tiers(db):
    stem = "ring_rare_brood_finger"
    item, real = parse_item(plain(stem), db), parse_item(item_text(stem), db)
    assert not item.advanced
    # Rings can roll item rarity as a prefix or a suffix, so plain text can't settle that one.
    [unclear] = [m for m in item.mods if m.ambiguous]
    assert unclear.text == "16% increased Rarity of Items found"
    assert {ref.side for ref in unclear.matches} == {Side.PREFIX, Side.SUFFIX}
    assert open_slots(item, Side.SUFFIX) is None
    assert "Ctrl+Alt+C" in item.warnings[0]
    placed = {m.text: (m.side, m.name, m.tier) for m in item.mods if m.side}
    assert len(placed) == 5
    by_name = {m.name: m for m in real.mods if m.side}
    assert all((by_name[name].side, by_name[name].tier) == (side, tier) for side, name, tier in placed.values())


def test_plain_copy_flags_unknown_text(db):
    text = plain("ring_rare_brood_finger").replace("+38% to Fire Resistance", "+38% to Unknown Thing")
    unknown = next(m for m in parse_item(text, db).mods if "Unknown" in m.text)
    assert unknown.ambiguous and unknown.side is None and unknown.matches == []


def test_plain_hybrid_lines_stay_together(db):
    text = plain("body_armour_dex_int_rare_onslaught_skin_desecrated_corrupted")
    item = parse_item(text, db)
    assert [len(m.lines) for m in item.mods if m.kind is ModKind.EXPLICIT] == [3, 1, 2, 1, 1, 1]


def test_plain_magic_jewel_finds_its_base(db):
    item = parse_item(plain("jewel_ruby_magic_haemorrhaging"), db)
    assert (item.base, item.data_class) == ("Ruby", "Ruby")


def test_normal_item(db):
    item = parse_item("Item Class: Rings\nRarity: Normal\nSuperior Topaz Ring\n--------\nItem Level: 80", db)
    assert (item.base, item.mods, item.data_class) == ("Topaz Ring", [], "Rings")


def test_unfamiliar_header_warns(db):
    text = item_text("ring_rare_brood_finger").replace("{ Prefix Modifier \"Hoarder's\"", "{ Odd Modifier \"Hoarder's\"")
    assert any("Unfamiliar modifier header" in w for w in parse_item(text, db).warnings)


def test_contempt_opens_a_slot_on_the_other_side(db):
    text = item_text("jewel_emerald_rare_vivid_desire").replace(
        '{ Prefix Modifier "Evasive" (Tier: 1) — Evasion }\n18(12-18)% increased Evasion Rating',
        '{ Fractured Crafted Prefix Modifier "Contempt" (Tier: 1) }\n+1 Suffix Modifier allowed',
    )
    item = parse_item(text, db)
    assert (slot_cap(item, Side.PREFIX), slot_cap(item, Side.SUFFIX)) == (2, 3)
    assert open_slots(item, Side.SUFFIX) == 1
    crafted = next(m for m in item.mods if m.crafted)
    assert {ref.name for ref in crafted.matches} == {"Potent Liquid Contempt"}
