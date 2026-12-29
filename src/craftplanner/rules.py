"""Crafting rules from Section 6 of the spec. Sources: data/poe2db/crafting-rules.md.

Small, pure checks. The planner combines them; tests/test_rules.py has a test per rule.
"""

import re
from collections.abc import Collection

from .models import Item, ModKind, Rarity, Side

JEWELLERY = frozenset({"Amulets", "Rings"})
_ARMOUR = ("Helmets", "Gloves", "Boots", "Body_Armours")
_WEAPONS = ("One_Hand", "Two_Hand")
JEWELS = frozenset({"Ruby", "Emerald", "Sapphire", "Diamond"})

# --- 1. Slots -------------------------------------------------------------------------------

# Base name prefix -> (extra prefixes, extra suffixes).
_AFFIX_BASES = {"Gloam": (-1, 1), "Tenebrous": (-2, 2), "Dusk": (1, -1)}
_EXTRA_SLOT = re.compile(r"^\+(\d+) (Prefix|Suffix) Modifiers? allowed")


def base_cap(rarity: Rarity, base: str, jewel: bool, side: Side) -> int:
    if rarity is Rarity.MAGIC:
        return 1
    if rarity is not Rarity.RARE:
        return 0
    cap = 2 if jewel else 3
    for word, change in _AFFIX_BASES.items():
        if base.startswith(word + " "):
            cap += change[0 if side is Side.PREFIX else 1]
    return cap


def extra_slots(text: str) -> tuple[int, int]:
    """(prefixes, suffixes) opened by a line such as "+1 Suffix Modifier allowed"."""
    if not (m := _EXTRA_SLOT.match(text)):
        return 0, 0
    return (int(m[1]), 0) if m[2] == "Prefix" else (0, int(m[1]))


def item_extra_slots(item: Item) -> tuple[int, int]:
    found = [extra_slots(line) for mod in item.mods for line in mod.lines]
    return sum(p for p, _ in found), sum(s for _, s in found)


def slot_cap(item: Item, side: Side) -> int:
    if item.rarity not in (Rarity.MAGIC, Rarity.RARE):
        return 0
    extra = item_extra_slots(item)[0 if side is Side.PREFIX else 1]
    return base_cap(item.rarity, item.base, item.item_class == "Jewels", side) + extra


def open_slots(item: Item, side: Side) -> int | None:
    """Free slots on a side, or None when an unplaced mod makes that unknowable."""
    if any(m.kind is ModKind.EXPLICIT and m.side is None for m in item.mods):
        return None
    return max(0, slot_cap(item, side) - len(item.side_mods(side)))


# --- 2. Item level --------------------------------------------------------------------------

# Greater / Perfect Exalted, Chaos and Regal Orbs, and Forgemarks.
GREATER_FLOOR, PERFECT_FLOOR = 35, 50
ANCIENT_BONE_FLOOR = 40


def tier_can_roll(tier_level: int, item_level: int, floor: int = 0) -> bool:
    """Random rolls only. Essences and alloys ignore item level."""
    return floor <= tier_level <= item_level


LORD_MOD_LEVEL = 65


def roll_level(section: str, tier_level: int) -> int:
    """Item level a random mod needs. The jewel files list Abyssal Lord mods at level 1."""
    return max(tier_level, LORD_MOD_LEVEL) if section == "Desecrated Modifiers" else tier_level


# --- 3. Omen side rule ----------------------------------------------------------------------


def side_omen_useful(available: Collection[Side]) -> bool:
    """Nick's standing rule: a Sinistral/Dextral omen is wasted unless both sides are available."""
    return Side.PREFIX in available and Side.SUFFIX in available


# --- 4. Crafted mods ------------------------------------------------------------------------

EXTRA_CRAFTED = "Can have 1 additional Crafted Modifiers"


def crafted_cap(item: Item) -> int:
    return 1 + sum(EXTRA_CRAFTED in mod.lines for mod in item.mods)


def can_add_crafted(crafted_mods: int, cap: int = 1) -> bool:
    return crafted_mods < cap


# --- 5. Essences that remove a mod first ----------------------------------------------------


def replaced_sides(new_side: Side, new_side_open: bool, removable: Collection[Side]) -> set[Side]:
    """Sides a Perfect/Corrupted Essence or Alloy can remove from without an omen.

    If the new mod's side is full, the game must make room there.
    """
    return set(removable) if new_side_open else set(removable) & {new_side}


# The game's ids don't class these as Corrupted Essences, which is what the omens name.
_NOT_NAMED_BY_CRYSTALLISATION = frozenset({"Bloodbound Essence", "Essence of the Sanguar"})


def crystallisation_applies(essence: str) -> bool:
    return essence not in _NOT_NAMED_BY_CRYSTALLISATION


# --- 6. Lockouts ----------------------------------------------------------------------------


