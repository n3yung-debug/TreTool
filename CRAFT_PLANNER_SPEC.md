# PoE2 Craft Planner: build spec for Claude Code

**Owner:** Nick · **Written:** 2026-12-28 · **Target game version:** Path of Exile 2 1.0.1, league
**HC Conquerors of Wraeclast** (Hardcore). **Platform:** Windows 10/11, delivered as one `.exe`.

Read this whole file before writing code. Then create a `CLAUDE.md` in the repo that records the
conventions you settle on, and keep it current as you work.

---

## 1. What it does

A desktop app for planning PoE2 crafts:

1. The user copies an item in game with **Ctrl+Alt+C** (advanced copy) or **Ctrl+C**. The app
   picks it up from the clipboard automatically. Fallback: paste the text in, or (later) give
   it a screenshot.
2. The app parses the item: class, base type, rarity, item level, quality, every modifier,
   and which mods are prefix / suffix / implicit / fractured / desecrated / crafted /
   enchant (rune).
3. The user chooses the **desired outcome**: one or more target mods, each with a minimum
   tier, picked from lists filtered to what can roll on that base at that item level.
4. The app lists the **routes** from the current item to the target. Each step names the
   currency or omen, says whether it's **guaranteed** or a **gamble**, and shows its **cost**
   from live Hardcore exchange prices. Routes are ranked cheapest first.

It only reads the clipboard and the internet. It never touches the game (see Section 9).

---

## 2. Tech stack (use this unless there's a strong reason not to, and record it in CLAUDE.md)

- **Python 3.12**, **PySide6** (Qt) GUI, **httpx** for HTTP, **pydantic** for data models,
  **pytest** for tests.
- Package with **PyInstaller** into one `--onefile --windowed` exe. Bundle the data files.
  Writable files (price cache, settings, user overrides) go in `%APPDATA%\PoE2CraftPlanner\`,
  never next to the exe.
- No accounts, no API keys, no telemetry.

Suggested layout:
```
src/craftplanner/
  app.py              # Qt entry point
  clipboard_watch.py  # clipboard listener
  item_parser.py      # PoE2 item text -> Item model
  moddb.py            # loads data/poe2db/mods/*.txt into a queryable model
  rules.py            # crafting rules / validity checks (Section 6)
  planner.py          # route generation + costing (Section 7)
  prices.py           # poe.ninja fetch, cache, overrides (Section 5)
  ocr.py              # screenshot path (phase 3)
  ui/                 # windows and widgets
data/poe2db/          # bundled reference data (Section 4)
tests/fixtures/items/ # real copied item texts
tools/refresh_poe2db.py  # data refresh (Section 4)
```

---

## 3. Input: reading the item

### Clipboard (phase 1, primary)
- Watch the clipboard (Qt `QClipboard.dataChanged`). When new text looks like a PoE2 item
  (starts with `Item Class:` and contains `Rarity:`), parse it and load it into the main
  window. Ignore everything else.
- Support both copy formats. Sections are separated by lines of `--------`.
  - **Ctrl+C:** item class, rarity, name, base, requirements, item level, mod lines.
  - **Ctrl+Alt+C (advanced):** adds per-mod headers such as `{ Prefix Modifier "Name" (Tier: N) }`
    plus tags. Use it to tell prefix from suffix and to read tiers directly. Prefer it.
- **Don't guess the exact format from memory.** Nick will paste real copies of his items into
  `tests/fixtures/items/` (both formats, several item classes, including fractured,
  desecrated, corrupted, socketed-rune and magic items). Build the parser against those, and
  write a test per fixture. If a fixture is missing for a case, ask him for one.
- With plain Ctrl+C, work out prefix/suffix and tier by matching each mod line against the
  class's mod table (Section 4). Where that's ambiguous (same text on both sides, or hybrid
  mods), flag it in the UI and ask the user to use Ctrl+Alt+C.
- A manual "Paste item" box does the same thing for text pasted by hand.

### Screenshot (phase 3, optional)
- "Load screenshot" button plus drag-and-drop of an image. OCR it with the Windows built-in
  OCR (`Windows.Media.Ocr` via the `winrt` packages) so no extra install is needed; Tesseract
  is the fallback if that proves unreliable.
- OCR text goes through a cleanup step, then the same parser. **Always** show the parsed
  result for the user to confirm or fix before planning, because OCR misreads numbers.
- Clipboard is far more accurate. Present the screenshot path as the fallback.

---

## 4. Reference data (bundled)

Source: **poe2db.tw**, extracted live on 2026-12-28 for game version 1.0.1. Nick will put the
files in `data/poe2db/` (they come from the zip that came with this spec):

| File | Contents |
|---|---|
| `mods/<Class>.txt` | Full tier ladders for 22 classes: Two_Hand_Swords, One_Hand_Swords, One_Hand_Maces, Amulets, Rings, Belts, Helmets/Gloves/Boots/Body_Armours in `_str`, `_int`, `_dex_int`, and jewels Ruby, Emerald, Sapphire, Diamond |
| `omens-raw.txt` | All 50 omens with exact text |
| `essences-raw.txt` | 97 essences, incl. Perfect, special essences and 13 Alloys, with per-slot values |
| `augments-raw.txt` | 319 runes, idols, soul cores and socket-bound augments |
| `crafting-rules.md` | Mechanics, lockouts, crafting order and Nick's tested results, with source tags |
| `scripts/find_mod.py` | Reference parser for the mod files (reuse its logic) |

**Mod file format:**
```
## Base Prefix                         <- section
- [Damage,Physical,Attack]             <- one mod group (tags)
  T9 Glinting i1: Adds (2—3) to (5—7) Physical Damage
  T1 Flaring i75: Adds (34—51) to (58—86) Physical Damage
