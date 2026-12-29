# PoE2 crafting rules and tested results (1.0 / 1.0.1)

Compiled 2026-12-28 from Nick's Book of Truth (`18_gaming_poe2.md`), his Chat crafting
sessions (2026-12-17 to 12-28) and the live poe2db read. Tags say who stands behind each
line. The mod tables in `mods/` are the source for tiers; this file is for mechanics.

## Rarity and slots

- Magic: up to 1 prefix + 1 suffix. Rare: up to 3 prefixes + 3 suffixes. "+1 Suffix
  Modifier allowed" (e.g. Serle's Triumph) raises the suffix cap by one. WEB-RESEARCHED
  (secondary) (allthings.how 1.0 guide; augments-raw.txt, 2026-12-28).
- Affix-count bases: Gloam −1 prefix / +1 suffix; Tenebrous −2 / +2; Dusk +1 / −1.
  WEB-RESEARCHED (secondary) (2026-12-21).
- **Rare jewels: up to 2 prefixes + 2 suffixes**, not 3 + 3. WEB-RESEARCHED (secondary)
  (poe2wiki, ConquestCapped, 2026-12-28); fits the Vivid Desire fixture.
- **Potent Liquid Contempt** (Rare basic jewels) and **Ancient Potent Liquid Contempt** (Rare
  Time-Lost jewels): remove a random modifier, then add a guaranteed CRAFTED FRACTURED one,
  either "+1 Suffix Modifier allowed" or "+1 Prefix Modifier allowed". NICK-VALIDATED (in-game
  tooltips, 2026-12-28). The jewel files list "+1 Suffix" as a PREFIX and "+1 Prefix" as a
  SUFFIX, so the mod fills a slot itself: 2+3 or 3+2 in total, of which 1+3 or 3+1 are other
  mods. INFERENCE from the jewel files. How the game picks between the two is UNVERIFIED.
- Magic → rare: an Essence, or a Regal / Greater Regal / Perfect Regal Orb. WEB-RESEARCHED
  (secondary).

## Essences and Alloys (exact values: essences-raw.txt)

- Lesser / normal / Greater essences: magic → rare with one guaranteed mod.
- Perfect essences, special essences (Hysteria, Delirium, Horror, Insanity, Abyss, Breach,
  Sanguar, Bloodbound) and all 13 Alloys: work on a RARE, remove a random mod, add a
  guaranteed one. Crystallisation omens choose the side removed (Sinistral = prefix,
  Dextral = suffix) for Alloys, Perfect and Corrupted Essences. WEB-RESEARCHED (secondary)
  (poe2db live, 2026-12-28).
- Perfect Essence of Battle: +2 (1H melee/bow) or +3 (2H melee/trap/crossbow) to Level of
  all Attack Skills. Greater Essence of Battle also covers Gloves and Quivers (accuracy).
  WEB-RESEARCHED (secondary) (poe2db, 2026-12-28).
- **One crafted mod per item:** a Perfect Essence couldn't be used on an amulet that already
  had the Essence of the Breach mod. NICK-VALIDATED (2026-12-22). Do essence crafts before
  Breach. Astrid's Creativity allows one more crafted mod (augments-raw.txt).
- **Essence of the Breach:** jewellery only; "+20% to Maximum Quality" as a FRACTURED
  crafted mod. NICK-STATED (on his amulet, 2026-12-22); WEB-RESEARCHED (secondary) (poe2db).
  Quality cap is 50%.
