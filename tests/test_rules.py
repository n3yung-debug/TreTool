"""One or more tests per rule in Section 6 of the spec."""

import pytest
from conftest import item_text

from craftplanner import rules
from craftplanner.item_parser import parse_item
from craftplanner.models import Rarity, Side
from craftplanner.planner import target_families

P, S = Side.PREFIX, Side.SUFFIX
RARE, MAGIC = Rarity.RARE, Rarity.MAGIC


@pytest.mark.parametrize(
    ("rarity", "base", "jewel", "caps"),
    [
        (MAGIC, "Topaz Ring", False, (1, 1)),
        (RARE, "Topaz Ring", False, (3, 3)),
        (RARE, "Emerald", True, (2, 2)),
        (RARE, "Gloam Ring", False, (2, 4)),
        (RARE, "Tenebrous Ring", False, (1, 5)),
        (RARE, "Dusk Ring", False, (4, 2)),
        (Rarity.NORMAL, "Topaz Ring", False, (0, 0)),
    ],
)
def test_rule_1_slots(rarity, base, jewel, caps):
    assert (rules.base_cap(rarity, base, jewel, P), rules.base_cap(rarity, base, jewel, S)) == caps


def test_rule_1_extra_suffix(db):
    text = item_text("boots_str_rare_oblivion_sole_fractured").replace("+75 to maximum Life", "+1 Suffix Modifier allowed")
    item = parse_item(text, db)
    assert (rules.slot_cap(item, S), rules.open_slots(item, S)) == (4, 1)


def test_rule_2_item_level():
    assert rules.tier_can_roll(81, 81) and not rules.tier_can_roll(82, 81)
    assert not rules.tier_can_roll(41, 81, floor=50)


def test_rule_3_side_omens_need_both_sides():
    assert rules.side_omen_useful({P, S})
    assert not rules.side_omen_useful({S}) and not rules.side_omen_useful([])


def test_rule_4_one_crafted_mod(db):
    assert rules.can_add_crafted(0) and not rules.can_add_crafted(1)
    assert rules.can_add_crafted(1, cap=2)
    boots = item_text("boots_str_rare_oblivion_sole_fractured")
    assert rules.crafted_cap(parse_item(boots, db)) == 1
    assert rules.crafted_cap(parse_item(boots.replace("+75 to maximum Life", rules.EXTRA_CRAFTED), db)) == 2


def test_rule_5_essence_makes_room_on_its_own_side():
    assert rules.replaced_sides(S, new_side_open=False, removable={P, S}) == {S}
    assert rules.replaced_sides(S, new_side_open=True, removable={P, S}) == {P, S}


def test_rule_6_lockouts():
    assert rules.can_reforge(RARE, any_fractured=False) and not rules.can_reforge(RARE, any_fractured=True)
    assert not rules.can_fracture(desecrated=True, any_fractured=False)
    assert not rules.can_remove(fractured=True)


def test_rule_7_bones():
    kinds = {c: rules.bone_kind(c) for c in ("Two_Hand_Swords", "Boots_str", "Rings", "Belts", "Ruby")}
    assert list(kinds.values()) == ["Jawbone", "Rib", "Collarbone", "Collarbone", "Cranium"]
    assert "Gnawed Rib" in dict(rules.bones("Boots_str", 64)) and "Gnawed Rib" not in dict(rules.bones("Boots_str", 65))
    assert not rules.can_desecrate(RARE, already_desecrated=True) and not rules.can_desecrate(MAGIC, False)
    assert rules.lord_omen("Amulets", ["ulaman"]) == "Omen of the Sovereign"
    assert rules.lord_omen("Boots_str", ["ulaman"]) is None


def test_rule_7_lord_mods_need_item_level_65(db):
    for name in db.classes:
        low, high = target_families(db.get(name), 64), target_families(db.get(name), 65)
        lords = [[l for f in found for l, _ in f.sources if l.section == "Desecrated Modifiers"] for found in (low, high)]
        assert lords[0] == [] and lords[1], name


def test_rule_8_socket_bound_augments_block_their_socket(db):
    boots = item_text("boots_str_rare_oblivion_sole_fractured")
    assert rules.usable_sockets(parse_item(boots, db)) == 1
    assert rules.usable_sockets(parse_item(boots.replace("+75 to maximum Life", rules.EXTRA_CRAFTED), db)) == 0


def test_rule_9_fluxes():
    assert rules.can_flux(MAGIC) and not rules.can_flux(Rarity.UNIQUE)
    table = {10: (4, 7), 11: (8, 11), 24: (16, 19), 40: (20, 23), 45: (24, 27), 5: None}
    assert {value: rules.void_flux_result(value) for value in table} == table


def test_rule_10_quality_cap():
    assert rules.max_quality(20, 20) == 40 and rules.max_quality(40, 20) == 50


@pytest.mark.parametrize(
    ("stem", "words"),
    [
        ("body_armour_dex_int_rare_onslaught_skin_desecrated_corrupted", "corrupted"),
        ("tower_shield_magic_studded_blacksteel", "aren't covered"),
        ("boots_str_rare_oblivion_sole_fractured", None),
    ],
)
def test_items_that_cannot_be_planned(db, stem, words):
    reason = rules.blocked_reason(parse_item(item_text(stem), db))
    assert reason is None if words is None else words in reason