```
`T#` = tier (T1 best), then affix name, then `i<min item level>`, then the mod text. Ranges use
an em dash `—`. Sections per class: Base Prefix/Suffix, Bloodmarks Prefix/Suffix, Thrud's Might
(and similar unlocked pools), Desecrated Modifiers, Essence, Perfect Essence / Alloy, Rune,
Unique Rune, Soul Core, Idol, Bonded Modifiers, Corrupted, Yaomac's Orb of Sacrifice. Lines
starting `- i<n>:` are single-tier mods.

**Important limits:**
- **No spawn weights.** poe2db doesn't publish them, so the data has none. Never show a
  probability as if it came from this data (see Section 7). Leave a clean place in the
  model for weights so they can be added later from another source.
- Classes not listed (bows, staves, quarterstaves, shields, Dex-only / Str-Dex / Str-Int
  armour, flasks, waystones) aren't covered. Say so in the UI when such an item is pasted.
- The data is CC BY-NC-SA 3.0 (poe2db's wiki licence). Credit poe2db in the About box; keep
  the app non-commercial.

**Refresh tool** (`tools/refresh_poe2db.py`, phase 4): poe2db builds its tier tables with page
JavaScript, so a plain HTTP fetch returns almost nothing. Use **Playwright** (headless Chromium)
to open `https://poe2db.tw/us/<Class>`, then run the same extraction logic used on 2026-12-28:
for each `h5.identify-title` section inside `#ModifiersCalc`, read each `.mod-title`, open its
`data-bs-target` modal, and read the rows (`tier`, `name`, `ilvl`, mod text with `.badge` and
`.d-none` elements stripped). Write the same file format. Record the game version and date in
a `data/poe2db/VERSION` file, and show it in the app's status bar.

---

## 5. Prices (live, Hardcore)

**Source:** poe.ninja's public economy API (no key needed):
```
GET https://poe.ninja/poe2/api/economy/leagues
GET https://poe.ninja/poe2/api/economy/exchange/current/overview?league=<league>&type=<type>
```
- League id for Nick: **`HC Conquerors of Wraeclast`** (from the leagues endpoint). Default to
  it, with a league dropdown filled from the leagues endpoint.
- Types that returned data on 2026-12-28: `Currency` (49), `Fragments` (23), `Abyss` (14:
  bones, Gazes), `Ritual` (32: omens and sagas), `Essences` (68), `Runes` (91), `Expedition`
  (11), `Delirium` (21), `Breach` (21: catalysts, splinters), `SoulCores` (43), `Idols` (35),
  `UncutGems` (41), `LineageSupportGems` (69). `Omens` and `Talismans` returned 0 lines;
  omens are under `Ritual`. Fluxes appeared in the results too (find which type at build time).
- Response: `items` (id, name, category, `detailsId`) and `lines` (id, `primaryValue`,
  `volumePrimaryValue`, `maxVolumeCurrency`, `maxVolumeRate`). `primaryValue` was in
  **Divine Orbs** on 2026-12-28 (1 Divine ≈ 165 Exalted that day). Check the `core` block at
  runtime rather than hard-coding the reference currency.
- Show every cost in **Exalted and Divine**, with the snapshot time.
- **Cache** to `%APPDATA%`; refresh at most once an hour (poe.ninja updates about hourly), plus
  a manual Refresh button. Send a descriptive `User-Agent`. Back off on errors and fall back
  to the cache with a visible "prices from <time>" warning.
- **Low volume:** show trade volume next to each price and flag anything below a threshold
  (setting, default 10 trades) as "thin market, may be off".
- **Not on poe.ninja's exchange:** league Forgemarks (Crimson/Sanguine/Sovereign Iron, Scarlet/
  Incurable/Undying Hide, Vermilion/Auric/Eternal Gold, Sanguar Resin/Thread/Oil, Raw
  Bloodstone), Bloodvials, and the 13 Alloys. Provide a **manual price table** the user can
  edit (saved in `%APPDATA%`), and mark those costs "manual price, entered <date>". A route
  that needs an unpriced item shows "price needed" instead of a number.
