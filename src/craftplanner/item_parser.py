"""Turns text copied from PoE2 (English client) into an Item.

Built against the real copies in tests/fixtures/items. The format is detected from the text:
"{ ... }" headers mean an advanced copy, whichever keys produced it.
"""

import re

from .moddb import ClassMods, ModDb, copy_shape, default_db
from .models import Item, ItemMod, ModKind, Rarity, Roll, Side

SEPARATOR = "--------"
_HEADER = re.compile(r"^\{ (.+) \}$")
_HEADER_KIND = re.compile(
    r'^(?P<words>[A-Za-z ]+?)(?: "(?P<name>[^"]*)")?(?: \(Tier: (?P<tier>\d+)\))?$'
)
_SCALING = re.compile(r"^(\d+)% (Increased|Reduced)$")
_PROPERTY = re.compile(r"^([A-Z][^:{}]*): (.+)$")
_QUALITY = re.compile(r"^Quality(?: \((.+)\))?$")
_REQUIREMENT = re.compile(r"(\d+)(?: \([a-z]+\))? (Str|Dex|Int)\b")
_TAGGED = re.compile(r"^(.*) \((rune|implicit|enchant|crafted|fractured|desecrated|prefix|suffix)\)$")
_USAGE = ("Place into ", "Right click ", "Can be ", "Used ")
_HEADER_WORDS = {"Fractured", "Crafted", "Desecrated", "Implicit", "Unique", "Prefix", "Suffix", "Modifier"}


class NotAnItem(ValueError):
    pass


def looks_like_item(text: str) -> bool:
    return text.lstrip("\ufeff \r\n").startswith("Item Class:") and "Rarity:" in text


def parse_item(text: str, db: ModDb | None = None) -> Item:
    if not looks_like_item(text):
        raise NotAnItem("This doesn't look like a copied PoE2 item.")
    db = db or default_db()
    lines = [line.strip() for line in text.lstrip("\ufeff").strip().splitlines()]
    sections: list[list[str]] = [[]]
    for line in lines:
        if line == SEPARATOR:
            sections.append([])
        elif line:
            sections[-1].append(line)

    item = _parse_title(sections[0])
    item.advanced = any(_HEADER.match(line) for line in lines)
    plain: list[list[str]] = []
    for section in sections[1:]:
        if section:
            _parse_section(item, section, plain)

    if item.rarity is Rarity.MAGIC:
        item.base = _magic_base(item)
    item.data_class = db.class_for(item)
    mods = db.get(item.data_class) if item.data_class else None
    if mods is None:
        item.warnings.append(
            f"{item.base} ({item.item_class}) isn't covered by the bundled mod data, "
            "so tiers can't be checked and routes can't be planned."
        )
    if item.advanced or not plain:
        item.other_text += [line for section in plain for line in section]
    else:
        _parse_plain_mods(item, plain, mods, db)
    if item.advanced and mods is not None:
        for mod in item.mods:
            if mod.kind is ModKind.EXPLICIT:
                mod.matches = db.match_mod(mod, item.data_class)
                if not mod.matches and not mod.unrevealed:
                    item.warnings.append(f"Not found in the bundled data: {mod.text}")
    return item


def _parse_title(section: list[str]) -> Item:
    fields: dict[str, str] = {}
    names: list[str] = []
    for line in section:
        key, colon, value = line.partition(": ")
        if colon and key in ("Item Class", "Rarity") and key not in fields:
            fields[key] = value
        else:
            names.append(line)
    try:
        rarity = Rarity(fields.get("Rarity", ""))
    except ValueError:
        raise NotAnItem(f"Unsupported rarity: {fields.get('Rarity')!r} (only equipment and jewels work).") from None
    if not names or "Item Class" not in fields:
        raise NotAnItem("The copied text has no item name.")
    return Item(
        item_class=fields["Item Class"],
        rarity=rarity,
        name=names[0] if len(names) > 1 else None,
        base=names[-1].removeprefix("Superior "),
    )


