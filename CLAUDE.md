# PoE2 Craft Planner

Spec: `CRAFT_PLANNER_SPEC.md`. Mechanics and Nick's tested results: `data/poe2db/crafting-rules.md`.
Build in the spec's phases, and update the phase notes below after each one.

## Commands

- `pip install -e ".[dev]"`, then `python -m pytest` and `python -m craftplanner.app`
- Python 3.12, PySide6, pydantic, httpx. Qt tests run offscreen (`tests/conftest.py`). On a bare Linux
  container Qt also needs `libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1`.

## Hard rules

- Clipboard and internet only. Never touch game memory or send input to the game.
- Never show a probability: the data has no spawn weights (`ModTier.weight` is the hook).
- Fixtures in `tests/fixtures/items/` are verbatim copies from Nick. Never edit one, and never
  invent one: text we made up belongs inline in `tests/test_parser.py`. `EXPECTED` in
  `tests/test_fixtures.py` must list every fixture.
- Keep the source tags (NICK-VALIDATED, INFERENCE, ...) when adding to `crafting-rules.md`.

## Item copy format (learned from the fixtures)

- Detect the format from `{ ... }` headers, not from the keys pressed. Nick's client gives the
  advanced text for plain Ctrl+C too. No real plain copy has been seen.
- Runes have no header, only a trailing `(rune)`, aren't named, and identical stats are summed.
- `{ Enhancement }` = anoint, `{ Corruption Enhancement }` = corruption mod.
- Crafted mods have generic names ("Essences", "Verisium"): identify them by text.
- Unrevealed desecrated mods are `{ Prefix Modifier "Veiled" }` with no "Desecrated" in the header.
- "34% Increased" in a header means the printed value is before that increase.
- Ranges can run high to low. Magic names are `<prefix> <base> <suffix>` on one line.
- Mod names aren't unique within a class ("Fecund" on belts): match name, tier and text.

## Data file quirks (`moddb.py`)

- One `- [tags]` group can hold several mods. A tier number that doesn't go down starts a new one.
  Tier numbers can have gaps.
- Multi-line mods are run together with no separator. Some essence rows are repeated.
- Desecrated mods on items can come from the Base sections as well as Desecrated Modifiers.
- Armour files are picked by required attributes, then by defences. Jewels by base name.

## Prices (`prices.py`)

- Held in Divine. The reference currency and the Exalted rate come from the `core` block.
- poe.ninja gives traded value, not trade counts. "Units traded" = `volumePrimaryValue / primaryValue`;
  the time window it covers isn't documented. The spec's "10 trades" threshold is applied to units.
- `PriceBook.get()` returning None means "price needed". Never treat it as zero.
- A type that fails keeps its older prices with their older time. Without Currency nothing is usable.
- Fluxes are under `Expedition`. Items nobody has traded are simply missing (on 2026-12-28 that
  included 17 of the omens, e.g. both Coronation omens and Omen of Greater Annulment).
- Tests never use the network. `tests/fixtures/prices/` holds two real responses.

## Corrections to the spec

- Rare jewels cap at 2 prefixes + 2 suffixes, not 3 + 3.
- Regular essences also add a crafted mod and ignore item level.

## Phase notes

### Phase 1: parser and data (2026-12-28)

- Built: `item_parser`, `moddb`, slot counts in `rules`, `clipboard_watch`, a basic window.
- Tested: all 12 fixtures (class, base, item level, rarity, side, tier, flags), data loading,
  the clipboard listener and window offscreen on Linux.
- Uncertain: not yet run on Windows or beside the game. Plain copies are only tested with text made
  by stripping headers. No fixture for mirrored, unidentified or Time-Lost items.
- Open question: does a regular essence block a later Perfect Essence, Alloy or Breach? Assume yes.

### Phase 2: prices (2026-12-28)

- Built: poe.ninja client, per-league cache, manual prices, settings, Prices tab, always-on-top.
- Tested: live fetch of all 13 types for Nick's league (520 prices, 1 Divine = 161 Exalted), offline
  start from cache, failures and retries, manual price editing.
- Uncertain: not run on Windows. With the default threshold of 10, 395 of 520 items count as thin in
  Hardcore: Nick to decide on a better number. Bloodvial names aren't in the data, so he adds them.