- Optional later: GGG's official Currency Exchange API (it has public access) as a second
  source to cross-check expensive steps.

---

## 6. Crafting rules the engine must enforce

Full detail and sources are in `data/poe2db/crafting-rules.md`. Encode these as checks in
`rules.py`, each with a unit test:

1. **Slots:** magic = 1 prefix + 1 suffix; rare = 3 + 3. "+1 Suffix Modifier allowed" (e.g.
   the Serle's Triumph augment) raises the suffix cap by one. Affix-count bases: Gloam −1
   prefix/+1 suffix, Tenebrous −2/+2, Dusk +1/−1.
2. **Item level gates tiers.** A tier can only roll if item level ≥ its `i<n>`.
3. **Omen side rule (Nick's standing rule):** never recommend a Sinistral/Dextral omen
   (Exaltation, Coronation, Necromancy, Annulment, Erasure, Crystallisation) unless BOTH sides
   are available. If only one side can take a mod, the plain orb can only land there, so the
   omen is wasted money.
4. **One crafted mod per item.** Essence of the Breach, Perfect/Corrupted Essences and Alloys
   add a crafted mod; a second one is blocked (Nick tested: Breach blocked a Perfect Essence).
   Astrid's Creativity (augment) allows one more.
5. **Perfect / Corrupted Essences and Alloys remove a random mod** before adding theirs.
   Crystallisation omens pick the side. With only one removable mod on that side, the result
   is guaranteed.
6. **Lockouts and order:** reforge (Forgemarks / Bloodmarks) first, then Breach / Fracturing
   Orb / desecration, catalysts last. A fractured mod blocks Forgemarks; a reforged item can't
   be reforged again; desecrated mods can't be fractured; fractured mods can't be removed.
7. **Desecration:** bone type must match the slot (Jawbone weapon/quiver, Rib armour,
   Collarbone jewellery); Gnawed only on item level ≤ 64; Abyssal-Lord mods need ilvl 65.
   On a full item, desecration deletes a random mod first.
8. **Augments** can be replaced but not removed; **Socket-bound** ones can't be replaced.
   "Bonded" lines only count for the Shaman notable Wisdom of the Maji or Fox Idol setups:
   ignore them by default (setting to include).
9. **Fluxes** work on magic/rare only (not uniques) and move resistance between elements,
   never add it. Void Flux converts ONE random fire/cold/lightning res mod to chaos at a lower
   value (table in crafting-rules.md).
10. **Quality cap** 50%; Essence of the Breach (jewellery only) gives +20% max quality.
11. **Omen of Greater Annulment:** poe2db lists it, other sources say it was removed. Don't
    use it in routes unless the user turns on a setting saying they own one.
12. **Hardcore:** label any step that can destroy a good mod or brick the item with a clear
    "risk" marker.

---

## 7. Route planner

**Input:** parsed item + target mods (each: mod group, minimum tier, optional "must be this
side"). **Output:** ranked routes.

1. **Diff** the current item against the target: mods to keep, mods to remove, mods to add,
   and open prefix/suffix slots. Fractured mods are fixed.
2. **Candidate methods** per missing mod, from the data:
   - Essences / Perfect Essences / Alloys that give exactly that mod for this slot
     (`essences-raw.txt`, plus each class file's Essence sections): **guaranteed** mod.
   - Desecration (with Necromancy omens only if Rule 3 allows) for desecrated mods:
     **gamble** (pick 1 of 3; Abyssal Echoes rerolls once).
   - Exalted Orb (with Homogenising / Catalysing omens where they apply): **gamble**.
   - Runes / soul cores / idols for socket mods: **guaranteed**.
   - Forgemark reforge (league): **gamble**, and subject to the lockout rules.
   - Removal: Annulment (+ Sinistral/Dextral or Light omens per rules), Chaos Orb with
     Whittling/Erasure omens: guaranteed only when exactly one candidate mod can be hit.
3. **Build routes** as ordered step lists that respect Section 6 (slots, order, lockouts,
   crafted-mod limit). Cap the search (e.g. depth 8, top 20 routes) and dedupe.
4. **Cost each step** from Section 5: currency + omen + bone/essence/etc. Sum for the route.
5. **Gambles:** without weights, show **cost per attempt** and "success odds unknown (no
   published weights)". Don't invent probabilities or expected values. Rank guaranteed-only
   routes by total cost; list gamble routes after them by per-attempt cost, clearly separated.
   Leave hooks so expected cost can be shown later if weights are added.
6. **Explain each route** in plain steps, for example:
   1. Omen of Dextral Crystallisation + Perfect Essence of Battle (+3 Attack Skills):
      removes the only suffix that isn't fractured, adds the mod. Guaranteed. ~X ex
   2. ...
   Every number shows its source: "poe.ninja HC, <time>" or "manual price <date>".

---

## 8. UI (keep it simple)

- **Main window:** left = parsed item (mods coloured by prefix/suffix, fractured/desecrated/
  crafted badges, item level, open slots); right = target picker (search box over mods valid
  for this class and item level, with tier dropdowns); bottom = routes table (cost ex/div,
  guaranteed/gamble, risk flag, step count), click to expand steps.
- **Status bar:** league, price snapshot time, data version (`VERSION`), clipboard listener
  on/off.
- **Settings:** league, thin-market threshold, include Bonded lines, owns Greater Annulment,
  manual price table, always-on-top toggle (useful beside the game).
- Optional: global hotkey to show/hide the window. It must not send any key presses to the game.

---

## 9. Game rules and safety (hard requirements)

- **Never read or write game memory, never inject into the game process, never send input
  to the game** (no simulated key presses, no clicks, no macros). The user copies the item
  themselves; the app only listens to the clipboard. This keeps it in line with GGG's
  third-party tool policy (tools may not automate gameplay or read game memory). Note this in
  the README.
- No login to pathofexile.com, no session cookies (POESESSID), no trade-site scraping in v1.
- Respect poe.ninja and poe2db: low request rates, caching, a clear User-Agent.

---

## 10. Build phases and acceptance checks

1. **Parser + data:** clipboard listener, both copy formats, `moddb` loaded from the bundled
   files. *Done when:* every fixture in `tests/fixtures/items/` parses into the right class,
   base, item level, rarity and prefix/suffix/tier for each mod, with tests passing.
2. **Prices:** poe.ninja client, cache, manual table, ex/div display. *Done when:* the app
   shows a Hardcore price list with snapshot time and volumes, and works offline from cache.
3. **Rules + planner:** Section 6 checks and Section 7 routes. *Done when:* unit tests cover
   every rule in Section 6 (including the omen side rule and the Breach-blocks-essence case),
   and a hand-made example ("amulet with one open suffix, want +3 Melee") produces a sensible
   ranked route list.
4. **Packaging:** PyInstaller one-file exe with bundled data; settings and cache in
   `%APPDATA%`. *Done when:* the exe runs on a clean Windows machine with no Python installed.
5. **Screenshot OCR** (Section 3) and **data refresh tool** (Section 4).

After each phase, write a short note in `CLAUDE.md`: what was built, what was tested, and
anything left uncertain.

---

## 11. Things to ask Nick rather than assume

- Real item copies for fixtures (both formats), and whether his game client is in English.
- Which item classes beyond the 22 he wants added first.
- Thin-market threshold and whether to show Divine or Exalted first.
- Whether he wants the window always on top by default.
