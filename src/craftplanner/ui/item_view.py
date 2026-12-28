"""Renders a parsed item as rich text."""

from html import escape

from ..models import Item, ItemMod, ModKind, Side
from ..rules import open_slots, slot_cap

_COLOURS = {Side.PREFIX: "#7fb2ff", Side.SUFFIX: "#ffc266"}
_GROUPS = (
    ("Corruption", ModKind.CORRUPTION),
    ("Enchantment", ModKind.ENCHANT),
    ("Socketed", ModKind.RUNE),
    ("Implicit", ModKind.IMPLICIT),
    ("Unique", ModKind.UNIQUE),
)


def _mod_html(mod: ItemMod) -> str:
    colour = _COLOURS.get(mod.side, "#dddddd")
    text = "<br>".join(escape(line) for line in mod.lines)
    if mod.unrevealed:
        text = "Unrevealed desecrated modifier"
    details = []
    if mod.tier is not None:
        details.append(f"T{mod.tier}")
    if mod.name and not mod.unrevealed:
        details.append(escape(mod.name))
    if mod.scaling_percent:
        details.append(f"value before {mod.scaling_percent:+d}%")
    if mod.ambiguous:
        details.append("unclear: use Ctrl+Alt+C")
    details += [flag for flag in ("fractured", "crafted", "desecrated") if getattr(mod, flag)]
    note = f" <span style='color:#999999'>[{', '.join(details)}]</span>" if details else ""
    return f"<p style='margin:3px 0; color:{colour}'>{text}{note}</p>"


def item_html(item: Item, socket_sources: dict[str, list[list[str]]] | None = None) -> str:
    facts = [item.rarity.value, item.item_class]
    if item.item_level is not None:
        facts.append(f"item level {item.item_level}")
    if item.quality is not None:
        kind = f" ({item.quality_type})" if item.quality_type else ""
        facts.append(f"quality {item.quality}%{kind}")
    status = [
        label
        for label, on in (
            ("Corrupted", item.corruptions == 1),
            ("Twice Corrupted", item.corruptions == 2),
            ("Mirrored", item.mirrored),
            ("Fractured", item.fractured),
            ("Unidentified", item.unidentified),
        )
        if on
    ]
    out = [f"<h2 style='margin:0'>{escape(item.name or item.base)}</h2>"]
    if item.name:
        out.append(f"<p style='margin:0'>{escape(item.base)}</p>")
    out.append(f"<p>{escape(' · '.join(facts))}</p>")
    if status:
        out.append(f"<p style='color:#ff7777'><b>{', '.join(status)}</b></p>")
    for warning in item.warnings:
        out.append(f"<p style='color:#ffcc55'>⚠ {escape(warning)}</p>")

    for title, kind in _GROUPS:
        mods = [m for m in item.mods if m.kind is kind]
        if mods:
            out.append(f"<h4 style='margin:8px 0 0'>{title}</h4>")
        for mod in mods:
            out.append(_mod_html(mod))
            sources = (socket_sources or {}).get(mod.text)
            if sources:
                options = " or ".join(" + ".join(names) for names in sources[:3])
                out.append(f"<p style='margin:0; color:#999999'>Could be: {escape(options)}</p>")

    for side in Side:
        cap = slot_cap(item, side)
        mods = item.side_mods(side)
        if not cap and not mods:
            continue
        free = open_slots(item, side)
        state = "open slots unknown" if free is None else f"{free} open"
        out.append(f"<h4 style='margin:8px 0 0'>{side.value.title()}es {len(mods)}/{cap} ({state})</h4>")
        out += [_mod_html(m) for m in mods]
    unplaced = [m for m in item.mods if m.kind is ModKind.EXPLICIT and m.side is None]
    if unplaced:
        out.append("<h4 style='margin:8px 0 0'>Prefix or suffix unknown</h4>")
        out += [_mod_html(m) for m in unplaced]
    return "".join(out)
