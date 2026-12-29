import random
from collections import Counter
from datetime import UTC, datetime

import pytest
from conftest import ITEMS, item_text

from craftplanner import planner as planner_module
from craftplanner import rules
from craftplanner.item_parser import parse_item
from craftplanner.models import ModKind, Rarity, Side
from craftplanner.planner import MAX_STEPS, Planner, Target, make_plan, target_families
from craftplanner.prices import ManualPrices, Price, PriceBook, Snapshot

NOW = datetime(2026, 12, 28, tzinfo=UTC)
PRICES = {
    "Exalted Orb": 0.006, "Orb of Annulment": 0.37, "Chaos Orb": 0.04, "Regal Orb": 0.002,
    "Preserved Collarbone": 0.1, "Preserved Rib": 0.08, "Preserved Jawbone": 0.1, "Gnawed Rib": 0.01,
    "Omen of Dextral Crystallisation": 0.38, "Omen of Sinistral Crystallisation": 0.29,
    "Omen of Light": 13.0, "Omen of Dextral Exaltation": 0.5, "Perfect Essence of Battle": 0.32,
    "Perfect Essence of Enhancement": 0.2, "Essence of Hysteria": 0.5, "Void Flux": 0.25,
    "Essence of the Body": 0.05, "Serle's Triumph": 1.0, "Greater Body Rune": 0.01,
}  # fmt: skip


@pytest.fixture
def book():
    prices = [Price(name=n, category="x", divine=d, units=99, as_of=NOW) for n, d in PRICES.items()]
    snapshot = Snapshot(league="x", checked_at=NOW, exalted_per_divine=161, prices=prices)
    return PriceBook(snapshot, ManualPrices())


def without(text: str, *needles: str) -> str:
    """Drop mods (header and lines) whose text contains a needle."""
    out, block = [], []
    for line in [*text.splitlines(), "--------"]:
        if line.startswith("{ ") or line == "--------":
            if block and not (block[0].startswith("{ ") and any(n in "\n".join(block) for n in needles)):
                out += block
            block = []
        block.append(line)
    return "\n".join(out)


def want(db, item, text, side=None):
    for family in target_families(db.get(item.data_class), item.item_level):
        if side in (None, family.side):
            for _, tier in family.options():
                if text in tier.text:
                    return Target(family, tier)
    raise AssertionError(f"no target {text!r}")


def plan(db, book, item, targets, lose=(), **options):
    keep = [i for i, m in enumerate(item.mods) if not any(n in m.text for n in lose)]
    return make_plan(item, targets, keep, db.get, book, **options)


def titles(plan):
    return [[s.title for s in r.steps] for r in plan.routes]


def test_spec_example_amulet_with_one_open_suffix(db, book):
    text = without(item_text("amulet_rare_rift_pendant_crafted_desecrated"), "Melee Skills")
    item = parse_item(text, db)
    result = plan(db, book, item, [want(db, item, "+3 to Level of all Melee Skills")])
    assert titles(result)[0] == ["Exalted Orb"]
    assert not result.routes[0].guaranteed and not result.routes[0].risky
    # Only suffixes are open, so a side omen would be wasted, and it's already desecrated.
    assert not any("Dextral" in t or "Collarbone" in t for route in titles(result) for t in route)


def test_open_suffix_without_desecration_offers_a_bone(db, book):
    text = without(item_text("amulet_rare_rift_pendant_crafted_desecrated"), "Melee Skills")
    item = parse_item(text.replace("{ Desecrated Prefix", "{ Prefix"), db)
    result = plan(db, book, item, [want(db, item, "+3 to Level of all Melee Skills")])
    assert titles(result)[:2] == [["Exalted Orb"], ["Preserved Collarbone"]]


def test_side_omen_only_when_both_sides_are_open(db, book):
    text = without(item_text("ring_rare_brood_finger"), "Accuracy", "Cold Resistance")
    item = parse_item(text, db)
    result = plan(db, book, item, [want(db, item, "to Cold Resistance", Side.SUFFIX)])
    assert ["Omen of Dextral Exaltation + Exalted Orb"] in titles(result)


