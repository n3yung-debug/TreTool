"""Every real item copy must parse to exactly what the game says."""

import pytest
from conftest import ITEMS, item_text

from craftplanner.item_parser import parse_item
from craftplanner.models import ModKind, Side
from craftplanner.rules import open_slots

# stem: (class, name, base, rarity, item level, data class, open prefixes, open suffixes,
#        [(side, name, tier, flags)]) with flags f=fractured c=crafted d=desecrated u=unrevealed
EXPECTED = {
    "amulet_rare_grim_rosary_breach_catalyst_fractured": (
        "Amulets", "Grim Rosary", "Bloodstone Amulet", "Rare", 82, "Amulets", 0, 0,
        [("p", "Breachlord's", 1, "fc"), ("p", "Girded", 2, ""), ("p", "Mirage's", 1, ""),
         ("s", "of Battle", 1, ""), ("s", "of the Kaleidoscope", 4, ""), ("s", "of the Sage", 3, "")]),
    "amulet_rare_rift_pendant_crafted_desecrated": (
        "Amulets", "Rift Pendant", "Crimson Amulet", "Rare", 80, "Amulets", 0, 0,
        [("p", "Strong-Willed", 6, "d"), ("p", "Buttressed", 4, ""), ("p", "Essences", 1, "c"),
         ("s", "of the Falcon", 5, ""), ("s", "of the Lion", 5, ""), ("s", "of Battle", 1, "")]),
    "belt_rare_agony_leash_crafted_desecrated": (
        "Belts", "Agony Leash", "Linen Belt", "Rare", 82, "Belts", 0, 0,
        [("p", "Fecund", 3, ""), ("p", "Studded", 9, ""), ("p", "Verisium", 1, "c"),
         ("s", "of the Furnace", 4, ""), ("s", "of the Ice", 2, ""), ("s", "of the Storm", 6, "d")]),
    "body_armour_dex_int_rare_onslaught_skin_desecrated_corrupted": (
        "Body Armours", "Onslaught Skin", "Assassin Garb", "Rare", 82, "Body_Armours_dex_int", 0, 0,
        [("p", "Stalker's", 1, "d"), ("p", "Ephemeral", 5, "d"), ("p", "Banshee's", 1, "d"),
         ("s", "of the Furnace", 4, "d"), ("s", "of the Ice", 2, "d"), ("s", "of the Thunderhead", 5, "d")]),
    "boots_str_rare_grim_tread_crafted_unrevealed": (
        "Boots", "Grim Tread", "Trimmed Greaves", "Rare", 28, "Boots_str", 0, 0,
        [("p", "Hale", 9, ""), ("p", "Lacquered", 7, ""), ("s", "of the Narwhal", 6, ""),
         ("s", "of the Bear", 6, ""), ("s", "of the Maelstrom", 3, "c"), ("p", "Veiled", None, "du")]),
    "boots_str_rare_oblivion_sole_fractured": (
        "Boots", "Oblivion Sole", "Bulwark Greaves", "Rare", 80, "Boots_str", 0, 0,
        [("p", "Virile", 2, ""), ("p", "Gazelle's", 3, ""), ("p", "Lobstered", 5, ""),
         ("s", "of the Gorilla", 4, "f"), ("s", "of the Yeti", 5, ""), ("s", "of Magma", 2, "")]),
    "jewel_emerald_rare_vivid_desire": (
        "Jewels", "Vivid Desire", "Emerald", "Rare", 71, "Emerald", 0, 0,
        [("p", "Evasive", 1, ""), ("p", "Perforating", 1, ""),
         ("s", "of Potency", 1, ""), ("s", "of Tracking", 1, "")]),
    "jewel_ruby_magic_haemorrhaging": (
        "Jewels", None, "Ruby", "Magic", 81, "Ruby", 0, 0,
        [("p", "Haemorrhaging", 1, ""), ("s", "of Confidence", 1, "")]),
    "one_hand_sword_rare_phoenix_stinger": (
        "One Hand Swords", "Phoenix Stinger", "Dark Blade", "Rare", 83, "One_Hand_Swords", 2, 0,
        [("p", "Overpowering", 2, ""), ("s", "of the Vampire", 1, ""),
         ("s", "of Valour", 3, ""), ("s", "of War", 1, "")]),
    "one_hand_sword_unique_benevolence_twice_corrupted": (
        "One Hand Swords", "Benevolence", "Commander Sword", "Unique", 79, "One_Hand_Swords", 0, 0, []),
    "ring_rare_brood_finger": (
        "Rings", "Brood Finger", "Topaz Ring", "Rare", 81, "Rings", 0, 0,
        [("p", "Chalybeous", 4, ""), ("p", "Hoarder's", 1, ""), ("p", "Hunter's", 2, ""),
         ("s", "of the Remora", 1, ""), ("s", "of Magma", 2, ""), ("s", "of the Polar Bear", 3, "")]),
    "tower_shield_magic_studded_blacksteel": (
        "Tower Shields", None, "Blacksteel Tower Shield", "Magic", 65, None, 0, 0,
        [("p", "Studded", 9, ""), ("s", "of the Yeti", 5, "")]),
}  # fmt: skip


