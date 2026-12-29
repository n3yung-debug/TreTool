"""The refresh tool, on a made-up page in poe2db's layout. Never uses the network."""

import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import refresh_poe2db as tool

VERSION = "poe2db.tw extract\ngame_version: 1.0.1\nextracted: 2026-12-28\nlicence: x\n"


def mod(name, level, side, family, text, *tags):
    return {
        "Name": name, "Level": level, "ModGenerationTypeID": side, "ModFamilyList": family.split(), "str": text,
        "mod_no": [f'<span class="badge">{tag}</span>' for tag in tags],
    }  # fmt: skip


def page(*extra):
    data = {
        "ids": [1, 2],
        "normal": [
            mod("Hale", "1", "1", "Life", '<span class="mod-value">+(10—19)</span> to maximum Life', "Life"),
            mod("Robust", "38", "1", "Life", "+(80—99) to maximum Life", "Life"),
            mod("of the Mage", 10, "2", "Gem", '+1 to <b>Spell</b><span class="badge">x</span>', "Caster"),
            mod("of Combat", "5", "2", "Gem Other", "+1 to Melee &amp; more", "Attack"),
            *extra,
        ],
        "corrupted": [mod("Corr1", "1", "5", "Mana", "+5 Mana")],
        "config": {"normal": {"title": "Base"}, "corrupted": {"title": "<a>Corrupted</a>"}, "elder": {"title": "E"}},
    }
    return f"<script>new ModsView({json.dumps(data)});</script>"


EXPECTED = """# poe2db /us/Rings | extracted NOW | format: T# affix-name i<min item level>: text [tags] {families}

## Base Prefix
- [Life] {Life}
  T2 Hale i1: +(10—19) to maximum Life
  T1 Robust i38: +(80—99) to maximum Life

## Base Suffix
- [Caster,Attack] {Gem}
  T1 of the Mage i10: +1 to Spell
  T2 of Combat i5: +1 to Melee & more {Gem,Other}

## Corrupted
- [] {Mana}
  T1 Corr1 i1: +5 Mana"""


def test_render():
    assert tool.render("Rings", tool.page_data(page()), "NOW") == EXPECTED


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(tool.time, "sleep", lambda _: None)
    (tmp_path / "mods").mkdir()
    for name in ("Belts", "Rings"):
        (tmp_path / "mods" / f"{name}.txt").write_text(EXPECTED, encoding="utf-8")
    (tmp_path / "VERSION").write_text(VERSION, encoding="utf-8")
    return tmp_path


def run(data, pages, **options):
    def answer(request):
        body = pages[request.url.path.rsplit("/", 1)[-1]]
        return httpx.Response(200, text=body) if body else httpx.Response(500)

    client = httpx.Client(transport=httpx.MockTransport(answer))
    return tool.refresh("1.0.2", client=client, data=data, **{"write": True, "force": False} | options)


def test_writes_changes_and_version(data, capsys):
    new = mod("Virile", "54", "1", "Life", "+(120—139) to maximum Life", "Life")
    assert run(data, {"Belts": page(), "Rings": page(new)}) == 0
    text = (data / "mods" / "Rings.txt").read_text(encoding="utf-8")
    assert "  T1 Virile i54: +(120—139) to maximum Life" in text and "  T3 Hale i1" in text
    assert "game_version: 1.0.2" in (data / "VERSION").read_text(encoding="utf-8")
    assert "Belts: 0 removed, 0 added" in capsys.readouterr().out


NO_PREFIXES = page().replace('"1", "ModFamilyList"', '"2", "ModFamilyList"')


@pytest.mark.parametrize("bad", [None, "<html>new layout</html>", NO_PREFIXES])
def test_one_bad_page_writes_nothing(data, bad):
    new = mod("Virile", "54", "1", "Life", "+(120—139) to maximum Life", "Life")
    assert run(data, {"Belts": page(new), "Rings": bad}) == 1
    assert (data / "mods" / "Belts.txt").read_text(encoding="utf-8") == EXPECTED
    assert (data / "VERSION").read_text(encoding="utf-8") == VERSION


def test_check_writes_nothing(data):
    new = mod("Virile", "54", "1", "Life", "+(120—139) to maximum Life", "Life")
    assert run(data, {"Belts": page(new), "Rings": page()}, write=False) == 0
    assert (data / "mods" / "Belts.txt").read_text(encoding="utf-8") == EXPECTED


def test_big_losses_need_force(data):
    path = data / "mods" / "Rings.txt"
    path.write_text(EXPECTED.replace("## Corrupted", "  T1 a i1: b\n  T1 c i1: d\n## Corrupted"), encoding="utf-8")
    assert run(data, {"Belts": page(), "Rings": page()}) == 1
    assert run(data, {"Belts": page(), "Rings": page()}, force=True) == 0
