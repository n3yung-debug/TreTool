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
- Headings end with `{families}`. A mod whose families differ has its own `{...}` after its text.
- The page JSON also has `DropChance`. poe2db
  says weights can't be got from the game files, so never use `DropChance` as odds.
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

## Planner (`rules.py`, `planner.py`)

- `rules.py` holds small pure checks, one test or more per Section 6 rule. `planner.py` combines them.
- Cheapest-first search over (item state, missing targets). The path assumes every gamble works.
- A step is guaranteed only if every possible outcome leads to the same place. A wanted mod in the
  removal pool makes it a gamble with a risk marker.
- Routes sort: guaranteed first, then fully priced, then cost. Never add odds or expected cost.
- An item can have one mod per family (`ModLadder.families`), prefix or suffix, across Base, essence,
  alloy and desecrated mods. All 10 real items it applies to agree. "+ Strength, Dexterity or Intelligence" essences
  exist in three families, so nothing blocks them (it isn't known which one you get).
- `tests/test_planner.py::test_no_step_ever_breaks_a_rule` checks every state from random targets.
  Extend it when adding a new kind of step.
- Assumptions, none confirmed in game:
  - An essence or alloy isn't offered while a weaker version of the same mod is on the item.
  - A Necromancy omen isn't offered when only one side is open or removable (Nick's side rule).
  - Crystallisation omens aren't combined with Bloodbound Essence or Essence of the Sanguar: the game's ids
    don't class them as Corrupted Essences (`rules.crystallisation_applies`).
  - Liquid Emotions add a crafted mod like Potent Liquid Contempt does. Crystallisation omens don't
    name them, so they aren't combined.
  - Perfect Essences and Alloys ignore item level, as regular essences do.
- Not planned: Bloodvials and unlocked pools (Genesis Tree, Otherworldly, socket-bound unlockers),
  Vaal/corruption, Fracturing Orb, catalysts, Recombinators, Alchemy, marking several mods in one
  reforge, "+ Strength, Dexterity or Intelligence" essences as a source for one attribute.

## Corrections to the spec

- If the essence's side is full, the game removes from that side, so a Crystallisation omen is
  wasted there. The spec's Section 7 example only needs the omen when that side has room.
  Source: guides found 2026-12-28 (mobalytics, pathofexile.com forum).
- One desecrated mod per item (conquestcapped). Collarbones also cover belts; Craniums are for jewels.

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

### Phase 3: rules and planner (2026-12-28)

- Built: Section 6 checks, route search, target picker, keep list, routes table, Settings tab.
- Tested: every Section 6 rule, the spec's amulet example, Breach blocking an essence, the side rule,
  fluxes, forgemark lockout, and a random sweep over all plannable fixtures.
- Uncertain: the assumptions listed under Planner. No route has been carried out in game yet.

### Phase 4: packaging (2026-12-28)

- Built: `packaging/craftplanner.spec` (one-file, windowed) and `.github/workflows/windows-exe.yml`.
  PyInstaller can't build for Windows from Linux, so the exe only comes from that workflow.
- Tested on GitHub's Windows machine: the whole test suite, `--self-test` on the exe with Python off
  the PATH, then a normal start that stayed up, fetched prices, cached them in `%APPDATA%` and wrote
  nothing next to the exe.
- Crashes go to `%APPDATA%\PoE2CraftPlanner\error.log`.
- Uncertain: not run on Nick's PC or beside the game. The exe is unsigned. Artifacts expire after
  90 days.

### Phase 5: screenshots and data refresh (2026-12-29)

- Built: `ocr.py` (Windows OCR through the winrt packages, wording corrected against known mods, numbers
  never "corrected" to fit a range), `ui/screenshot_dialog.py` (nothing is used until confirmed),
  `(prefix)`/`(suffix)` hints in the parser, and `tools/refresh_poe2db.py`.
- The refresh tool uses plain HTTP, not Playwright as the spec says: the mods are JSON in the raw page.
- Tested: OCR in the built exe on GitHub's Windows machine with a made-up picture. The refresh tool
  reproduced all 8,797 mods of the 1.0.1 files. Its only differences are extra tags in 13 headings, which
  the app doesn't use.
- Uncertain: no real game screenshot has been tried (game font, transparent background, advanced text).
- Fixed afterwards: headings used to stand in for families, so an essence mod could be planned next to a
  normal mod that excludes it. The mod files were rewritten with families; the mods themselves are the same.

### Ask tab (2026-12-29, asked for by Nick after Phase 5)

- Built: `ask.py` and `ui/ask_view.py`. Offline and rule-based, because the spec rules out accounts and API
  keys. New facts go in `crafting-rules.md` (its bullets are searched) or `rules.py`, not into canned answers.
- A verdict needs the item text, mod tables or a rule behind it. Otherwise: closest notes, or "I don't know".
- Tested: the questions in `tests/test_ask.py`, including typos, slang and a loaded item.
- Uncertain: which mod Essence of the Breach takes with 3 suffixes and 1 prefix. Guides say any removable
  mod, Nick recalls only the prefix. The Abyss details come from search excerpts of poe2wiki.
