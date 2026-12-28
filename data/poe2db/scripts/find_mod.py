#!/usr/bin/env python3
"""Look up PoE2 modifier tiers in the poe2db extracts.

Usage:
  python3 find_mod.py <item-class|all> "<text to match>" [--ilvl N] [--section "Base Suffix"]

Examples:
  python3 find_mod.py Amulets "Melee Skills" --ilvl 79
  python3 find_mod.py all "Chaos Resistance" --ilvl 82 --section Base
  python3 find_mod.py One_Hand_Maces "Physical Damage"

For each matching mod group it prints every tier, marks the tiers the item level
allows, and names the best tier available at that item level. Matching is
case-insensitive plain text against the mod line.
"""
import argparse, pathlib, re, sys

MODS = pathlib.Path(__file__).resolve().parent.parent / "mods"
TIER = re.compile(r"^\s+(T\d+)\s+(.*?)\s+i(\d+):\s+(.*)$")
SINGLE = re.compile(r"^- i(\d*):\s+(.*)$")


def parse(path):
    section, group, out = None, None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif line.startswith("- ["):
            group = {"section": section, "tags": line[2:].strip(), "tiers": []}
            out.append(group)
        elif (m := TIER.match(line)) and group is not None:
            group["tiers"].append((m.group(1), m.group(2), int(m.group(3)), m.group(4)))
        elif m := SINGLE.match(line):
            lvl = int(m.group(1)) if m.group(1) else 0
            out.append({"section": section, "tags": "", "tiers": [("T1", "-", lvl, m.group(2))]})
            group = None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("item_class")
    ap.add_argument("text")
    ap.add_argument("--ilvl", type=int)
    ap.add_argument("--section", help="substring of the section name, e.g. 'Base' or 'Desecrated'")
    a = ap.parse_args()
    files = sorted(MODS.glob("*.txt")) if a.item_class == "all" else [MODS / f"{a.item_class}.txt"]
    if not all(f.exists() for f in files):
        sys.exit("Unknown class. Available: " + ", ".join(p.stem for p in sorted(MODS.glob("*.txt"))))
    needle = a.text.lower()
    for f in files:
        for g in parse(f):
            if a.section and a.section.lower() not in (g["section"] or "").lower():
                continue
            if not any(needle in t[3].lower() for t in g["tiers"]):
                continue
            print(f"\n[{f.stem}] {g['section']} {g['tags']}")
            hits = [t for t in g["tiers"] if needle in t[3].lower()]
            ok = [t for t in hits if a.ilvl is None or t[2] <= a.ilvl]
            for t in hits:
                mark = "  " if a.ilvl is None else ("OK" if t[2] <= a.ilvl else "--")
                print(f"  {mark} {t[0]:>4} {t[1]:<22} ilvl {t[2]:>3}: {t[3]}")
            if a.ilvl is not None:
                best = min(ok, key=lambda t: int(t[0][1:])) if ok else None
                print(f"  => best at ilvl {a.ilvl}: {best[0] + ' ' + best[3] if best else 'none (item level too low)'}")


if __name__ == "__main__":
    main()