def test_guaranteed_essence_when_only_one_mod_can_go(db, book):
    """Suffixes: one fractured, one unwanted. The omen from the spec's example isn't needed."""
    text = without(item_text("one_hand_sword_rare_phoenix_stinger"), "Elemental Damage", "Melee Skills")
    text = text.replace("{ Suffix Modifier", "{ Fractured Suffix Modifier", 1)
    item = parse_item(text, db)
    result = plan(db, book, item, [want(db, item, "+2 to Level of all Attack Skills")], lose=["Life per enemy"])
    best = result.routes[0]
    assert titles(result)[0] == ["Perfect Essence of Battle"] and best.guaranteed and not best.risky
    assert best.divine == PRICES["Perfect Essence of Battle"]


def test_crystallisation_omen_protects_the_other_side(db, book):
    """One suffix is open and a kept prefix is at risk, so the Dextral omen is worth its price."""
    text = without(item_text("one_hand_sword_rare_phoenix_stinger"), "Leeches", "Melee Skills")
    item = parse_item(text, db)
    result = plan(db, book, item, [want(db, item, "+2 to Level of all Attack Skills")], lose=["Life per enemy"])
    sure = result.routes[0]
    assert titles(result)[0] == ["Omen of Dextral Crystallisation + Perfect Essence of Battle"] and sure.guaranteed
    plain = next(r for r in result.routes if [s.title for s in r.steps] == ["Perfect Essence of Battle"])
    assert not plain.guaranteed and "Elemental Damage" in plain.steps[0].risks[0]


def test_no_crystallisation_omen_when_the_side_is_full(db, book):
    item = parse_item(item_text("one_hand_sword_rare_phoenix_stinger"), db)
    result = plan(db, book, item, [want(db, item, "chance to gain Onslaught")], lose=["Life per enemy"])
    assert titles(result)[0] == ["Perfect Essence of Haste"] and result.routes[0].risky
    assert not any("Dextral Crystallisation" in t for route in titles(result) for t in route)


def test_breach_mod_blocks_a_perfect_essence(db, book):
    item = parse_item(item_text("amulet_rare_grim_rosary_breach_catalyst_fractured"), db)
    result = plan(db, book, item, [want(db, item, "increased Global Armour", Side.PREFIX)], lose=["Armour"])
    # The same mod exists as a weaker desecrated one; the essence itself must never appear.
    assert not any("Perfect Essence" in t for route in titles(result) for t in route)
    strong = want(db, item, "(20—30)% increased Global Armour")
    result = plan(db, book, item, [strong], lose=["Armour"])
    assert result.routes == [] and "+20% to Maximum Quality already uses" in result.message


def test_forgemarks_are_blocked_by_a_fractured_mod(db, book):
    sword = parse_item(item_text("one_hand_sword_rare_phoenix_stinger"), db)
    target = want(db, sword, "increased Attack Speed", Side.SUFFIX)
    assert any("Forgemark" in t[0] for t in titles(plan(db, book, sword, [target], lose=["Life per enemy"])))
    text = item_text("one_hand_sword_rare_phoenix_stinger").replace("{ Suffix Modifier \"of War\"", "{ Fractured Suffix Modifier \"of War\"")
    fractured = parse_item(text, db)
    result = plan(db, book, fractured, [target], lose=["Life per enemy"])
    assert result.routes and not any("Forgemark" in t for route in titles(result) for t in route)


def test_unpriced_items_say_price_needed(db, book):
    sword = parse_item(item_text("one_hand_sword_rare_phoenix_stinger"), db)
    target = want(db, sword, "increased Attack Speed", Side.SUFFIX)
    result = plan(db, book, sword, [target], lose=["Life per enemy"])
    route = next(r for r in result.routes if "Forgemark" in r.steps[0].title)
    assert route.unpriced == ("Sanguine Iron",)
    gambles = [bool(r.unpriced) for r in result.routes if not r.guaranteed]
    assert gambles == sorted(gambles)  # priced routes first


def test_item_level_hides_tiers_that_cannot_roll(db):
    boots = parse_item(item_text("boots_str_rare_oblivion_sole_fractured"), db)
    speeds = [
        t.text for f in target_families(db.get("Boots_str"), boots.item_level)
        if f.template == "#% increased Movement Speed" for _, t in f.options()
    ]  # fmt: skip
    assert speeds[0] == "30% increased Movement Speed"


def test_upgrading_a_mod_removes_the_old_one_first(db, book):
    boots = parse_item(item_text("boots_str_rare_oblivion_sole_fractured"), db)
    target = want(db, boots, "30% increased Movement Speed")
    assert "same type of mod" in plan(db, book, boots, [target]).message
    result = plan(db, book, boots, [target], lose=["Movement Speed"])
    assert titles(result)[0] == ["Orb of Annulment", "Exalted Orb"] and result.routes[0].risky


