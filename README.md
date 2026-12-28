# TreTool: PoE2 Craft Planner

A Windows desktop app for planning Path of Exile 2 crafts. Copy an item in game with Ctrl+Alt+C
and the app reads it from the clipboard. The full plan is in `CRAFT_PLANNER_SPEC.md`.

**Status:** Phase 1. The app reads items and shows them. Prices and crafting routes aren't built yet.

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

## Data

Modifier data comes from [poe2db.tw](https://poe2db.tw) under CC BY-NC-SA 3.0, so this project is
non-commercial. Not affiliated with Grinding Gear Games.
