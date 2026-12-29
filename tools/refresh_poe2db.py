"""Refreshes data/poe2db/mods/ from poe2db.tw. Run it after a game patch:

    python tools/refresh_poe2db.py 1.0.2          # fetch, compare, and write if it looks right
    python tools/refresh_poe2db.py 1.0.2 --check  # only show what would change

The game version has to be typed in because the pages don't state it. Each page carries its
mods as JSON inside a script, so no browser is needed. Nothing is written unless every page
was read and passed the checks. Only mods/ and VERSION are written: the omen, essence and
augment lists and crafting-rules.md are kept by hand.
"""

import argparse
import html
import json
import re
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "poe2db"
URL = "https://poe2db.tw/us/{}"
USER_AGENT = "PoE2CraftPlanner-refresh/0.1 (personal non-commercial tool, one page every 2 seconds)"
PAUSE = 2.0
MAX_LOSS = 0.2  # a class that loses more of its mods than this is taken for a broken page

_BADGE = re.compile(r'<span[^>]*class="[^"]*\b(?:badge|d-none)\b[^"]*"[^>]*>.*?</span>', re.S)
_SIDES = {"1": "Prefix", "2": "Suffix"}


class RefreshError(Exception):
    pass


def plain(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", markup))).strip()


def page_data(page: str) -> dict:
    start = page.find("new ModsView(")
    if start < 0:
        raise RefreshError("no mod data on the page: poe2db may have changed its layout")
    try:
        return json.JSONDecoder().raw_decode(page, start + len("new ModsView("))[0]
    except json.JSONDecodeError as error:
        raise RefreshError(f"the mod data can't be read: {error}") from error


def groups(mods: list[dict]) -> list[tuple[list[str], list[dict]]]:
    """(tags, mods) per group of mods that exclude each other."""
    found: dict[str, tuple[list[str], list[dict]]] = {}
    for mod in mods:
        tags, members = found.setdefault(group_key(mod), ([], []))
        tags.extend(tag for tag in map(plain, mod["mod_no"]) if tag not in tags)
        members.append(mod)
    return list(found.values())


def group_key(mod: dict) -> str:
    return mod["ModFamilyList"][0] if mod["ModFamilyList"] else ""


def render(name: str, data: dict, when: str) -> str:
    out = [
        f"# poe2db /us/{name} | extracted {when} | format: T# affix-name i<min item level>: text [tags] {{families}}",
        "",
    ]
    for key, config in data["config"].items():
        mods = data.get(key)
        if not mods:
            continue
        title = plain(config["title"])
        sided = any(str(mod["ModGenerationTypeID"]) in _SIDES for mod in mods)
        for code, side in _SIDES.items() if sided else [("", "")]:
            out.append(f"## {title} {side}".rstrip())
            chosen = [m for m in mods if not sided or str(m["ModGenerationTypeID"]) == code]
            for tags, members in groups(chosen):
                families = family_text(members[0])
                out.append(f"- [{','.join(tags)}] {families}")
                out += tier_lines(members, families)
            out.append("")
    return "\n".join(out).rstrip("\n")


def family_text(mod: dict) -> str:
    """An item can only have one mod of a family, so the planner needs these."""
    return "{" + ",".join(mod["ModFamilyList"]) + "}"


def tier_lines(members: list[dict], families: str) -> list[str]:
    """poe2db numbers tiers by item level within the group, highest level first.

    A mod whose families differ from its heading's gets its own at the end of the line.
    """
    levels = sorted({int(mod["Level"]) for mod in members}, reverse=True)
    return [
        f"  T{levels.index(int(mod['Level'])) + 1} {plain(mod['Name'])} i{mod['Level']}: "
        f"{plain(_BADGE.sub('', mod['str']))}" + (f" {own}" if (own := family_text(mod)) != families else "")
        for mod in members
    ]


def mod_lines(text: str) -> Counter:
    """Every mod with its section and families, ignoring the date in the header."""
    lines, section, families = Counter(), "", ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:]
        elif line.startswith("- ["):
            families = line.partition("] ")[2]
        elif line.startswith("  "):
            own = "" if line.endswith("}") else f" {families}"
            lines[f"{section}: {line.strip()}{own}"] += 1
    return lines


def changes(old: str, new: str) -> tuple[list[str], list[str]]:
    """(removed, added)."""
    before, after = mod_lines(old), mod_lines(new)
    return sorted((before - after).elements()), sorted((after - before).elements())


def check(name: str, old: str, new: str) -> None:
    before, after = mod_lines(old).total(), mod_lines(new).total()
    if any(not any(line.startswith(f"Base {side}:") for line in mod_lines(new)) for side in _SIDES.values()):
        raise RefreshError("no normal prefixes or suffixes were found")
    if after < before * (1 - MAX_LOSS):
        raise RefreshError(f"only {after} mods, the current file has {before}. If the patch really did that, use --force")


def fetch(client: httpx.Client, name: str) -> str:
    for wait in (5, 20, None):
        try:
            response = client.get(URL.format(name))
            response.raise_for_status()
            return response.text
        except httpx.HTTPError as error:
            if wait is None:
                raise RefreshError(f"couldn't be fetched: {error}") from error
            time.sleep(wait)
    raise AssertionError


def refresh(version: str, *, write: bool, force: bool, client: httpx.Client, data: Path = DATA) -> int:
    files = sorted((data / "mods").glob("*.txt"))
    now = datetime.now(UTC)
    results: dict[Path, str] = {}
    problems, changed = [], 0
    for index, path in enumerate(files):
        if index:
            time.sleep(PAUSE)
        old = path.read_text(encoding="utf-8")
        try:
            page = page_data(fetch(client, path.stem))
            new = render(path.stem, page, now.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
            if not force:
                check(path.stem, old, new)
        except (RefreshError, KeyError, TypeError, ValueError) as error:
            problems.append(path.stem)
            detail = error if isinstance(error, RefreshError) else f"unexpected page layout ({error!r})"
            print(f"{path.stem}: PROBLEM: {detail}")
            continue
        results[path] = new
        removed, added = changes(old, new)
        changed += len(removed) + len(added)
        print(f"{path.stem}: {len(removed)} removed, {len(added)} added")
        for sign, lines in (("-", removed), ("+", added)):
            for line in lines:
                print(f"  {sign} {line}")
    if problems:
        print(f"\nNothing was written, because of problems with: {', '.join(problems)}")
        return 1
    if not write:
        print(f"\n{changed} changes. Nothing was written (--check).")
        return 0
    for path, text in results.items():
        path.write_text(text, encoding="utf-8", newline="\n")
    version_file = data / "VERSION"
    text = version_file.read_text(encoding="utf-8")
    text = re.sub(r"(?m)^game_version:.*$", f"game_version: {version}", text)
    text = re.sub(r"(?m)^extracted:.*$", f"extracted: {now:%Y-%m-%d}", text)
    version_file.write_text(text, encoding="utf-8", newline="\n")
    print(f"\n{changed} changes written for {version}. Run the tests, then rebuild the exe.")
    print("Omens, essences, augments and crafting-rules.md aren't refreshed: check the patch notes for those.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Refresh the mod data from poe2db.tw")
    parser.add_argument("game_version", help="the live patch, for example 1.0.2")
    parser.add_argument("--check", action="store_true", help="show the changes without writing them")
    parser.add_argument("--force", action="store_true", help="accept big losses of mods")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True) as client:
        return refresh(args.game_version, write=not args.check, force=args.force, client=client)


if __name__ == "__main__":
    sys.exit(main())