def _parse_section(item: Item, section: list[str], plain: list[list[str]]) -> None:
    if _HEADER.match(section[0]):
        _parse_headed_mods(item, section)
        return
    if section[0].startswith("Requires: "):
        text = section[0].removeprefix("Requires: ")
        if level := re.search(r"Level (\d+)", text):
            item.required_level = int(level[1])
        item.required_attributes = {name: int(value) for value, name in _REQUIREMENT.findall(text)}
        return
    if section[0].startswith("Item Level: "):
        item.item_level = int(re.search(r"\d+", section[0])[0])
        return
    if section[0].startswith("Sockets: "):
        item.sockets = len(section[0].removeprefix("Sockets: ").split())
        return
    if section[0].startswith("Grants Skill: "):
        item.granted_skills += [line.removeprefix("Grants Skill: ") for line in section]
        return
    if section[0].startswith("Note: "):
        item.note = section[0].removeprefix("Note: ")
        return
    # Only stats come before the item level, so a "Name: value" line there is a property.
    if item.item_level is None and all(_PROPERTY.match(line) for line in section):
        _parse_properties(item, section)
        return

    rest = [line for line in section if not _parse_status(item, line)]
    tagged = [_TAGGED.match(line) for line in rest]
    if rest and all(m and m[2] in ("rune", "implicit", "enchant") for m in tagged):
        for m in tagged:
            item.mods.append(ItemMod(kind=ModKind(m[2]), lines=[m[1]], rolls=_rolls([m[1]])))
    elif rest and rest[0].startswith(_USAGE):
        item.other_text += rest
    elif rest:
        plain.append(rest)


def _parse_properties(item: Item, section: list[str]) -> None:
    for line in section:
        key, value = _PROPERTY.match(line).groups()
        if quality := _QUALITY.match(key):
            item.quality = int(re.search(r"-?\d+", value)[0])
            item.quality_type = quality[1]
        else:
            item.properties[key] = value


def _parse_status(item: Item, line: str) -> bool:
    if line in ("Corrupted", "Twice Corrupted"):
        item.corruptions = 2 if line.startswith("Twice") else 1
    elif line == "Mirrored":
        item.mirrored = True
    elif line == "Fractured Item":
        item.fractured = True
    elif line == "Unidentified":
        item.unidentified = True
    else:
        return False
    return True


def _parse_headed_mods(item: Item, section: list[str]) -> None:
    mod: ItemMod | None = None
    for line in section:
        if header := _HEADER.match(line):
            mod = _mod_from_header(item, header[1])
            item.mods.append(mod)
        elif not line.startswith("("):  # "(...)" lines are the game's reminder text
            mod.lines.append(line)
    for mod in item.mods:
        mod.rolls = _rolls(mod.lines)
        if mod.kind is ModKind.EXPLICIT and mod.name == "Veiled":
            mod.unrevealed = mod.desecrated = True


def _mod_from_header(item: Item, header: str) -> ItemMod:
    first, *extras = header.split(" — ")
    mod = ItemMod(kind=ModKind.EXPLICIT, lines=[])
    for extra in extras:
        if scaling := _SCALING.match(extra):
            mod.scaling_percent = int(scaling[1]) * (1 if scaling[2] == "Increased" else -1)
        else:
            mod.tags = extra.split(", ")

    kind = _HEADER_KIND.match(first)
    words = kind["words"].split() if kind else []
    if kind:
        mod.name = kind["name"]
        mod.tier = int(kind["tier"]) if kind["tier"] else None
    if words == ["Corruption", "Enhancement"]:
        mod.kind = ModKind.CORRUPTION
        return mod
    if words == ["Enhancement"]:
        mod.kind = ModKind.ENCHANT
        return mod

    mod.fractured = "Fractured" in words
    mod.crafted = "Crafted" in words
    mod.desecrated = "Desecrated" in words
    if "Implicit" in words:
        mod.kind = ModKind.IMPLICIT
    elif "Unique" in words:
        mod.kind = ModKind.UNIQUE
    elif "Prefix" in words:
        mod.side = Side.PREFIX
    elif "Suffix" in words:
        mod.side = Side.SUFFIX
    if not words or set(words) - _HEADER_WORDS or (mod.kind is ModKind.EXPLICIT and mod.side is None):
        item.warnings.append(f"Unfamiliar modifier header: {{ {header} }}")
    return mod