def test_every_fixture_has_expectations():
    assert {p.name.removesuffix(".advanced.txt") for p in ITEMS.glob("*.txt")} == set(EXPECTED)


@pytest.mark.parametrize("stem", EXPECTED)
def test_fixture(stem, db):
    item = parse_item(item_text(stem), db)
    item_class, name, base, rarity, level, data_class, prefixes, suffixes, mods = EXPECTED[stem]
    assert (item.item_class, item.name, item.base, item.rarity) == (item_class, name, base, rarity)
    assert (item.item_level, item.data_class, item.advanced) == (level, data_class, True)
    explicit = [m for m in item.mods if m.kind is ModKind.EXPLICIT]
    flags = (("f", "fractured"), ("c", "crafted"), ("d", "desecrated"), ("u", "unrevealed"))
    assert [
        (m.side.value[0], m.name, m.tier, "".join(c for c, attr in flags if getattr(m, attr))) for m in explicit
    ] == mods
    assert (open_slots(item, Side.PREFIX), open_slots(item, Side.SUFFIX)) == (prefixes, suffixes)
    if data_class:
        assert item.warnings == []
        assert all(m.matches or m.unrevealed for m in explicit)
    else:
        assert len(item.warnings) == 1 and "isn't covered" in item.warnings[0]
    assert all(m.lines for m in item.mods)


def load(stem, db):
    return parse_item(item_text(stem), db)


def test_twice_corrupted_unique(db):
    item = load("one_hand_sword_unique_benevolence_twice_corrupted", db)
    assert item.corruptions == 2
    assert [m.kind.value for m in item.mods] == ["corruption", "rune", "implicit"] + ["unique"] * 4
    roll = item.mods[0].rolls[0]
    assert (roll.value, roll.low, roll.high) == (16, 20, 10)  # range runs high to low
    assert item.granted_skills == ["Level 18 Tear Through Reality"]
    assert item.required_attributes == {"Str": 36, "Dex": 52}
    assert len(item.other_text) == 4  # flavour text, not mods
    assert (item.quality, item.sockets) == (20, 1)


def test_fractured_boots(db):
    item = load("boots_str_rare_oblivion_sole_fractured", db)
    assert item.fractured and item.corruptions == 0
    assert item.note == "~b/o 4 divine"
    assert item.properties == {"Armour": "424 (augmented)"}


def test_hybrid_mod_is_one_mod_with_three_lines(db):
    item = load("body_armour_dex_int_rare_onslaught_skin_desecrated_corrupted", db)
    mod = next(m for m in item.mods if m.name == "Stalker's")
    assert len(mod.lines) == 3 and [r.value for r in mod.rolls] == [47, 15, 40]
    assert mod.matches[0].section == "Base"  # desecrated mods can come from the normal pool
    assert item.corruptions == 1


def test_crafted_mods_are_identified_from_their_text(db):
    cases = {
        "amulet_rare_rift_pendant_crafted_desecrated": "Perfect Essence of Enhancement",
        "amulet_rare_grim_rosary_breach_catalyst_fractured": "Essence of the Breach",
        "belt_rare_agony_leash_crafted_desecrated": "Sovereign Alloy",
        "boots_str_rare_grim_tread_crafted_unrevealed": "Greater Essence of Grounding",
    }
    for stem, source in cases.items():
        mod = next(m for m in load(stem, db).mods if m.crafted)
        assert {ref.name for ref in mod.matches} == {source}


def test_catalyst_quality_scaling_and_enchant(db):
    item = load("amulet_rare_grim_rosary_breach_catalyst_fractured", db)
    assert (item.quality, item.quality_type) == (34, "Attack Modifiers")
    battle = next(m for m in item.mods if m.name == "of Battle")
    assert battle.scaling_percent == 34 and battle.rolls[0].value == 3 and battle.tags == ["Attack"]
    assert [m.text for m in item.mods if m.kind is ModKind.ENCHANT] == ["Allocates Lay Siege"]


def test_jewel_usage_text_is_not_a_mod(db):
    item = load("jewel_ruby_magic_haemorrhaging", db)
    assert len(item.mods) == 2 and item.other_text[0].startswith("Place into")
