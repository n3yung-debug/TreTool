# TreTool: PoE2 Craft Planner

A Windows desktop app for planning Path of Exile 2 crafts. Copy an item in game with Ctrl+Alt+C
and the app reads it from the clipboard. The full plan is in `CRAFT_PLANNER_SPEC.md`.

**Status:** Phase 5. The app reads items, shows live exchange prices and lists crafting routes. It builds into a single Windows `.exe`.

## Get the exe

Every push that changes the app builds `PoE2CraftPlanner.exe` on GitHub. Open the newest green
"Windows exe" run under Actions, download the `PoE2CraftPlanner` artifact (you need to be signed in
to GitHub) and unzip it. No Python or install needed. The exe isn't signed, so Windows may warn
about an unknown publisher.

## Asking questions

The Ask tab answers things like "Can I use an omen of sinistral crystallisation with an essence of the
abyss?", "best movement speed on boots" or "can I use an Exalted Orb on my item". It works offline from
the bundled data and `crafting-rules.md`. It isn't an AI: if those don't settle a question, it shows the
closest notes or says it doesn't know.

## Screenshots

Copying with Ctrl+Alt+C is always more accurate. If you can't copy, press Win+Shift+S, select just the
item box, then click "Screenshot from clipboard" (or load or drop an image file). Check every number in
the window that opens: nothing is planned until you confirm it. Windows only.

## After a game patch

This rereads the mod tables from poe2db (about a minute) and lists what changed. Use the live patch
number. Add `--check` to only look.

```bash
python tools/refresh_poe2db.py 1.0.2
```

Omens, essences, augments and `crafting-rules.md` are still updated by hand.

## Run from source

Needs Python 3.12 or newer.

```
python -m pip install -e ".[dev]"
python -m craftplanner.app
python -m pytest
```

## Safety

The app only reads the clipboard. It never reads or writes game memory, never injects into the
game, and never sends key presses or clicks to it. You copy each item yourself.

Settings, saved prices and manual prices are kept in `%APPDATA%\PoE2CraftPlanner\`.

## Data

Modifier data comes from [poe2db.tw](https://poe2db.tw) under CC BY-NC-SA 3.0, so this project is
non-commercial. Prices come from [poe.ninja](https://poe.ninja). Not affiliated with Grinding Gear Games.
