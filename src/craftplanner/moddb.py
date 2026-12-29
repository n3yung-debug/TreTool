"""Loads data/poe2db/mods/*.txt into a queryable model.

File format: see Section 4 of CRAFT_PLANNER_SPEC.md. Two quirks matter here:
* one "- [tags]" group can hold several different mods. Tiers count down to T1 within a
  mod, so a tier number that doesn't go down starts a new mod. Tier numbers can have gaps.
* multi-line mods are run together with no separator.
A heading ends with its mods' "{families}". A mod with different ones has its own after the text.
"""

import re
from collections.abc import Iterable
from functools import cached_property, lru_cache
from itertools import combinations_with_replacement
from pathlib import Path

from pydantic import BaseModel

from .models import Item, ItemMod, Side, TierRef
from .paths import data_dir

_TIER = re.compile(r"^\s+T(\d+)\s+(.*?)\s+i(\d+):\s+(.*)$")
_SINGLE = re.compile(r"^- i(\d*):\s+(.*)$")
_FAMILIES = re.compile(r"^(.*?)(?: \{([^{}]*)\})?$")
_NUM = r"-?\d+(?:\.\d+)?"
_DB_NUMBER = re.compile(rf"\(({_NUM})—({_NUM})\)|(?<![\d.])({_NUM})")
_COPY_NUMBER = re.compile(rf"({_NUM})\(({_NUM})-({_NUM})\)|(?<![\d.])({_NUM})")

SOCKET_SECTIONS = frozenset({"Rune", "Unique Rune", "Soul Core", "Idol", "Abyssal Eye", "Congealed Mist"})
CRAFTED_SECTIONS = frozenset({"Essence", "Perfect Essence / Alloy", "Liquid Emotions"})
ATTRIBUTE_CLASSES = frozenset({"Helmets", "Gloves", "Boots", "Body Armours"})
BASIC_JEWELS = frozenset({"Ruby", "Emerald", "Sapphire", "Diamond"})


def _db_shape(text: str) -> tuple[str, list[tuple[float, float]]]:
    """Mod text with numbers replaced by '#', plus each number's (low, high) as written."""
    ranges = [
        (float(m[1]), float(m[2])) if m[1] is not None else (float(m[3]), float(m[3]))
        for m in _DB_NUMBER.finditer(text)
    ]
    return _DB_NUMBER.sub("#", text), ranges


def copy_shape(lines: Iterable[str]) -> tuple[str, list[tuple[float, float | None, float | None]]]:
    """The same shape for copied lines: numbers become (value, low, high)."""
    text = "".join(line.removesuffix(" — Unscalable Value") for line in lines)
    rolls = [
        (float(m[1]), float(m[2]), float(m[3])) if m[1] is not None else (float(m[4]), None, None)
        for m in _COPY_NUMBER.finditer(text)
    ]
    return _COPY_NUMBER.sub("#", text), rolls


class ModTier(BaseModel):
    tier: int
    name: str
    item_level: int
    text: str
    # poe2db publishes no spawn weights. Fill this from another source if one turns up;
    # while it is None the app must not show a probability.
    weight: int | None = None

    @cached_property
    def shape(self) -> tuple[str, list[tuple[float, float]]]:
        return _db_shape(self.text)

    def fits(self, lines: Iterable[str]) -> bool:
        """Does copied text belong to this tier? Printed ranges must agree exactly."""
        template, rolls = copy_shape(lines)
        my_template, ranges = self.shape
        if template != my_template or len(rolls) != len(ranges):
            return False
        for (value, low, high), (db_low, db_high) in zip(rolls, ranges):
            if low is not None:
                if (low, high) != (db_low, db_high):
                    return False
            elif not min(db_low, db_high) <= value <= max(db_low, db_high):
                return False
        return True


class ModLadder(BaseModel):
    """One mod and all its tiers, worst first as in the file."""

    section: str  # without the trailing "Prefix"/"Suffix"
    side: Side | None
    tags: list[str]
    tiers: list[ModTier]
    # The game's mod families. An item can only have one mod of each, prefix or suffix.
    families: frozenset[str] = frozenset()

    def ref(self, tier: ModTier) -> TierRef:
        return TierRef(
            section=self.section, side=self.side, name=tier.name, tier=tier.tier, item_level=tier.item_level
        )