def test_void_flux(db, book):
    boots = parse_item(item_text("boots_str_rare_oblivion_sole_fractured"), db)
    target = want(db, boots, "+(16—19)% to Chaos Resistance")
    result = plan(db, book, boots, [target], lose=["Cold"])
    flux = next(r for r in result.routes if r.steps[0].title == "Void Flux")
    assert not flux.guaranteed and "Fire Resistance" in flux.steps[0].risks[0]
    alone = parse_item(without(item_text("boots_str_rare_oblivion_sole_fractured"), "Fire Resistance"), db)
    result = plan(db, book, alone, [target], lose=["Cold"])
    assert titles(result)[0] == ["Void Flux"] and result.routes[0].guaranteed


def test_magic_item_essence_is_guaranteed_and_ignores_item_level(db, book):
    text = (
        "Item Class: Rings\nRarity: Magic\nTopaz Ring of the Bear\n--------\nItem Level: 10\n--------\n"
        '{ Suffix Modifier "of the Bear" (Tier: 6) — Attribute }\n+15(13-16) to Strength'
    )
    item = parse_item(text, db)
    result = plan(db, book, item, [want(db, item, "+(80—99) to maximum Life")])
    assert titles(result)[0] == ["Essence of the Body"] and result.routes[0].guaranteed


def test_throwaway_mod_makes_an_essence_safe(db, book):
    """Everything is worth keeping and only prefixes are open: exalt one to sacrifice."""
    text = without(item_text("one_hand_sword_rare_phoenix_stinger"), "Elemental Damage")
    text = text.replace("{ Suffix Modifier", "{ Fractured Suffix Modifier")
    item = parse_item(text, db)
    result = plan(db, book, item, [want(db, item, "Damage as Extra Fire Damage", Side.PREFIX)])
    assert titles(result)[0] == ["Exalted Orb", "Perfect Essence of Flames"] and result.routes[0].guaranteed


def test_two_mods_of_one_type_are_refused(db, book):
    item = parse_item(item_text("amulet_rare_rift_pendant_crafted_desecrated"), db)
    targets = [want(db, item, "+3 to Level of all Spell Skills"), want(db, item, "+3 to Level of all Minion Skills")]
    assert "same type of mod" in plan(db, book, item, targets).message


def test_an_essence_mod_clashes_with_a_different_mod_of_its_family(db, book):
    """+4 Melee Skills and the essence's +2 Attack Skills can't be on one sword."""
    item = parse_item(item_text("one_hand_sword_rare_phoenix_stinger"), db)
    attack = want(db, item, "+2 to Level of all Attack Skills")
    kept = plan(db, book, item, [attack], lose=["Life per enemy"])
    assert kept.routes == [] and "Melee Skills is marked keep" in kept.message
    # Willing to lose it: every route takes it off before the essence.
    routes = titles(plan(db, book, item, [attack], lose=["Melee Skills"]))
    assert routes and all("Annulment" in route[0] and "Perfect Essence" in route[-1] for route in routes)
    both = plan(db, book, item, [attack, want(db, item, "to Level of all Melee Skills")])
    assert "same type of mod" in both.message


def test_families_cross_from_prefix_to_suffix(db):
    belt = parse_item(item_text("belt_rare_agony_leash_crafted_desecrated"), db)
    prefix = want(db, belt, "Physical Thorns damage", Side.PREFIX)
    suffix = want(db, belt, "Thorns Critical Hit Chance", Side.SUFFIX)
    assert "same type of mod" in make_plan(belt, [prefix, suffix], [], db.get, None).message


def test_rarity_can_be_both_prefix_and_suffix(db, book):
    ring = parse_item(item_text("ring_rare_brood_finger"), db)
    planner = Planner(ring, [], [], db.get(ring.data_class), book)
    template = "#% increased Rarity of Items found"
    assert not planner._families(Side.PREFIX, template) & planner._families(Side.SUFFIX, template)


