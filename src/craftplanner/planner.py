"""Finds crafting routes from an item to the mods the user wants.

A route is the path where every gamble works out. No odds are ever given: poe2db publishes
no spawn weights. A step counts as guaranteed only if every possible outcome leads to the
same place.

Routes come out of a cheapest-first search over (item state, targets still missing).
"""

import heapq
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from itertools import combinations, count

from . import rules
from .moddb import CRAFTED_SECTIONS, SOCKET_SECTIONS, ClassMods, ModLadder, ModTier, copy_shape
from .models import Item, ItemMod, ModKind, Rarity, Side
from .prices import PriceBook

MAX_STEPS = 8
MAX_ROUTES = 20
_MAX_EXPANSIONS = 4000
_VISITS_PER_STATE = 5
_RESISTANCE = re.compile(r"^\+#% to (Fire|Cold|Lightning|Chaos) Resistance$")
_SIDE_OMEN = {Side.PREFIX: "Sinistral", Side.SUFFIX: "Dextral"}

# --- Targets --------------------------------------------------------------------------------


def _strength(tier: ModTier) -> list[float]:
    return [(low + high) / 2 for low, high in tier.shape[1]]


def _at_least(tier: ModTier, minimum: ModTier) -> bool:
    return all(a >= b - 1e-9 for a, b in zip(_strength(tier), _strength(minimum)))


@dataclass(frozen=True)
class TargetFamily:
    """One mod the user can ask for, with every source the data lists for it."""

    side: Side | None  # None = goes in an augment socket
    template: str
    sources: tuple[tuple[ModLadder, ModTier], ...] = field(compare=False, hash=False)

    def options(self) -> list[tuple[str, ModTier]]:
        """Distinct strengths, best first, as (label, tier)."""
        out: dict[str, tuple[str, ModTier]] = {}
        for ladder, tier in self.sources:
            label = f"T{tier.tier}" if ladder.section == "Base" else tier.name or ladder.section
            if tier.text not in out or ladder.section == "Base":
                out[tier.text] = (f"{tier.text}  [{label}]", tier)
        return sorted(out.values(), key=lambda o: _strength(o[1]), reverse=True)


@dataclass(frozen=True)
class Target:
    family: TargetFamily
    minimum: ModTier = field(compare=False, hash=False)

    @property
    def side(self) -> Side | None:
        return self.family.side

    @property
    def text(self) -> str:
        return self.minimum.text

    def sources(self, *sections: str) -> list[tuple[ModLadder, ModTier]]:
        return [
            (ladder, tier)
            for ladder, tier in self.family.sources
            if ladder.section in sections and _at_least(tier, self.minimum)
        ]


def target_families(mods: ClassMods, item_level: int, bonded: bool = False) -> list[TargetFamily]:
    """Everything that can be put on this class at this item level.

    Left out: Bloodmark and unlocked pools (the data doesn't say which item gives them) and
    corruption results.
    """
    sockets = SOCKET_SECTIONS | ({"Bonded Modifiers"} if bonded else set())
    found: dict[tuple[Side | None, str], list[tuple[ModLadder, ModTier]]] = {}
    for ladder in mods.ladders:
        random = ladder.section in ("Base", "Desecrated Modifiers")
        if not random and ladder.section not in CRAFTED_SECTIONS | sockets:
            continue
        for tier in ladder.tiers:
            if not random or rules.tier_can_roll(rules.roll_level(ladder.section, tier.item_level), item_level):
                found.setdefault((ladder.side, tier.shape[0]), []).append((ladder, tier))
    return [TargetFamily(side, template, tuple(sources)) for (side, template), sources in found.items()]


# --- State ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Mod:
    side: Side
    label: str
    keep: bool
    families: frozenset = frozenset()
    tags: frozenset = frozenset()
    level: int | None = None
    fractured: bool = False
    crafted: bool = False
    desecrated: bool = False
    element: str | None = None  # for resistance mods
    value: float | None = None


@dataclass(frozen=True)
class _State:
    rarity: Rarity
    mods: tuple[_Mod, ...]
    missing: frozenset[int]
    extra: tuple[int, int]
    crafted_cap: int
    sockets: int
    catalyst: str | None
    greater_annulment: bool

    def on(self, side: Side) -> list[_Mod]:
        return [m for m in self.mods if m.side is side]

    def removable(self, side: Side | None = None) -> list[_Mod]:
        return [m for m in self.mods if rules.can_remove(m.fractured) and side in (None, m.side)]