- **Regular essences also add a crafted mod, and ignore item level.** Nick used a Greater
  Essence of Grounding on item level 28 boots (Grim Tread fixture): the item copy labels the
  mod "Crafted Suffix Modifier", T3 +35% Lightning Resistance, a tier that needs item level
  60 to roll normally. NICK-VALIDATED (item copy + Nick's confirmation, 2026-12-28).
  That it therefore uses the one crafted slot and blocks a later Perfect Essence, Alloy or
  Breach is INFERENCE, not tested.
- Required level from mods: 80% of the highest mod level, rounded down. Fits five item
  copies in tests/fixtures/items/ (mod level -> required level): 60 -> 48 (Grim Tread),
  71 -> 56 (Brood Finger, Agony Leash), 75 -> 60 (Rift Pendant), 81 -> 64 (Phoenix Stinger).
  A higher base requirement wins. INFERENCE from item copies (2026-12-28).

## Omens (exact text: omens-raw.txt)

- **Side rule (Nick's correction):** Sinistral/Dextral Exaltation, Coronation, Necromancy,
  Annulment and Erasure only help when BOTH sides have open slots or removable mods. With
  one side available, the plain orb can only land there. NICK-STATED.
- Desecration omens: Sinistral / Dextral **Necromancy** (desecration adds only prefixes /
  suffixes); Abyssal Echoes (reroll the 3 reveal options once); Sovereign / Liege /
  Blackblooded (weapon or jewellery desecration guarantees an Ulaman / Amanamu / Kurgal mod);
  Light (Annulment removes only desecrated mods); Putrefaction (replaces all mods with up to
  6 unrevealed and corrupts). WEB-RESEARCHED (secondary) (poe2db, 2026-12-28).
- Omen of Whittling: next Chaos Orb removes the LOWEST-level mod. Homogenising Exaltation /
  Coronation: adds a mod of the same type as an existing one. Catalysing Exaltation: uses
  all catalyst quality to favour that mod type. WEB-RESEARCHED (secondary) (poe2db).
- Omen of Greater Annulment: poe2db lists it; poe2wiki and Mobalytics say removed in 0.3 /
  unobtainable. Plan two separate Annulments instead. UNVERIFIED either way.

## Desecration and bones

- Bones: Jawbone = weapon/quiver; Rib = armour; Collarbone = jewellery. Gnawed = item level
  64 or lower; Preserved = any level (no better rolls); Ancient = min mod level 40.
  Abyssal-Lord mods need ilvl 65. Desecration fills one open slot; on a full item it
  deletes a random mod. Reveal at the Well of Souls, pick 1 of 3. WEB-RESEARCHED
  (secondary) (Book of Truth 18, 2026-12-17).
- Desecrated mods are listed per class under "Desecrated Modifiers" (Amanamu / Kurgal /
  Ulaman), all mod level 65. Example: amulet "+(13–17)% to Fire and Chaos Resistances"
  (Amanamu). WEB-RESEARCHED (secondary) (poe2db, 2026-12-28).
- Reroll loop without Omen of Light: with that side full and only the desecrated mod
  removable, a Perfect Essence on that side removes it; then Sinistral/Dextral Necromancy +
  bone replaces the essence mod. INFERENCE: no source confirms a Perfect Essence can remove a
  desecrated mod. Test on a cheap item.

## League crafting: Forgemarks and Bloodvials (Conquerors of Wraeclast)

- Forgemark: mark chosen mods on an UNEQUIPPED rare; at Varric's Reforging Bench (Act 1
  quest Forged in Blood) each marked mod becomes a random mod from the normal pool, FRACTURED.
  Unmarked mods untouched. Any number of marks + at most one Bloodmark; ONE reforge per item.
  Same-side replacement is implied, not confirmed. WEB-RESEARCHED (secondary) (2026-12-22).
- Tiers (basic / Greater / Perfect / Upgrading): weapon Crimson Iron / Sanguine Iron /
  Sovereign Iron / Sanguar Resin; armour + belt Scarlet Hide / Incurable Hide / Undying Hide /
  Sanguar Thread; ring + amulet Vermilion Gold / Auric Gold / Eternal Gold / Sanguar Oil;
  jewel Raw Bloodstone. Greater = min mod level 35, Perfect = 50. Upgrading = marked mod +1
  tier and fractured, item level 35 or lower. Crimson Iron max ilvl 64; Vermilion Gold limit
  (one source: 64) unconfirmed. WEB-RESEARCHED (secondary).
- Bloodvials: Bloodmark one SUFFIX → fractured Bloodforged mod (mod level 65). Pools are per
  vial and per slot; see each class file's "Bloodmarks" section (e.g. amulets: Rithva /
  Sevira). WEB-RESEARCHED (secondary) (poe2db, 2026-12-28).
- **Order:** reforge first → Breach / Fracturing Orb / desecrate → catalysts last. Essence of
  the Breach and Fracturing Orb both close an item to reforging; a reforged item can't be
  reforged again; desecrated mods can't be fractured. WEB-RESEARCHED (secondary).

## Augments (exact text: augments-raw.txt)

- Augments go in augment sockets. Once socketed they can be replaced by another augment but
  not removed. **Socket-bound** augments can't be replaced either. WEB-RESEARCHED (secondary)
  (poe2db live text, 2026-12-28).
- Runes on martial weapons (normal / Lesser / Greater / Perfect): Iron 16 / 14 / 18 / 20%
  increased Physical Damage; Desert adds 7–11 / 4–6 / 13–16 / 17–20 fire; Storm 1–20 / 1–10 /
  1–30 / 1–40 lightning. On armour: Body Rune +60 / 30 / 75 / 90 life; elemental runes +14 /
  10 / 18 / 22% res. WEB-RESEARCHED (secondary) (poe2db, 2026-12-28). *(Iron 16% matches
  Book of Truth; old guides saying 20% for the normal Iron Rune are wrong.)*
