"""Crafting rules. Phase 1 has the slot counts only; the rest of Section 6 is Phase 3."""

import re

from .models import Item, ModKind, Rarity, Side

# Base name prefix -> (extra prefixes, extra suffixes). Source: crafting-rules.md.
_AFFIX_BASES = {"Gloam": (-1, 1), "Tenebrous": (-2, 2), "Dusk": (1, -1)}
_EXTRA_SLOT = re.compile(r"^\+(\d+) (Prefix|Suffix) Modifiers? allowed")


def slot_cap(item: Item, side: Side) -> int:
    if item.rarity is Rarity.MAGIC:
        cap = 1
    elif item.rarity is Rarity.RARE:
        cap = 2 if item.item_class == "Jewels" else 3
    else:
        return 0
    if item.rarity is Rarity.RARE:
        for word, change in _AFFIX_BASES.items():
            if item.base.startswith(word + " "):
                cap += change[0 if side is Side.PREFIX else 1]
    for mod in item.mods:
        for line in mod.lines:
            if (m := _EXTRA_SLOT.match(line)) and m[2].lower() == side.value:
                cap += int(m[1])
    return cap


def open_slots(item: Item, side: Side) -> int | None:
    """Free slots on a side, or None when an unplaced mod makes that unknowable."""
    if any(m.kind is ModKind.EXPLICIT and m.side is None for m in item.mods):
        return None
    return max(0, slot_cap(item, side) - len(item.side_mods(side)))