class ClassMods(BaseModel):
    item_class: str
    ladders: list[ModLadder]

    def find(self, lines: list[str], sections: Iterable[str] | None = None) -> list[tuple[ModLadder, ModTier]]:
        wanted = None if sections is None else set(sections)
        return [
            (ladder, tier)
            for ladder in self.ladders
            if wanted is None or ladder.section in wanted
            for tier in ladder.tiers
            if tier.fits(lines)
        ]

    def rollable(self, item_level: int, side: Side | None = None, section: str = "Base") -> list[ModLadder]:
        """Ladders with at least one tier this item level allows, cut down to those tiers."""
        out = []
        for ladder in self.ladders:
            if ladder.section != section or (side is not None and ladder.side is not side):
                continue
            tiers = [t for t in ladder.tiers if t.item_level <= item_level]
            if tiers:
                out.append(ladder.model_copy(update={"tiers": tiers}))
        return out

    def socket_sources(self, line: str, sockets: int) -> list[list[str]]:
        """Augment combinations that could produce a "(rune)" line.

        Identical augment stats are summed into one line, so more than one answer is possible.
        """
        single = [[tier.name] for _, tier in self.find([line], SOCKET_SECTIONS)]
        template, rolls = copy_shape([line])
        if sockets < 2 or len(rolls) != 1:
            return single
        parts: dict[str, float] = {}
        for ladder in self.ladders:
            if ladder.section in SOCKET_SECTIONS:
                for tier in ladder.tiers:
                    tier_template, ranges = tier.shape
                    if tier_template == template and len(ranges) == 1 and ranges[0][0] == ranges[0][1]:
                        parts[tier.name] = ranges[0][0]
        combos = [
            list(names)
            for count in range(2, sockets + 1)
            for names in combinations_with_replacement(parts, count)
            if abs(sum(parts[n] for n in names) - rolls[0][0]) < 1e-6
        ]
        return single + combos


def _split(families: str | None) -> frozenset[str]:
    return frozenset(f for f in (families or "").split(",") if f)


def parse_mod_file(path: Path) -> ClassMods:
    ladders: list[ModLadder] = []
    section, side = "", None
    tags: list[str] = []
    families = own = frozenset()
    current: ModLadder | None = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("## "):
            section, side, current = line[3:].strip(), None, None
            for candidate in Side:
                suffix = " " + candidate.value.title()
                if section.endswith(suffix):
                    section, side = section.removesuffix(suffix), candidate
        elif line.startswith("- ["):
            heading, listed = _FAMILIES.match(line).groups()
            tags = [t for t in heading[3:].rstrip().rstrip("]").split(",") if t]
            families = _split(listed)
            current = None
        elif m := _TIER.match(line):
            text, listed = _FAMILIES.match(m[4]).groups()
            own = families if listed is None else _split(listed)
            tier = ModTier(tier=int(m[1]), name=m[2], item_level=int(m[3]), text=text)
            if current is not None and own != current.families:
                current = None
            if current is not None and tier in current.tiers:
                continue  # poe2db repeats some essence rows
            if current is None or tier.tier >= current.tiers[-1].tier:
                current = ModLadder(section=section, side=side, tags=tags, tiers=[], families=own)
                ladders.append(current)
            current.tiers.append(tier)
        elif m := _SINGLE.match(line):
            tier = ModTier(tier=1, name="", item_level=int(m[1] or 0), text=m[2])
            ladders.append(ModLadder(section=section, side=side, tags=[], tiers=[tier]))
            current = None
        elif line.strip() and not line.startswith("# "):
            raise ValueError(f"{path.name}:{number}: unrecognised line: {line!r}")
    return ClassMods(item_class=path.stem, ladders=ladders)


class ModDb:
    def __init__(self, root: Path | None = None):
        self.root = root or data_dir()
        self.classes = tuple(sorted(p.stem for p in (self.root / "mods").glob("*.txt")))
        if not self.classes:
            raise FileNotFoundError(f"No mod files in {self.root / 'mods'}")
        self._loaded: dict[str, ClassMods] = {}

    def get(self, data_class: str) -> ClassMods:
        if data_class not in self._loaded:
            self._loaded[data_class] = parse_mod_file(self.root / "mods" / f"{data_class}.txt")
        return self._loaded[data_class]

    @cached_property
    def version(self) -> dict[str, str]:
        pairs = (
            line.split(":", 1)
            for line in (self.root / "VERSION").read_text(encoding="utf-8").splitlines()
            if ":" in line
        )
        return {key.strip(): value.strip() for key, value in pairs}

    def class_for(self, item: Item) -> str | None:
        """The mod file covering an item, or None if the bundled data doesn't have it."""
        if item.item_class == "Jewels":
            stem = item.base if item.base in BASIC_JEWELS else None
        elif item.item_class in ATTRIBUTE_CLASSES:
            attributes = _armour_attributes(item)
            stem = f"{item.item_class.replace(' ', '_')}_{'_'.join(attributes)}" if attributes else None
        else:
            stem = item.item_class.replace(" ", "_")
        return stem if stem in self.classes else None

    def match_mod(self, mod: ItemMod, data_class: str) -> list[TierRef]:
        """Tiers matching a prefix/suffix whose header we have."""
        if mod.unrevealed:
            return []
        found = [(l, t) for l, t in self.get(data_class).find(mod.lines) if l.side is mod.side]
        if mod.crafted:
            # Headers say "Essences" or "Verisium", never which one: go by text alone.
            crafted = [(l, t) for l, t in found if l.section in CRAFTED_SECTIONS]
            if crafted:
                return [l.ref(t) for l, t in crafted]
        return [l.ref(t) for l, t in found if t.name == mod.name and t.tier == mod.tier]


def _armour_attributes(item: Item) -> list[str]:
    order = ("Str", "Dex", "Int")
    if item.required_attributes:
        return [a.lower() for a in order if a in item.required_attributes]
    defences = {"Str": "Armour", "Dex": "Evasion Rating", "Int": "Energy Shield"}
    return [a.lower() for a in order if defences[a] in item.properties]


@lru_cache(maxsize=1)
def default_db() -> ModDb:
    return ModDb()