def _rolls(lines: list[str]) -> list[Roll]:
    return [Roll(value=v, low=low, high=high) for v, low, high in copy_shape(lines)[1]]


def _magic_base(item: Item) -> str:
    """Magic names are "<prefix> <base> <suffix>" on one line."""
    base = item.base
    for side in Side:
        for mod in item.side_mods(side):
            if mod.name and side is Side.PREFIX:
                base = base.removeprefix(mod.name + " ")
            elif mod.name:
                base = base.removesuffix(" " + mod.name)
    if not item.advanced and item.item_class == "Jewels":
        if gem := re.search(r"\b(Ruby|Emerald|Sapphire|Diamond)\b", base):
            return base if "Time-Lost" in base else gem[1]
    return base


# --- Copies without "{ ... }" headers -------------------------------------------------------


def _told_side(flags: set[str]) -> Side | None:
    """ "(prefix)" and "(suffix)" aren't in game copies: the screenshot reader adds them."""
    return next((side for side in Side if side.value in flags), None)


def _parse_plain_mods(item: Item, plain: list[list[str]], mods: ClassMods | None, db: ModDb) -> None:
    """The first untagged block after the item level holds the mods; the rest is flavour."""
    if item.rarity is Rarity.NORMAL or item.unidentified:
        item.other_text += [line for section in plain for line in section]
        return
    block, *rest = plain
    item.other_text += [line for section in rest for line in section]
    if item.rarity is Rarity.UNIQUE:
        for line in block:
            item.mods.append(ItemMod(kind=ModKind.UNIQUE, lines=[line], rolls=_rolls([line])))
        return

    lines, flags = [], []
    for line in block:
        found = set()
        while m := _TAGGED.match(line):
            line = m[1]
            found.add(m[2])
        lines.append(line)
        flags.append(found)
    start = 0
    while start < len(lines):
        size, hits = 1, []
        # Longest first, so a hybrid mod's lines stay together.
        for length in range(min(3, len(lines) - start), 0, -1):
            if any(f != flags[start] for f in flags[start : start + length]):
                continue
            sections = {"Base", "Desecrated Modifiers"}
            if "crafted" in flags[start]:
                sections |= {"Essence", "Perfect Essence / Alloy", "Liquid Emotions"}
            hits = mods.find(lines[start : start + length], sections) if mods else []
            if told := _told_side(flags[start]):
                hits = [(ladder, tier) for ladder, tier in hits if ladder.side is told]
            if hits:
                size = length
                break
        chunk = lines[start : start + size]
        mod = ItemMod(
            kind=ModKind.EXPLICIT,
            lines=chunk,
            rolls=_rolls(chunk),
            inferred=True,
            crafted="crafted" in flags[start],
            fractured="fractured" in flags[start],
            desecrated="desecrated" in flags[start],
            matches=[ladder.ref(tier) for ladder, tier in hits],
        )
        sides = {ref.side for ref in mod.matches}
        tiers = {(ref.section, ref.name, ref.tier) for ref in mod.matches}
        if len(sides) == 1:
            mod.side = sides.pop()
        elif not sides:
            mod.side = _told_side(flags[start])
        if len(tiers) == 1:
            mod.name, mod.tier = mod.matches[0].name, mod.matches[0].tier
        mod.ambiguous = mod.side is None or mod.tier is None
        item.mods.append(mod)
        start += size
    if any(mod.ambiguous for mod in item.mods):
        item.warnings.append(
            "Some mods couldn't be pinned to one prefix/suffix and tier. "
            "Copy the item with Ctrl+Alt+C for an exact reading."
        )