@dataclass(frozen=True)
class Step:
    title: str
    detail: str
    uses: tuple[str, ...]  # item names to buy
    guaranteed: bool
    risks: tuple[str, ...] = ()  # wanted mods this step could destroy
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Route:
    steps: tuple[Step, ...]
    divine: float  # total of the priced items, one attempt each
    unpriced: tuple[str, ...]

    @property
    def guaranteed(self) -> bool:
        return all(s.guaranteed for s in self.steps)

    @property
    def risky(self) -> bool:
        return any(s.risks for s in self.steps)


@dataclass(frozen=True)
class Plan:
    routes: list[Route]
    message: str | None = None


def _sorted(mods: Iterable[_Mod]) -> tuple[_Mod, ...]:
    return tuple(sorted(mods, key=lambda m: (m.side.value, m.label, m.keep, m.level or 0)))


_LEFTOVER = "an unwanted mod"


def _names(mods: Iterable[_Mod]) -> str:
    counts = Counter(m.label for m in mods)
    many = counts.pop(_LEFTOVER, 0)
    names = list(counts)
    if many:
        names.append(_LEFTOVER if many == 1 else f"{many} unwanted mods")
    return ", ".join(names)


def _taken(pool: list[_Mod]) -> str:
    return _names(pool) if len(pool) == 1 else f"one of: {_names(pool)}"


def meets(mod: ItemMod, target: Target) -> bool:
    if mod.unrevealed or mod.side is not target.side:
        return False
    template, rolls = copy_shape(mod.lines)
    lows = [min(r) for r in target.minimum.shape[1]]
    return template == target.family.template and all(v >= low for (v, _, _), low in zip(rolls, lows))