def can_reforge(rarity: Rarity, any_fractured: bool) -> bool:
    """A reforge leaves a fractured mod, so this also covers "one reforge per item"."""
    return rarity is Rarity.RARE and not any_fractured


def can_fracture(desecrated: bool, any_fractured: bool) -> bool:
    return not desecrated and not any_fractured


def can_remove(fractured: bool) -> bool:
    return not fractured


def forgemarks(data_class: str, item_level: int) -> list[tuple[str, int]]:
    """(material, minimum mod level) usable on an item, plainest first."""
    if data_class in JEWELS:
        return [("Raw Bloodstone", 0)]
    if data_class.startswith(_WEAPONS):
        names = ("Crimson Iron", "Sanguine Iron", "Sovereign Iron")
    elif data_class in JEWELLERY:
        names = ("Vermilion Gold", "Auric Gold", "Eternal Gold")
    else:
        names = ("Scarlet Hide", "Incurable Hide", "Undying Hide")
    options = list(zip(names, (0, GREATER_FLOOR, PERFECT_FLOOR)))
    return options if item_level <= 64 else options[1:]


# --- 7. Desecration -------------------------------------------------------------------------

LORD_OMENS = {
    "ulaman": "Omen of the Sovereign",
    "amanamu": "Omen of the Liege",
    "kurgal": "Omen of the Blackblooded",
}


def bone_kind(data_class: str) -> str:
    if data_class in JEWELS:
        return "Cranium"
    if data_class in JEWELLERY or data_class == "Belts":
        return "Collarbone"
    return "Jawbone" if data_class.startswith(_WEAPONS) else "Rib"


def bones(data_class: str, item_level: int) -> list[tuple[str, int]]:
    """(bone, minimum mod level) usable on an item."""
    kind = bone_kind(data_class)
    if kind == "Cranium":
        return [("Preserved Cranium", 0)]
    out = [(f"Gnawed {kind}", 0)] if item_level <= 64 else []
    return [*out, (f"Preserved {kind}", 0), (f"Ancient {kind}", ANCIENT_BONE_FLOOR)]


def can_desecrate(rarity: Rarity, already_desecrated: bool) -> bool:
    return rarity is Rarity.RARE and not already_desecrated


def lord_omen(data_class: str, tags: Collection[str]) -> str | None:
    """Lord omens only work on weapons and jewellery."""
    if not (data_class in JEWELLERY or data_class.startswith(_WEAPONS)):
        return None
    return next((omen for lord, omen in LORD_OMENS.items() if lord in tags), None)


# --- 8. Augments ----------------------------------------------------------------------------

SOCKET_BOUND_LINES = ("+1 Suffix Modifier allowed", EXTRA_CRAFTED)


def usable_sockets(item: Item) -> int:
    """Sockets that can take an augment. Filled ones can be overwritten unless socket-bound."""
    bound = sum(m.kind is ModKind.RUNE and m.text in SOCKET_BOUND_LINES for m in item.mods)
    return max(0, item.sockets - bound)


# --- 9. Fluxes ------------------------------------------------------------------------------

ELEMENTS = ("Fire", "Cold", "Lightning")
ELEMENT_FLUXES = {"Fire": "Blazing Flux", "Cold": "Chilling Flux", "Lightning": "Crackling Flux"}
_VOID = ((6, 10, 4, 7), (11, 15, 8, 11), (16, 20, 12, 15), (21, 30, 16, 19), (31, 40, 20, 23), (41, 45, 24, 27))


def can_flux(rarity: Rarity) -> bool:
    return rarity in (Rarity.MAGIC, Rarity.RARE)


def void_flux_result(resistance: float) -> tuple[int, int] | None:
    """Chaos resistance range a fire/cold/lightning resistance mod turns into."""
    return next(((low, high) for a, b, low, high in _VOID if a <= resistance <= b), None)


# --- 10. Quality ----------------------------------------------------------------------------

QUALITY_CAP = 50


def max_quality(base: int, bonus: int = 0) -> int:
    return min(QUALITY_CAP, base + bonus)


# --- Items nothing can be planned for -------------------------------------------------------


def blocked_reason(item: Item) -> str | None:
    if item.data_class is None:
        return f"{item.item_class} aren't covered by the bundled mod data."
    if item.corruptions:
        return "This item is corrupted, so its mods can't be changed."
    if item.mirrored:
        return "This item is mirrored, so it can't be changed."
    if item.unidentified:
        return "Identify this item first."
    if item.rarity is Rarity.UNIQUE:
        return "Unique items can't be crafted into something else."
    if item.item_level is None:
        return "The copied text has no item level."
    if any(m.kind is ModKind.EXPLICIT and m.side is None for m in item.mods):
        return "Some mods couldn't be read as prefix or suffix. Copy the item with Ctrl+Alt+C."
    return None