- Socket-bound crafting augments: Serle's Triumph (+1 suffix allowed), Astrid's Creativity
  (+1 crafted mod), Cadigan's Epiphany (gloves: augment sockets → one jewel socket),
  mod-pool unlockers (Thrud's Might weapon Destruction; Vorana's Carnage helmet Berserking;
  Kolr's Hunt gloves Marksman; Katla's Gloom gloves Decay; Medved's Tending body Soul;
  Uhtred's Sidereus boots Chronomancy), and weapon element converters Passion / Breath / Ire /
  Betrayal of Aldur. WEB-RESEARCHED (secondary) (poe2db, 2026-12-28).
- **Bonded** lines (second line on most runes and idols) only work with the Shaman notable
  Wisdom of the Maji, or for other idols in a body armour with a Fox Idol. WEB-RESEARCHED
  (secondary) (metabot.gg, conquestcapped, 2026-12-28; Fox Idol text in augments-raw.txt).

## Resistance fluxes

- Magic or rare only, not uniques. They move resistance between elements, never add it.
  Blazing → fire, Chilling → cold, Crackling → lightning: convert ALL other-element res mods
  on the item. WEB-RESEARCHED (secondary).
- **Void Flux** converts ONE random fire, cold or lightning res mod to an equivalent chaos res
  mod. NICK-VALIDATED (in-game tooltip, 2026-12-28). Lower values: 6–10→4–7, 11–15→8–11,
  16–20→12–15, 21–30→16–19, 31–40→20–23, 41–45→24–27. WEB-RESEARCHED (secondary).
- "+% to all Elemental Resistances" and fractured res mods are probably untouched. INFERENCE.

## Corruption

- Each class file's "Corrupted" section lists corruption outcomes, including
  "CorruptionUpgrade" lines (e.g. amulet all-res +(15–35)%). Which currency or condition
  produces the Upgrade lines isn't stated in the extract: UNVERIFIED. Omen of Corruption makes
  the next Vaal Orb always change the item. WEB-RESEARCHED (secondary) (poe2db, 2026-12-28).

## Added while building the planner (2026-12-28)

- A Perfect Essence whose mod goes on a full side has to remove a mod from that side.
  WEB-RESEARCHED (secondary) (mobalytics, pathofexile.com forum).
- An item with a desecrated mod can't be desecrated again until it's removed. WEB-RESEARCHED
  (secondary) (conquestcapped).
- Greater / Perfect Exalted Orbs: minimum mod level 35 / 50 (poe2wiki). The same for Chaos and
  Regal Orbs comes from one guide. WEB-RESEARCHED (secondary).
- Collarbones also work on belts; Preserved Cranium is the jewel bone. WEB-RESEARCHED (secondary).

## Added for the Ask tab (2026-12-29)

- Omen of Sinistral / Dextral Crystallisation works with Essence of the Abyss: the omen names
  "Alloy, Perfect or Corrupted Essence", and the game's id for the essence is
  CurrencyCorruptedEssenceAbyss. The same goes for Hysteria, Delirium, Horror, Insanity and Breach.
  WEB-RESEARCHED (secondary) (poe2db, 2026-12-29).
- Bloodbound Essence and Essence of the Sanguar have "Conquerors" ids, not Corrupted Essence ones.
  Whether Crystallisation omens affect them is UNVERIFIED.
- Essence of the Abyss adds the Mark of the Abyssal Lord as a prefix OR a suffix and picks when
  used. With both sides full and a Crystallisation omen, picking the other side gives "Failed to
  apply item" and the essence isn't used: try again. WEB-RESEARCHED (secondary) (poe2wiki, read
  through search excerpts, about six months old).
- Desecrating an item with the Mark of the Abyssal Lord replaces the Mark. The Mark can't be added to an
  item that already has a desecrated mod. WEB-RESEARCHED (secondary) (craftsimulation.com, search
  excerpt, one source).
- Exalted Orb omens also work on Greater and Perfect Exalted Orbs. Two omens for one orb both apply
  if they change different things, e.g. Greater + Sinistral Exaltation; older pages disagree.
  WEB-RESEARCHED (secondary) (conquestcapped, sportskeeda, poe2wiki).
- Essence of the Breach (a prefix) on an amulet with 3 suffixes and 1 prefix: Nick recalls that only the
  prefix goes (2026-12-29, not certain). The rule above says any removable mod can go while a prefix
  slot is open. UNVERIFIED: needs a test on a cheap amulet.