class Planner:
    def __init__(
        self,
        item: Item,
        targets: list[Target],
        keep: Iterable[int],
        mods: ClassMods,
        prices: PriceBook,
        owns_greater_annulment: bool = False,
    ):
        """keep: indexes into item.mods that must not be lost."""
        self.item = item
        self.targets = targets
        self.keep = set(keep)
        self.mods = mods
        self.prices = prices
        self.owns_greater = owns_greater_annulment
        self.level = item.item_level or 0
        self.jewel = item.item_class == "Jewels"

    # --- public ---

    def plan(self) -> Plan:
        if reason := rules.blocked_reason(self.item):
            return Plan([], reason)
        if not self.targets:
            return Plan([], "Pick at least one mod you want.")
        start = self._start()
        if not start.missing:
            return Plan([], "This item already has everything you asked for.")
        if clash := self._clash():
            return Plan([], clash)
        routes = self._search(start)
        return Plan(routes, None if routes else self._why_none(start))

    # --- setup ---

    def _start(self) -> _State:
        missing = set(range(len(self.targets)))
        mods = []
        for index, mod in enumerate(self.item.mods):
            if mod.kind is not ModKind.EXPLICIT:
                continue
            hits = {i for i in missing if meets(mod, self.targets[i])}
            missing -= hits
            mods.append(self._from_item(mod, bool(hits) or index in self.keep))
        return _State(
            rarity=self.item.rarity,
            mods=_sorted(mods),
            missing=frozenset(missing),
            extra=rules.item_extra_slots(self.item),
            crafted_cap=rules.crafted_cap(self.item),
            sockets=rules.usable_sockets(self.item),
            catalyst=(self.item.quality_type or "").removesuffix(" Modifiers") or None,
            greater_annulment=self.owns_greater,
        )

    def _from_item(self, mod: ItemMod, keep: bool) -> _Mod:
        template, rolls = copy_shape(mod.lines)
        levels = {ref.item_level for ref in mod.matches}
        resistance = _RESISTANCE.match(template)
        label = "the unrevealed desecrated mod" if mod.unrevealed else self._plain(mod)
        return _Mod(
            side=mod.side,
            label=label,
            keep=keep,
            families=frozenset() if mod.unrevealed else self._families(mod.side, template),
            tags=frozenset(mod.tags),
            level=levels.pop() if len(levels) == 1 else None,
            fractured=mod.fractured,
            crafted=mod.crafted,
            desecrated=mod.desecrated,
            element=resistance[1] if resistance else None,
            value=rolls[0][0] if resistance else None,
        )

    @staticmethod
    def _plain(mod: ItemMod) -> str:
        text = " / ".join(mod.lines).removesuffix(" — Unscalable Value")
        return re.sub(r"(\d)\(-?[\d.]+--?[\d.]+\)", r"\1", text)

    def _families(self, side: Side | None, template: str) -> frozenset:
        """Families every version of this mod has.

        Only the "Strength, Dexterity or Intelligence" essences have versions in different
        families, so nothing is known to block those.
        """
        found = [
            ladder.families
            for ladder in self.mods.ladders
            if side and ladder.side is side and any(t.shape[0] == template for t in ladder.tiers)
        ]
        return frozenset.intersection(*found) if found else frozenset()

    def _clash(self) -> str | None:
        for a, b in combinations(self.targets, 2):
            same = a.side and (a.side, a.family.template) == (b.side, b.family.template)
            if same or self._families(a.side, a.family.template) & self._families(b.side, b.family.template):
                return f"“{a.text}” and “{b.text}” are the same type of mod, so one item can't have both."
        return None

    # --- small state helpers ---

    def _cap(self, state: _State, side: Side) -> int:
        extra = state.extra[0 if side is Side.PREFIX else 1]
        return rules.base_cap(state.rarity, self.item.base, self.jewel, side) + extra

    def _open(self, state: _State, side: Side) -> bool:
        return len(state.on(side)) < self._cap(state, side)

    def _blockers(self, state: _State, target: Target) -> list[_Mod]:
        families = self._families(target.side, target.family.template)
        return [m for m in state.mods if m.families & families]

    def _signature(self, state: _State, mod: _Mod) -> tuple:
        blocks = tuple(i for i in sorted(state.missing) if mod in self._blockers(state, self.targets[i]))
        return mod.side, mod.crafted, mod.desecrated, blocks

    def _victims(self, state: _State, pool: list[_Mod]) -> Iterator[tuple[_State, bool, tuple[str, ...]]]:
        """Random removal of one mod from `pool`.

        Yields (state after losing an unwanted mod, whether that outcome is certain, wanted mods
        at risk) once per kind of unwanted mod.
        """
        risks = tuple(m.label for m in pool if m.keep)
        kinds: dict[tuple, list[_Mod]] = {}
        for mod in pool:
            if not mod.keep:
                kinds.setdefault(self._signature(state, mod), []).append(mod)
        for same in kinds.values():
            rest = list(state.mods)
            rest.remove(same[0])
            if len(pool) > 1:
                # Which one went is unknown, so stop relying on the others' details.
                for other in same[1:]:
                    rest.remove(other)
                    rest.append(replace(other, label=_LEFTOVER, level=None, element=None, value=None))
            yield replace(state, mods=_sorted(rest)), len(same) == len(pool), risks

    def _gain(self, state: _State, index: int, ladder: ModLadder, tier: ModTier, **flags) -> _State:
        """The state after target `index` lands on the item."""
        target = self.targets[index]
        resistance = _RESISTANCE.match(target.family.template)
        mod = _Mod(
            side=target.side,
            label=tier.text,
            keep=True,
            families=self._families(target.side, target.family.template),
            tags=frozenset(ladder.tags),
            level=tier.item_level,
            element=resistance[1] if resistance else None,
            **flags,
        )
        more = rules.extra_slots(tier.text)
        return replace(
            state,
            mods=_sorted([*state.mods, mod]),
            missing=state.missing - {index},
            extra=(state.extra[0] + more[0], state.extra[1] + more[1]),
        )

    # --- moves ---

    def _moves(self, state: _State) -> Iterator[tuple[Step, _State]]:
        for index in sorted(state.missing):
            target = self.targets[index]
            if target.side is None:
                yield from self._socket(state, index)
                continue
            yield from self._reforge(state, index)  # may replace the blocking mod itself
            if self._blockers(state, target):
                continue
            yield from self._essence(state, index)
            yield from self._orb(state, index)
            yield from self._chaos(state, index)
            yield from self._desecrate(state, index)
            yield from self._flux(state, index)
        yield from self._remove(state)
        yield from self._make_rare(state)
        yield from self._filler(state)
        yield from self._enablers(state)

    def _socket(self, state: _State, index: int) -> Iterator[tuple[Step, _State]]:
        if not state.sockets:
            return
        for name in {tier.name: None for _, tier in self.targets[index].sources(*SOCKET_SECTIONS, "Bonded Modifiers")}:
            step = Step(
                f"Socket {name}",
                f"Adds {self.targets[index].text}.",
                (name,),
                True,
                notes=("If every socket is filled, this replaces the augment you put it over.",),
            )
            yield step, replace(state, sockets=state.sockets - 1, missing=state.missing - {index})

    def _essence(self, state: _State, index: int) -> Iterator[tuple[Step, _State]]:
        """Essences, Alloys and Liquid Emotions: the mod itself is fixed."""
        target = self.targets[index]
        if not rules.can_add_crafted(sum(m.crafted for m in state.mods), state.crafted_cap):
            return
        if state.rarity is Rarity.MAGIC:
            for ladder, tier in target.sources("Essence"):
                step = Step(
                    tier.name,
                    f"Turns the magic item rare and adds {tier.text}.",
                    (tier.name,),
                    True,
                    notes=("Uses the item's one crafted mod.",),
                )
                yield step, self._gain(replace(state, rarity=Rarity.RARE), index, ladder, tier, crafted=True)
            return
        if state.rarity is not Rarity.RARE:
            return

        sides = {m.side for m in state.removable()}
        natural = rules.replaced_sides(target.side, self._open(state, target.side), sides)
        choices: list[tuple[Side | None, set[Side]]] = [(None, natural)]
        for ladder, tier in target.sources("Perfect Essence / Alloy", "Liquid Emotions"):
            liquid = ladder.section == "Liquid Emotions"
            options = list(choices)
            omens = not liquid and rules.crystallisation_applies(tier.name)
            if omens and rules.side_omen_useful(natural):  # omens don't mention Liquid Emotions
                options += [(side, {side}) for side in Side]
            outcomes = {
                (other.side, t.text)
                for other in self.mods.ladders
                if other.section == ladder.section
                for t in other.tiers
                if t.name == tier.name
            }
            notes = ["Uses the item's one crafted mod."]
            if len(outcomes) > 1:
                notes.append(f"{tier.name} can give {len(outcomes)} different mods here; you may not get this one.")
            # Contempt's tooltip says so, and the Breach essence's text does too.
            fractured = "Contempt" in tier.name or tier.name == "Essence of the Breach"
            if fractured:
                notes.append("The new mod is fractured: it can never be removed.")
            for omen_side, pool_sides in options:
                pool = [m for m in state.removable() if m.side in pool_sides]
                for after, certain, risks in self._victims(state, pool):
                    gained = self._gain(after, index, ladder, tier, crafted=True, fractured=fractured)
                    harmless = not risks and not gained.missing
                    uses, title = (tier.name,), tier.name
                    if omen_side:
                        omen = f"Omen of {_SIDE_OMEN[omen_side]} Crystallisation"
                        uses, title = (omen, tier.name), f"{omen} + {tier.name}"
                    what = _taken(pool)
                    step = Step(
                        title,
                        f"Removes {what}. Then adds {tier.text}.",
                        uses,
                        (certain or harmless) and len(outcomes) == 1,
                        risks,
                        tuple(notes),
                    )
                    yield step, gained

    def _rolls(self, target: Target, floor: int = 0, *extra: str) -> list[tuple[ModLadder, ModTier]]:
        return [
            (ladder, tier)
            for ladder, tier in target.sources("Base", *extra)
            if rules.tier_can_roll(rules.roll_level(ladder.section, tier.item_level), self.level, floor)
        ]

    def _better_orbs(self, target: Target, orb: str) -> tuple[str, ...]:
        better = [
            f"{grade} {orb} (no mods below level {floor})"
            for grade, floor in (("Greater", rules.GREATER_FLOOR), ("Perfect", rules.PERFECT_FLOOR))
            if self._rolls(target, floor)
        ]
        return (f"Better odds, higher price: {' or '.join(better)}.",) if better else ()

    def _orb(self, state: _State, index: int) -> Iterator[tuple[Step, _State]]:
        """Orbs that add one random mod."""
        target = self.targets[index]
        rolls = self._rolls(target)
        if not rolls:
            return
        ladder, tier = rolls[0]
        after = replace(state, rarity=Rarity.RARE) if state.rarity is Rarity.MAGIC else state
        orbs = {
            Rarity.NORMAL: [("Orb of Transmutation", replace(state, rarity=Rarity.MAGIC), None)],
            Rarity.MAGIC: [("Orb of Augmentation", state, None), ("Regal Orb", after, "Coronation")],
            Rarity.RARE: [("Exalted Orb", state, "Exaltation")],
        }[state.rarity]
        for orb, result, omen_name in orbs:
            free = [side for side in Side if self._open(result, side)]
            if target.side not in free:
                continue
            omens: list[tuple[str | None, bool]] = [(None, False)]
            if omen_name and rules.side_omen_useful(free):
                omens.append((f"Omen of {_SIDE_OMEN[target.side]} {omen_name}", False))
            if omen_name and any(m.tags & set(ladder.tags) for m in state.mods):
                omens.append((f"Omen of Homogenising {omen_name}", False))
            if omen_name == "Exaltation" and state.catalyst in ladder.tags:
                omens.append(("Omen of Catalysing Exaltation", True))
            for omen, eats_quality in omens:
                notes = ["A miss fills the slot, so another try also needs a removal."]
                notes += self._better_orbs(target, orb) if omen_name else ()
                if eats_quality:
                    notes.append("Uses up the item's catalyst quality.")
                gained = self._gain(result, index, ladder, tier)
                if eats_quality:
                    gained = replace(gained, catalyst=None)
                step = Step(
                    f"{omen} + {orb}" if omen else orb,
                    f"Adds one random mod. You need {target.text} or better.",
                    (omen, orb) if omen else (orb,),
                    False,
                    notes=tuple(notes),
                )
                yield step, gained

    def _chaos(self, state: _State, index: int) -> Iterator[tuple[Step, _State]]:
        target = self.targets[index]
        rolls = self._rolls(target)
        if state.rarity is not Rarity.RARE or not rolls:
            return
        for omen, pool in self._chaos_pools(state):
            for after, certain, risks in self._victims(state, pool):
                if not self._open(after, target.side):
                    continue
                what = _taken(pool)
                notes = self._better_orbs(target, "Chaos Orb")
                if certain and len(pool) == 1:
                    notes = ("The removal is certain; the new mod is random.", *notes)
                step = Step(
                    f"{omen} + Chaos Orb" if omen else "Chaos Orb",
                    f"Removes {what}. Then adds one random mod: you need {target.text} or better.",
                    (omen, "Chaos Orb") if omen else ("Chaos Orb",),
                    False,
                    risks,
                    notes,
                )
                yield step, self._gain(after, index, *rolls[0])

    @staticmethod
    def _chaos_pools(state: _State) -> Iterator[tuple[str | None, list[_Mod]]]:
        pool = state.removable()
        yield None, pool
        if len(pool) > 1 and all(m.level is not None for m in pool):
            lowest = min(m.level for m in pool)
            yield "Omen of Whittling", [m for m in pool if m.level == lowest]
        if rules.side_omen_useful({m.side for m in pool}):
            for side in Side:
                yield f"Omen of {_SIDE_OMEN[side]} Erasure", state.removable(side)

    def _desecrate(self, state: _State, index: int) -> Iterator[tuple[Step, _State]]:
        target = self.targets[index]
        rolls = self._rolls(target, 0, "Desecrated Modifiers")
        if not rolls or not rules.can_desecrate(state.rarity, any(m.desecrated for m in state.mods)):
            return
        ladder, tier = rolls[0]
        free = [side for side in Side if self._open(state, side)]
        if free and target.side not in free:
            return  # it would land on the other side
        usable = [
            name
            for name, floor in rules.bones(self.mods.item_class, self.level)
            if self._rolls(target, floor, "Desecrated Modifiers")
        ]
        plain = [n for n in usable if not n.startswith("Ancient")]
        bone = min(plain, key=self._price_or_inf)
        notes = ["Reveal it at the Well of Souls and pick 1 of 3.", "Omen of Abyssal Echoes rerolls the 3 once."]
        if better := next((n for n in usable if n.startswith("Ancient")), None):
            notes.append(f"Better odds, higher price: {better} (no mods below level {rules.ANCIENT_BONE_FLOOR}).")

        available = free or {m.side for m in state.removable()}
        necromancy = [None]
        if rules.side_omen_useful(available):
            necromancy.append(f"Omen of {_SIDE_OMEN[target.side]} Necromancy")
        only_lord = all(l.section == "Desecrated Modifiers" for l, _ in rolls)
        lord = rules.lord_omen(self.mods.item_class, ladder.tags) if only_lord else None
        for necro in necromancy:
            if free:
                results = [(state, ())]
                removal = "Fills an open slot."
            else:
                pool = state.removable(target.side if necro else None)
                results = [
                    (after, risks)
                    for after, _, risks in self._victims(state, pool)
                    if self._open(after, target.side)
                ]
                removal = f"The item is full, so this first removes one of: {_names(pool)}."
            for after, risks in results:
                for lord_omen in dict.fromkeys([None, lord]):
                    uses = tuple(n for n in (necro, lord_omen, bone) if n)
                    step = Step(
                        " + ".join(uses),
                        f"{removal} You need {target.text} or better among the 3 choices.",
                        uses,
                        False,
                        risks,
                        tuple(notes),
                    )
                    yield step, self._gain(after, index, ladder, tier, desecrated=True)

    def _reforge(self, state: _State, index: int) -> Iterator[tuple[Step, _State]]:
        """League Forgemarks: one chosen mod becomes a random fractured one."""
        target = self.targets[index]
        if not rules.can_reforge(state.rarity, any(m.fractured for m in state.mods)):
            return
        options = [
            name for name, floor in rules.forgemarks(self.mods.item_class, self.level) if self._rolls(target, floor)
        ]
        blockers = self._blockers(state, target)
        if not options or len(blockers) > 1:
            return
        for victim in blockers or state.on(target.side):
            if victim.keep or victim.side is not target.side:
                continue
            rest = list(state.mods)
            rest.remove(victim)
            notes = [
                "Take the item off first. An item can only be reforged once.",
                "The result is fractured, so a miss is permanent.",
                "That it stays on the same side is likely but not confirmed.",
            ]
            if len(options) > 1:
                notes.append(f"Better odds, higher price: {options[-1]}.")
            step = Step(
                f"Forgemark: {options[0]}",
                f"Mark {victim.label}. It becomes a random mod: you need {target.text} or better.",
                (options[0],),
                False,
                ("the slot itself, if it misses",),
                tuple(notes),
            )
            yield step, self._gain(replace(state, mods=tuple(rest)), index, *self._rolls(target)[0], fractured=True)
            if not blockers:
                return  # one unwanted mod is as good as another

    def _flux(self, state: _State, index: int) -> Iterator[tuple[Step, _State]]:
        target = self.targets[index]
        wanted = _RESISTANCE.match(target.family.template)
        if not wanted or not rules.can_flux(state.rarity):
            return
        element = wanted[1]
        pool = [
            m for m in state.mods
            if m.element in rules.ELEMENTS and m.element != element and m.value is not None and not m.fractured
        ]  # fmt: skip
        if any(m.element in rules.ELEMENTS and m.value is None for m in state.mods):
            return  # a resistance added on the way: its roll isn't known yet
        need = min(target.minimum.shape[1][0])
        if element == "Chaos":
            name = "Void Flux"
        elif len(pool) == 1:  # these convert every other resistance at once
            name = rules.ELEMENT_FLUXES[element]
        else:
            return
        for victim in pool:
            if victim.keep:
                continue
            low = victim.value
            if element == "Chaos":
                result = rules.void_flux_result(victim.value)
                if not result:
                    continue
                low = result[0]
            if low < need:
                continue
            rest = list(state.mods)
            rest.remove(victim)
            gained = replace(
                victim,
                label=f"+{low:g}% or more to {element} Resistance",
                keep=True,
                families=self._families(target.side, target.family.template),
                element=element,
                value=None,
                level=None,
            )
            step = Step(
                name,
                f"Converts {victim.label} to {element} Resistance"
                + (f", at least +{low:g}%." if element == "Chaos" else " of about the same size."),
                (name,),
                len(pool) == 1,
                tuple(m.label for m in pool if m.keep),
                ("It converts one of your elemental resistances at random.",) if len(pool) > 1 else (),
            )
            yield step, replace(state, mods=_sorted([*rest, gained]), missing=state.missing - {index})

    def _in_the_way(self, state: _State, mod: _Mod) -> bool:
        if mod.keep:
            return False
        for index in state.missing:
            target = self.targets[index]
            if target.side is None:
                continue
            if mod in self._blockers(state, target):
                return True
            if mod.side is target.side and not self._open(state, target.side):
                return True
            if mod.desecrated and self._rolls(target, 0, "Desecrated Modifiers"):
                return True
            crafted = sum(m.crafted for m in state.mods)
            if mod.crafted and crafted >= state.crafted_cap and target.sources(*CRAFTED_SECTIONS):
                return True
        return False

    def _remove(self, state: _State) -> Iterator[tuple[Step, _State]]:
        if state.rarity not in (Rarity.MAGIC, Rarity.RARE):
            return
        pool = state.removable()
        if not any(self._in_the_way(state, m) for m in pool):
            return
        options: list[tuple[str | None, list[_Mod]]] = [(None, pool)]
        if rules.side_omen_useful({m.side for m in pool}):
            options += [(f"Omen of {_SIDE_OMEN[side]} Annulment", state.removable(side)) for side in Side]
        if any(m.desecrated for m in pool) and len(pool) > 1:
            options.append(("Omen of Light", [m for m in pool if m.desecrated]))
        orb = "Orb of Annulment"
        for omen, candidates in options:
            what = _taken(candidates)
            for after, certain, risks in self._victims(state, candidates):
                gone = (Counter(m.side for m in state.mods) - Counter(m.side for m in after.mods)).keys()
                if not any(self._in_the_way(state, m) and m.side in gone for m in candidates):
                    continue
                side = next(iter(gone)).value
                need = "" if certain else f" You need it to take an unwanted {side}."
                uses = (omen, orb) if omen else (orb,)
                yield Step(" + ".join(uses), f"Removes {what}.{need}", uses, certain, risks), after
        if state.greater_annulment and len(pool) >= 2:
            risks = tuple(m.label for m in pool if m.keep)
            for pair in combinations([m for m in pool if self._in_the_way(state, m)], 2):
                rest = list(state.mods)
                for mod in pair:
                    rest.remove(mod)
                step = Step(
                    f"Omen of Greater Annulment (yours) + {orb}",
                    f"Removes two of: {_names(pool)}. You need it to take {_names(pair)}.",
                    (orb,),
                    len(pool) == 2,
                    risks,
                )
                yield step, replace(state, mods=tuple(rest), greater_annulment=False)

    def _make_rare(self, state: _State) -> Iterator[tuple[Step, _State]]:
        """Raise the rarity when a target needs it, accepting whatever random mod comes along."""
        if state.rarity not in (Rarity.NORMAL, Rarity.MAGIC):
            return
        if not any(self.targets[i].side for i in state.missing):
            return
        normal = state.rarity is Rarity.NORMAL
        orb = "Orb of Transmutation" if normal else "Regal Orb"
        higher = replace(state, rarity=Rarity.MAGIC if normal else Rarity.RARE)
        room = all(len(higher.on(s)) + 1 < self._cap(higher, s) for s in Side)
        # With nothing to protect, the side doesn't matter as long as nothing gets crowded out.
        either_way = not any(m.keep for m in state.mods) and (normal or room or len(state.missing) == 1)
        for side in Side:
            if not self._open(higher, side):
                continue
            junk = _Mod(side=side, label=f"the random {side.value} from the {orb}", keep=False)
            after = replace(higher, mods=_sorted([*higher.mods, junk]))
            becomes = after.rarity.value.lower()
            step = Step(
                orb,
                f"Makes the item {becomes} and adds one random mod."
                + ("" if either_way else f" This route needs it to land as a {side.value}."),
                (orb,),
                either_way,
                notes=("Rarely, the random mod is the same type as one you want and has to be removed.",),
            )
            yield step, after
            if not normal:
                omen = f"Omen of {_SIDE_OMEN[side]} Coronation"
                yield replace(step, title=f"{omen} + {orb}", uses=(omen, orb), guaranteed=True,
                              detail=f"Makes the item rare and adds one random {side.value}."), after  # fmt: skip

    def _filler(self, state: _State) -> Iterator[tuple[Step, _State]]:
        """Exalt a throwaway mod, so an essence or alloy has something harmless to remove."""
        if state.rarity is not Rarity.RARE or any(not m.keep for m in state.removable()):
            return
        wanted = [self.targets[i] for i in state.missing if self.targets[i].side]
        if not any(t.sources("Perfect Essence / Alloy", "Liquid Emotions") for t in wanted):
            return
        free = [side for side in Side if self._open(state, side)]
        for side in free:
            junk = _Mod(side=side, label=f"the throwaway {side.value}", keep=False)
            after = replace(state, mods=_sorted([*state.mods, junk]))
            certain = len(free) == 1
            step = Step(
                "Exalted Orb",
                f"Adds a random {side.value} to sacrifice in a later step."
                + ("" if certain else f" This route needs it to land as a {side.value}."),
                ("Exalted Orb",),
                certain,
                notes=("You might roll something worth keeping. If so, copy the item again and re-plan.",),
            )
            yield step, after
            if rules.side_omen_useful(free):
                omen = f"Omen of {_SIDE_OMEN[side]} Exaltation"
                yield replace(step, title=f"{omen} + Exalted Orb", uses=(omen, "Exalted Orb"), guaranteed=True,
                              detail=f"Adds a random {side.value} to sacrifice in a later step."), after  # fmt: skip

    def _enablers(self, state: _State) -> Iterator[tuple[Step, _State]]:
        """Socket-bound augments that lift a limit."""
        if not state.sockets or state.rarity is not Rarity.RARE:
            return
        names = {t.name for ladder in self.mods.ladders if ladder.section in SOCKET_SECTIONS for t in ladder.tiers}
        missing = [self.targets[i] for i in state.missing]
        note = ("Socket-bound: it can never be replaced or removed.",)
        serle, astrid = "Serle's Triumph", "Astrid's Creativity"
        suffixes_full = not self._open(state, Side.SUFFIX)
        if serle in names and state.extra[1] == 0 and suffixes_full and any(t.side is Side.SUFFIX for t in missing):
            step = Step(f"Socket {serle}", "Allows one more suffix.", (serle,), True, notes=note)
            yield step, replace(state, sockets=state.sockets - 1, extra=(state.extra[0], 1))
        used_up = sum(m.crafted for m in state.mods) >= state.crafted_cap
        if astrid in names and state.crafted_cap == 1 and used_up and any(t.sources(*CRAFTED_SECTIONS) for t in missing):
            step = Step(f"Socket {astrid}", "Allows a second crafted mod.", (astrid,), True, notes=note)
            yield step, replace(state, sockets=state.sockets - 1, crafted_cap=2)

    # --- search ---

    def _price_or_inf(self, name: str) -> float:
        price = self.prices.get(name)
        return price.divine if price else float("inf")

    def _search(self, start: _State) -> list[Route]:
        """Cheapest first; guaranteed before gambles, fully priced before "price needed"."""
        tie = count()
        heap = [((False, False, 0.0, 0), next(tie), start, ())]
        visits: Counter = Counter()
        routes: list[Route] = []
        expansions = 0
        while heap and len(routes) < MAX_ROUTES and expansions < _MAX_EXPANSIONS:
            (gamble, unpriced, cost, length), _, state, steps = heapq.heappop(heap)
            if not state.missing:
                route = self._route(steps)
                if not any(_padded(route, other) for other in routes):
                    routes.append(route)
                continue
            if visits[state] >= _VISITS_PER_STATE or length >= MAX_STEPS:
                continue
            visits[state] += 1
            expansions += 1
            for step, after in self._moves(state):
                found = [self.prices.get(name) for name in step.uses]
                key = (
                    gamble or not step.guaranteed,
                    unpriced or None in found,
                    cost + sum(p.divine for p in found if p),
                    length + 1,
                )
                heapq.heappush(heap, (key, next(tie), after, (*steps, step)))
        return routes

    def _route(self, steps: tuple[Step, ...]) -> Route:
        names = [name for step in steps for name in step.uses]
        prices = [self.prices.get(name) for name in names]
        missing = dict.fromkeys(name for name, price in zip(names, prices) if price is None)
        return Route(steps, sum(p.divine for p in prices if p), tuple(missing))

    def _why_none(self, start: _State) -> str:
        for index in sorted(start.missing):
            target = self.targets[index]
            if target.side is None:
                if start.sockets < sum(self.targets[i].side is None for i in start.missing):
                    return "This item doesn't have enough free sockets for that."
                continue
            for blocker in self._blockers(start, target):
                if blocker.keep or blocker.fractured:
                    why = "is fractured" if blocker.fractured else "is marked keep"
                    return f"{blocker.label} {why}, and it's the same type of mod as {target.text}."
            if not self._open(start, target.side) and all(m.keep or m.fractured for m in start.on(target.side)):
                return (
                    f"Every {target.side.value} is taken by a mod that's fractured or marked keep. "
                    f"Untick one you're willing to lose to make room for {target.text}."
                )
            crafted_only = not self._rolls(target, 0, "Desecrated Modifiers")
            holder = next((m for m in start.mods if m.crafted and (m.keep or m.fractured)), None)
            if crafted_only and holder and sum(m.crafted for m in start.mods) >= start.crafted_cap:
                return (
                    f"{target.text} can only be added as a crafted mod, and {holder.label} already uses "
                    "this item's one crafted slot."
                )
            if crafted_only and all(m.keep for m in start.removable()):
                return (
                    f"The only way to add {target.text} removes a mod first, and every mod is marked keep. "
                    "Untick one you're willing to lose."
                )
        return f"No route found within {MAX_STEPS} steps using the methods this app knows."


def _padded(route: Route, better: Route) -> bool:
    """Is this an already listed route with pointless extra steps, or the same steps reordered?"""
    if better.guaranteed != route.guaranteed or (better.risky and not route.risky):
        return False
    mine, theirs = (Counter(s.title for s in r.steps) for r in (route, better))
    gambles = [sum(not s.guaranteed for s in r.steps) for r in (route, better)]
    return theirs <= mine and gambles[1] <= gambles[0]


def make_plan(
    item: Item,
    targets: list[Target],
    keep: Iterable[int],
    get_mods: Callable[[str], ClassMods],
    prices: PriceBook,
    owns_greater_annulment: bool = False,
) -> Plan:
    if reason := rules.blocked_reason(item):
        return Plan([], reason)
    return Planner(item, targets, keep, get_mods(item.data_class), prices, owns_greater_annulment).plan()