def test_real_items_never_hold_two_mods_of_one_family(db, book):
    """The rule has to agree with every item copied from the game."""
    for path in sorted(ITEMS.glob("*.txt")):
        item = parse_item(path.read_text(encoding="utf-8"), db)
        if item.data_class:
            planner = Planner(item, [], [], db.get(item.data_class), book)
            families = [planner._from_item(m, True).families for m in item.mods if m.side and not m.unrevealed]
            assert all(families) or item.rarity is Rarity.UNIQUE, path.stem
            assert sum(map(len, families)) == len(frozenset().union(*families)), path.stem


def test_rune_target_and_socket_limit(db, book):
    boots = parse_item(item_text("boots_str_rare_oblivion_sole_fractured"), db)
    sockets = [f for f in target_families(db.get("Boots_str"), 80) if f.side is None]
    rune = next(Target(f, t) for f in sockets for _, t in f.options() if t.text == "+75 to maximum Life")
    assert any(m.kind is ModKind.RUNE for m in boots.mods)
    result = plan(db, book, boots, [rune])
    assert titles(result)[0] == ["Socket Greater Body Rune"] and result.routes[0].guaranteed
    other = next(Target(f, f.options()[0][1]) for f in sockets if "Fire Resistance" in f.template)
    assert "sockets" in plan(db, book, boots, [rune, other]).message


def test_greater_annulment_only_when_owned(db, book):
    ring = parse_item(item_text("ring_rare_brood_finger"), db)
    targets = [want(db, ring, "to maximum Life", Side.PREFIX), want(db, ring, "to Lightning Resistance", Side.SUFFIX)]
    lose = ["Accuracy", "Cold", "Rarity", "Leech"]

    def uses_it(**options):
        found = titles(plan(db, book, ring, targets, lose, **options))
        return any("Greater Annulment" in t for route in found for t in route)

    assert not uses_it()
    start = Planner(ring, targets, [], db.get("Rings"), book, owns_greater_annulment=True)
    moves = [step.title for step, _ in start._moves(start._start())]
    assert any("Greater Annulment" in t for t in moves)


def test_no_step_ever_breaks_a_rule(db, book, monkeypatch):
    """Random targets on every plannable item; check each state the search produces."""
    checked = 0
    original = Planner._moves

    def shared(state):
        """Families held by two mods. Random targets may leave none, whatever the route."""
        count = Counter(family for mod in state.mods for family in mod.families)
        return {family for family, times in count.items() if times > 1}

    def watched(self, state):
        nonlocal checked
        for step, after in original(self, state):
            checked += 1
            for side in Side:
                assert len(after.on(side)) <= self._cap(after, side), step
            assert sum(m.crafted for m in after.mods) <= max(after.crafted_cap, sum(m.crafted for m in state.mods))
            assert sum(m.desecrated for m in after.mods) <= 1
            assert shared(after) <= shared(state), step
            locked = [m for m in state.mods if m.fractured]
            assert all(m in after.mods for m in locked), step
            assert after.sockets >= 0 and after.missing <= state.missing
            if step.guaranteed:
                assert not step.risks, step
                assert not {"Exalted Orb", "Chaos Orb"} & set(step.uses) or "sacrifice" in step.detail
            omens = [u for u in step.uses if u.startswith(("Omen of Sinistral", "Omen of Dextral"))]
            if omens and state.rarity is Rarity.RARE:
                removes = "Annul" in omens[0] or "Eras" in omens[0] or "Crystal" in omens[0]
                open_sides = [s for s in Side if self._open(state, s)]
                available = {m.side for m in state.removable()} if removes or not open_sides else open_sides
                assert rules.side_omen_useful(available), step
            yield step, after

    monkeypatch.setattr(planner_module.Planner, "_moves", watched)
    rng = random.Random(1)
    planned = 0
    for path in sorted(ITEMS.glob("*.txt")):
        item = parse_item(path.read_text(encoding="utf-8"), db)
        if rules.blocked_reason(item):
            continue
        families = target_families(db.get(item.data_class), item.item_level)
        for _ in range(16):
            targets = [Target(f, rng.choice(f.options())[1]) for f in rng.sample(families, rng.randint(1, 3))]
            keep = [i for i in range(len(item.mods)) if rng.random() < 0.5]
            result = make_plan(item, targets, keep, db.get, book)
            assert bool(result.routes) != bool(result.message)
            assert all(len(r.steps) <= MAX_STEPS for r in result.routes)
            sure = [r.guaranteed for r in result.routes]
            assert sure == sorted(sure, reverse=True)
            planned += bool(result.routes)
    assert planned > 40 and checked > 5000
