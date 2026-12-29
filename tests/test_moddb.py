import re

import pytest

from craftplanner.moddb import CRAFTED_SECTIONS
from craftplanner.models import Side


def ladders(mods, text, section="Base"):
    return [l for l in mods.ladders if l.section == section and any(text in t.text for t in l.tiers)]


def test_all_22_classes_load_every_line(db):
    assert len(db.classes) == 22
    for name in db.classes:
        text = (db.root / "mods" / f"{name}.txt").read_text(encoding="utf-8")
        seen, group = set(), 0
        for line in text.splitlines():
            if line.startswith(("## ", "- ")):
                group += 1
            if re.match(r"\s+T\d+ |- i\d*:", line):
                seen.add((group, line))
        assert sum(len(l.tiers) for l in db.get(name).ladders) == len(seen), name


def test_tiers_always_count_down(db):
    for name in db.classes:
        for ladder in db.get(name).ladders:
            tiers = [t.tier for t in ladder.tiers]
            assert tiers == sorted(set(tiers), reverse=True)


def test_group_holding_several_mods_is_split(db):
    [melee] = ladders(db.get("Amulets"), "Melee Skills")
    assert [t.tier for t in melee.tiers] == [4, 2, 1]  # real gap: no T3
    assert all("Melee" in t.text for t in melee.tiers)
    assert melee.side is Side.SUFFIX


def test_item_level_gates_tiers(db):
    boots = db.get("Boots_str")

    def best_speed(level):
        [ladder] = [l for l in boots.rollable(level, Side.PREFIX) if "Movement Speed" in l.tiers[0].text]
        return ladder.tiers[-1].text

    assert best_speed(81) == "30% increased Movement Speed"
    assert best_speed(82) == "35% increased Movement Speed"


def test_no_weights_are_claimed(db):
    assert all(t.weight is None for l in db.get("Rings").ladders for t in l.tiers)


def test_version(db):
    assert db.version["game_version"] == "1.0.1"


@pytest.mark.parametrize(
    ("data_class", "line", "sockets", "expected"),
    [
        ("Boots_str", "+75 to maximum Life", 1, [["Greater Body Rune"]]),
        (
            "Body_Armours_dex_int",
            "36% increased Armour, Evasion and Energy Shield",
            2,
            [["Greater Iron Rune", "Greater Iron Rune"], ["Iron Rune", "Perfect Iron Rune"]],
        ),
        (
            "One_Hand_Swords",
            "Gain 5% of Damage as Extra Damage of all Elements",
            1,
            [["Saqawal's Rune of the Sky"]],
        ),
    ],
)
def test_socket_sources(db, data_class, line, sockets, expected):
    assert sorted(db.get(data_class).socket_sources(line, sockets)) == sorted(expected)


def test_every_plannable_mod_has_a_family(db):
    """Without one the planner can't tell which mods exclude each other."""
    sections = CRAFTED_SECTIONS | {"Base", "Desecrated Modifiers"}
    for name in db.classes:
        for ladder in db.get(name).ladders:
            if ladder.section in sections:
                assert ladder.families, (name, ladder.section, ladder.tiers[0].text)
