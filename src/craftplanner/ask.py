"""Answers crafting questions from the bundled data. No internet, no AI.

It recognises the names in a question, then applies the game's own item text, the mod tables and
crafting-rules.md. A yes or no is only given when one of those settles it. Otherwise it shows the
closest notes, or says it doesn't know.
"""

import re
from collections import Counter
from dataclasses import dataclass, field
from difflib import get_close_matches
from functools import cached_property

from . import rules
from .models import Item, Rarity, Side
from .moddb import CRAFTED_SECTIONS, ModDb

YES, NO, UNSURE = "Yes", "No", "Not certain"

OMEN, ESSENCE, PERFECT, CORRUPTED, LEAGUE = (
    "omen", "regular essence", "Perfect Essence", "Corrupted Essence", "league essence",
)  # fmt: skip
ALLOY, LIQUID, AUGMENT, BONE, FLUX, FORGEMARK = "Alloy", "Liquid Emotion", "augment", "bone", "flux", "Forgemark"
_REMOVES_THEN_ADDS = {PERFECT, CORRUPTED, LEAGUE, ALLOY, LIQUID}
_CRAFTED = _REMOVES_THEN_ADDS | {ESSENCE}
_ORBS = {
    "Orb of Transmutation": "Turns a normal item magic and adds one random mod.",
    "Orb of Augmentation": "Adds a random mod to a magic item with an open slot.",
    "Orb of Alchemy": "Turns a normal item rare.",
    "Regal Orb": "Turns a magic item rare and adds one random mod.",
    "Exalted Orb": "Adds one random mod to a rare item with an open slot.",
    "Chaos Orb": "Removes one random mod from a rare item, then adds one random mod.",
    "Orb of Annulment": "Removes one random mod.",
    "Divine Orb": "Rerolls the numbers of an item's mods within their tiers.",
    "Orb of Chance": "Has a chance to turn a normal item unique.",
    "Vaal Orb": "Corrupts an item. Its mods can't be changed afterwards.",
    "Fracturing Orb": "Fractures a random mod on a rare item, locking it.",
}
_GRADED = ("Regal Orb", "Exalted Orb", "Chaos Orb")
_BONES = {"Jawbone": "weapons and quivers", "Rib": "armour", "Collarbone": "amulets, rings and belts"}

GAME_TEXT = "the game's item text (poe2db)"
MOD_TABLES = "the mod tables (poe2db)"
NOTES = "your crafting rules"


@dataclass(frozen=True)
class Thing:
    name: str
    kind: str  # one of the kinds above, or the plain orb name
    text: str = ""


@dataclass
class Answer:
    headline: str
    verdict: str | None = None
    points: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


# --- Words ----------------------------------------------------------------------------------

# Omens people name by one word. The rest ("light", "chance", ...) are ordinary words.
_ONE_WORD_OMENS = {"whittling", "putrefaction", "sovereign", "liege", "blackblooded"}
_MOD_SLANG = {
    "crit": "critical", "ms": "movement speed", "res": "resistance", "dmg": "damage", "str": "strength",
    "dex": "dexterity", "int": "intelligence", "phys": "physical", "ele": "elemental", "regen": "regeneration",
    "es": "energy shield",
}  # fmt: skip
_FILLER = {"of", "the", "a", "an"}
_SLANG = {
    "exalt": "exalted orb", "exalts": "exalted orb", "exalteds": "exalted orb", "annul": "orb annulment",
    "annuls": "orb annulment", "regal": "regal orb", "vaal": "vaal orb", "divine": "divine orb",
    "divines": "divine orb", "alch": "orb alchemy", "ess": "essence", "sin": "sinistral", "dex": "dextral",
}  # fmt: skip


def _words(text: str) -> list[str]:
    text = text.lower().replace("’", "'").replace("'", "")
    return re.findall(r"[a-z0-9]+", re.sub(r"crystalliz", "crystallis", text))


def _root(word: str) -> str:
    """ "fracture", "fractured" and "fracturing" are the same word when searching notes."""
    return re.sub(r"(ing|ed|es|e|s)$", "", word) if len(word) > 4 else word


def _key(name: str) -> frozenset[str]:
    return frozenset(w for w in _words(name) if w not in _FILLER)


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


# --- What the app knows about ---------------------------------------------------------------


def _essence_kind(name: str) -> str:
    if name.endswith("Alloy"):
        return ALLOY
    if name.startswith("Perfect "):
        return PERFECT
    # From the game's internal ids (CurrencyCorruptedEssence...). The two league essences aren't among them.
    if name in ("Bloodbound Essence", "Essence of the Sanguar"):
        return LEAGUE
    special = ("Hysteria", "Delirium", "Horror", "Insanity", "the Abyss", "the Breach")
    return CORRUPTED if name.endswith(special) else ESSENCE


def omen_triggers(text: str) -> frozenset[str]:
    """The kinds of thing an omen's own text says it acts on."""
    if "reveal Desecrated" in text or "Desecration attempt" in text:
        return frozenset({BONE})
    if "Alloy, Perfect or Corrupted Essence" in text:
        return frozenset({ALLOY, PERFECT, CORRUPTED})
    return frozenset(orb for orb in _ORBS if f"your next {orb} " in text)


class Asker:
    def __init__(self, db: ModDb):
        self.db = db

    def _raw(self, name: str) -> list[str]:
        return (self.db.root / name).read_text(encoding="utf-8").splitlines()

    @cached_property
    def things(self) -> list[Thing]:
        out = []
        lines = self._raw("omens-raw.txt")
        starts = [i - 1 for i, line in enumerate(lines) if line.startswith("While this item is active")]
        for start, end in zip(starts, [*starts[1:], len(lines)]):
            out.append(Thing(lines[start], OMEN, " ".join(lines[start + 1 : end])))
        lines = self._raw("essences-raw.txt")
        starts = [i - 1 for i, line in enumerate(lines) if re.match(r"(Upgrades a Magic|Removes a random)", line)]
        for start, end in zip(starts, [*starts[1:], len(lines)]):
            out.append(Thing(lines[start], _essence_kind(lines[start]), "\n".join(lines[start + 1 : end])))
        lines = self._raw("augments-raw.txt")
        details = ("Requires:", "Limited to", "Socket-bound")  # an augment's first lines, some of them missing
        starts = [
            i - 1
            for i, line in enumerate(lines)
            if line.startswith(details) and not lines[i - 1].startswith(details)
        ]
        for start, end in zip(starts, [*starts[1:], len(lines)]):
            out.append(Thing(lines[start], AUGMENT, "\n".join(lines[start + 1 : end])))
        liquids = {
            tier.name: None
            for name in self.db.classes
            for ladder in self.db.get(name).ladders
            if ladder.section == "Liquid Emotions"
            for tier in ladder.tiers
        }
        out += [Thing(n, LIQUID, "Removes a random mod from a rare jewel, then adds a crafted one.") for n in liquids]
        for name, text in _ORBS.items():
            out.append(Thing(name, name, text))
            if name in _GRADED:
                for grade, floor in (("Greater", rules.GREATER_FLOOR), ("Perfect", rules.PERFECT_FLOOR)):
                    out.append(Thing(f"{grade} {name}", name, f"{text} The new mod is level {floor} or higher."))
        for part, use in _BONES.items():
            for grade, limit in (
                ("Gnawed", "Item level 64 or lower."),
                ("Preserved", "Any item level."),
                ("Ancient", f"The new mod is level {rules.ANCIENT_BONE_FLOOR} or higher."),
            ):
                out.append(Thing(f"{grade} {part}", BONE, f"Desecrates {use}. {limit}"))
        out.append(Thing("Preserved Cranium", BONE, "Desecrates jewels."))
        for element, name in rules.ELEMENT_FLUXES.items():
            text = f"Converts all fire, cold and lightning resistance mods on the item to {element}."
            out.append(Thing(name, FLUX, text))
        out.append(Thing("Void Flux", FLUX, "Converts one random fire, cold or lightning resistance mod to chaos."))
        for data_class in ("One_Hand_Swords", "Rings", "Boots_str", "Ruby"):
            for name, floor in rules.forgemarks(data_class, 1):
                extra = f" The new mod is level {floor} or higher." if floor else ""
                out.append(Thing(name, FORGEMARK, f"Turns a marked mod into a random fractured one.{extra}"))
        return out

    @cached_property
    def _index(self) -> dict[frozenset[str], list[Thing]]:
        index: dict[frozenset[str], list[Thing]] = {}
        for thing in self.things:
            key = _key(thing.name)
            index.setdefault(key, []).append(thing)
            if thing.kind is OMEN and key - {"omen"} <= _ONE_WORD_OMENS:
                index.setdefault(key - {"omen"}, []).append(thing)
            if thing.kind is OMEN and len(key) > 2:
                index.setdefault(key - {"omen"}, []).append(thing)
                if key & {"sinistral", "dextral"}:
                    index.setdefault(key - {"sinistral", "dextral"}, []).append(thing)
        for name, kind in (
            ("Perfect Essence", PERFECT), ("Corrupted Essence", CORRUPTED), ("Alloy", ALLOY), ("Bone", BONE),
            ("Jawbone", BONE), ("Rib", BONE), ("Collarbone", BONE), ("Cranium", BONE),
        ):  # fmt: skip
            index.setdefault(_key(name), []).append(Thing(name, kind))
        return index

    @cached_property
    def _vocabulary(self) -> list[str]:
        return sorted({word for key in self._index for word in key})

    def _question_words(self, question: str) -> list[str]:
        """Words with slang expanded and typos in item names repaired."""
        known, out = set(self._vocabulary), []
        words = [w for w in _words(question) if w not in _FILLER]
        # "sinistral or dextral necromancy" means both
        for i in range(len(words) - 3):
            if {words[i], words[i + 2]} == {"sinistral", "dextral"} and words[i + 1] in ("or", "and"):
                words = [*words[: i + 1], words[i + 3], *words[i + 1 :]]
                break
        for i, word in enumerate(words):
            follows = words[i + 1] if i + 1 < len(words) else ""
            if word in _SLANG and follows not in ("orb", "orbs"):
                out += _SLANG[word].split()
            elif word in _SLANG:
                out += [w for w in _SLANG[word].split() if w != "orb"]
            elif word in known:
                out.append(word)
            elif _stem(word) in known:
                out.append(_stem(word))
            else:
                close = get_close_matches(word, self._vocabulary, 1, 0.84) if len(word) > 4 else []
                out.append(close[0] if close else word)
        return out

    def find(self, question: str) -> list[Thing]:
        """Items named in the question, in order. Word order inside a name doesn't matter."""
        words = self._question_words(question)
        longest = max(map(len, self._index))
        found: dict[int, list[Thing]] = {}
        used: set[int] = set()
        for size in range(min(longest, len(words)), 0, -1):
            for start in range(len(words) - size + 1):
                span = range(start, start + size)
                if used.isdisjoint(span) and (things := self._index.get(frozenset(words[i] for i in span))):
                    found[start] = things
                    used.update(span)
        return list(dict.fromkeys(thing for start in sorted(found) for thing in found[start]))

    # --- answering ---

    def ask(self, question: str, item: Item | None = None) -> Answer:
        if not _words(question):
            return Answer("Type a question first.")
        things = self.find(question)
        omens = [t for t in things if t.kind is OMEN]
        others = [t for t in things if t.kind is not OMEN]
        about_item = bool(re.search(r"\b(my|this|loaded|current)\b", question.lower()))
        if omens and others:
            answers = [self._omen_with(omen, other, item) for omen in omens for other in others]
            return _merge(answers)
        if len(omens) > 1:
            return self._two_omens(omens)
        crafted = [t for t in others if t.kind in _CRAFTED]
        if len(crafted) > 1:
            return self._two_crafted(crafted)
        if others and (counted := self._with_counts(others[0], question)):
            return counted
        if others and about_item:
            return self._on_item(others[0], item)
        if things:
            return self._describe(things, item)
        return self._mods(question, item) or self._notes(question)

    def _sides(self, thing: Thing, data_class: str | None) -> dict[Side, list[str]]:
        """Which side the thing's mod goes on, with the item types that applies to."""
        out: dict[Side, list[str]] = {}
        for name in [data_class] if data_class else self.db.classes:
            for ladder in self.db.get(name).ladders:
                if ladder.side and any(t.name == thing.name for t in ladder.tiers):
                    if name not in out.setdefault(ladder.side, []):
                        out[ladder.side].append(name)
        return out

    def _omen_with(self, omen: Thing, other: Thing, item: Item | None) -> Answer:
        triggers = omen_triggers(omen.text)
        quote = f"{omen.name}: “{omen.text}”"
        if not triggers:
            answer = Answer(f"{omen.name} has nothing to do with {other.name}.", NO, [quote], [GAME_TEXT])
            return answer
        wanted = " or ".join(_plural(kind) for kind in sorted(triggers))
        if other.kind not in triggers:
            answer = Answer(f"{omen.name} doesn't affect {other.name}.", NO, [quote], [GAME_TEXT])
            if other.kind is LEAGUE:
                answer.verdict = UNSURE
                answer.headline = f"It isn't clear that {omen.name} affects {other.name}."
                answer.points.append(
                    f"The omen names Alloys, Perfect and Corrupted Essences. {other.name} removes a mod the same way, "
                    "but the game's files don't class it as a Corrupted Essence. Test it on something cheap."
                )
            elif other.kind is LIQUID:
                answer.points.append("The omen's text doesn't mention Liquid Emotions.")
            else:
                answer.points.append(f"It only works with {wanted}, so it would stay active until you use one.")
            return answer
        if "Waystone" in omen.text:
            return Answer(f"Only when you use the {other.kind} on a Waystone.", NO, [quote], [GAME_TEXT])
        if "Weapon or Jewellery" in omen.text and other.name.endswith(("Rib", "Cranium")):
            return Answer(f"{omen.name} doesn't affect {other.name}.", NO, [quote], [GAME_TEXT])

        answer = Answer(f"{omen.name} works with {other.name}.", YES, [quote], [GAME_TEXT])
        if other.kind in _GRADED and other.name != other.kind:
            if other.kind == "Exalted Orb":
                answer.points.append("Guides confirm Exalted Orb omens also work on Greater and Perfect Exalted Orbs.")
            else:
                answer.verdict = UNSURE
                answer.headline = f"{omen.name} probably works with {other.name}, but that isn't confirmed."
                answer.points.append(f"Its text only names the plain {other.kind}.")
        side = _omen_side(omen)
        if "Crystallisation" in omen.name:
            answer.points.insert(0, f"{other.name} counts as {_an(other.kind)}, which the omen names.")
            answer.points += self._crystallisation(side, other, item)
            answer.sources.append(MOD_TABLES)
        elif side:
            verb = "removable mods" if "remove" in omen.text else "open slots"
            answer.points.append(
                f"It's only worth using when both prefixes and suffixes have {verb}. "
                f"With one side available, {_plain_action(other)} can only go there anyway."
            )
            answer.sources.append(NOTES)
        if item and item.data_class and (problem := self._problem(other, item)):
            answer.points.append(f"Your loaded item ({item.name or item.base}): {problem}")
        else:
            answer.points += _item_and_omen(item, omen, side)
        return answer

    def _crystallisation(self, side: Side, other: Thing, item: Item | None) -> list[str]:
        opposite = _other(side)
        points = [f"The omen only decides what gets removed (a random {side.value}), not where the new mod goes."]
        if other.name == "Essence of the Abyss":
            return points + [
                "The Mark of the Abyssal Lord can land as a prefix or a suffix, and the essence picks when you use it.",
                f"Prefixes and suffixes both full: if it picks {opposite.value}, there's no room and you get “Failed to "
                "apply item”. The essence isn't used up, so try again. When it works, the Mark replaces a "
                f"{side.value}. (poe2wiki, about 6 months old, not tested by you)",
                f"{opposite.value.title()} slot open: the Mark can still land as a {opposite.value}, even though a "
                f"{side.value} was removed.",
                "One guide says the Mark can't be added to an item that already has a desecrated mod.",
            ]
        data_class = item.data_class if item else None
        sides = self._sides(other, data_class) or self._sides(other, None)
        if set(sides) == {side}:
            points.append(
                f"{other.name} adds a {side.value}. If the item's {_many(side)} are full, one of them gets removed "
                "even without the omen, so save it for when that side has an open slot."
            )
        elif set(sides) == {opposite}:
            points.append(
                f"{other.name} adds a {opposite.value}, so you need an open {opposite.value} slot. "
                f"With full {_many(opposite)} there's no room for it."
            )
        elif sides:
            parts = [f"{s.value} on {_class_list(names)}" for s, names in sides.items()]
            points.append(f"Its mod's side depends on the item: {'; '.join(parts)}. That side needs room for it.")
        return points

    def _with_counts(self, thing: Thing, question: str) -> Answer | None:
        """ "Essence of the Breach with 3 suffixes and 1 prefix": which mod can go?"""
        counts = {}
        for side in Side:
            if found := re.search(rf"\b(\d|no|one|two|three)\s+(?:open\s+)?{side.value}", question.lower()):
                counts[side] = _NUMBERS[found[1]]
        sides = self._sides(thing, None)
        if len(counts) < 2 or re.search(r"\bopen\b", question.lower()) or len(sides) != 1:
            return None
        if thing.kind not in _REMOVES_THEN_ADDS:
            return None
        new = next(iter(sides))
        cap = 2 if thing.kind is LIQUID else 3
        have = {side for side, count in counts.items() if count}
        if not have:
            return Answer("There's no mod to remove.", NO, [], [NOTES])
        is_open = counts[new] < cap
        gone = rules.replaced_sides(new, is_open, have)
        room = "still has room" if is_open else "is full"
        points = [f"{thing.name} adds a {new.value}, and with {counts[new]} of {cap} that side {room}."]
        if len(gone) == 1:
            only = next(iter(gone))
            headline = f"Only a {only.value} should be removed."
        else:
            headline = "It could remove either a prefix or a suffix."
            points.append(f"The game only has to remove a {new.value} when all {cap} are taken.")
            if thing.kind in (PERFECT, CORRUPTED, ALLOY):
                points.append(
                    "Omen of Sinistral Crystallisation limits it to prefixes, Omen of Dextral Crystallisation to suffixes."
                )
        points.append("Fractured mods can't be removed. This comes from guides, not from a test in game.")
        return Answer(headline, None, points, [MOD_TABLES, NOTES])

    def _two_omens(self, omens: list[Thing]) -> Answer:
        texts = [f"{o.name}: “{o.text}”" for o in omens]
        shared = frozenset.intersection(*(omen_triggers(o.text) for o in omens))
        names = " and ".join(o.name for o in omens)
        if not shared:
            return Answer(f"{names} act on different things, so they don't combine.", None, texts, [GAME_TEXT])
        sides = {_omen_side(o) for o in omens} - {None}
        if len(sides) > 1:
            return Answer(f"{names} ask for opposite sides, so use one or the other.", NO, texts, [GAME_TEXT])
        return Answer(
            f"{names} can probably be used together.",
            UNSURE,
            [*texts, "Guides say two omens for the same orb both apply if they change different things. "
             "Older pages say only one can be active, so check that both stay lit."],
            [GAME_TEXT, "web guides"],
        )  # fmt: skip

    def _two_crafted(self, things: list[Thing]) -> Answer:
        names = " and ".join(t.name for t in things)
        proven = all(t.kind not in (ESSENCE, LIQUID, LEAGUE) for t in things)
        points = [
            "An item can only have one crafted mod, and these all add one. You couldn't use a Perfect Essence on an "
            "amulet that had the Essence of the Breach mod.",
            "Astrid's Creativity in a socket allows one more.",
        ]
        if not proven:
            points.append("For regular essences, league essences and Liquid Emotions that's expected, not tested.")
        return Answer(f"You can't have {names} on one item at the same time.", NO if proven else UNSURE, points, [NOTES])

    def _on_item(self, thing: Thing, item: Item | None) -> Answer:
        if item is None:
            answer = self._describe([thing], None)
            answer.points.insert(0, "Copy an item in game first and I can check it against that item.")
            return answer
        name = item.name or item.base
        problem = self._problem(thing, item)
        answer = self._describe([thing], item)
        if problem:
            answer.verdict, answer.headline = NO, f"{thing.name} can't be used on {name}."
            answer.points.insert(0, problem)
        elif thing.kind in _CRAFTED or thing.kind in _ORBS or thing.kind is BONE:
            answer.verdict, answer.headline = YES, f"{thing.name} can be used on {name}."
        return answer

    def _problem(self, thing: Thing, item: Item) -> str | None:
        """Why a thing can't be used on an item, if something known rules it out."""
        if reason := rules.blocked_reason(item):
            return reason
        kind = thing.kind
        needs = {
            ESSENCE: Rarity.MAGIC, "Orb of Augmentation": Rarity.MAGIC, "Regal Orb": Rarity.MAGIC,
            "Orb of Transmutation": Rarity.NORMAL, "Orb of Alchemy": Rarity.NORMAL, "Orb of Chance": Rarity.NORMAL,
            "Exalted Orb": Rarity.RARE, "Chaos Orb": Rarity.RARE, "Fracturing Orb": Rarity.RARE,
            BONE: Rarity.RARE, FORGEMARK: Rarity.RARE, **dict.fromkeys(_REMOVES_THEN_ADDS, Rarity.RARE),
        }.get(kind)  # fmt: skip
        if needs and item.rarity is not needs:
            return f"It needs a {needs.value.lower()} item, and this one is {item.rarity.value.lower()}."
        named = any(thing.name == t.name for t in self.things)
        if kind in _CRAFTED and named and not self._sides(thing, item.data_class):
            return f"It has no mod for {_class_list([item.data_class])}."
        crafted = [m for m in item.mods if m.crafted]
        if kind in _CRAFTED and not rules.can_add_crafted(len(crafted), rules.crafted_cap(item)):
            return f"The item already has a crafted mod: {crafted[0].text}."
        if kind in _REMOVES_THEN_ADDS | {"Chaos Orb", "Orb of Annulment"} and not _removable(item):
            return "It has to remove a mod, and there's none it can remove."
        if kind in ("Exalted Orb", "Orb of Augmentation") and not any(rules.open_slots(item, s) for s in Side):
            return "The item has no open slot."
        fractured = any(m.fractured for m in item.mods)
        desecrated = any(m.desecrated for m in item.mods)
        if kind is BONE and not rules.can_desecrate(item.rarity, desecrated):
            return "The item already has a desecrated mod."
        if kind is BONE and named:
            usable = [name for name, _ in rules.bones(item.data_class, item.item_level)]
            if thing.name not in usable:
                return f"This item takes: {', '.join(usable)}."
        if kind is FORGEMARK and fractured:
            return "A fractured mod blocks reforging."
        if kind is FORGEMARK and thing.name not in [n for n, _ in rules.forgemarks(item.data_class, item.item_level)]:
            return "That material is for another item type or item level."
        if kind == "Fracturing Orb" and not rules.can_fracture(desecrated, fractured):
            return "An item with a fractured or desecrated mod can't be fractured."
        return None

    def _describe(self, things: list[Thing], item: Item | None) -> Answer:
        thing = things[0]
        points = []
        for each in things[:4]:
            text = each.text
            if item and item.data_class and each.kind in _CRAFTED:
                mods = [
                    f"{ladder.side.value}, {tier.text}"
                    for ladder in self.db.get(item.data_class).ladders
                    if ladder.side
                    for tier in ladder.tiers
                    if tier.name == each.name
                ]
                if mods:
                    text += f"\nOn your loaded item: {'; '.join(dict.fromkeys(mods))}"
            if text:
                points.append(f"{each.name}: {text}" if len(things) > 1 else text)
        sources = [GAME_TEXT if thing.kind in _CRAFTED | {OMEN, AUGMENT} else NOTES]
        special = _key(thing.name) - {"omen", "essence", "orb", "perfect", "greater", "lesser"}
        if thing.kind in _ORBS:
            notes = [note for note in self.notes if thing.kind in note]
        else:
            notes = [note for note in self.notes if special and special <= set(_words(note))]
        if notes:
            points += [f"From your rules: {note}" for note in notes[:3]]
            sources.append(NOTES)
        headline = thing.name if len(things) == 1 else " / ".join(t.name for t in things[:4])
        return Answer(headline, None, points or ["Nothing more is known about it."], list(dict.fromkeys(sources)))

    # --- mods ---

    def _classes(self, words: list[str]) -> list[str]:
        found = []
        for name in self.db.classes:
            plain = _plain_class(name)
            parts = [_stem(w) for w in plain.lower().split()]
            if all(p in words for p in parts) or (plain == "Body Armours" and "chest" in words):
                found.append(name)
        return found

    def _mods(self, question: str, item: Item | None) -> Answer | None:
        """Which tiers exist: "best life on rings", "can movement speed roll on boots"."""
        words = [_stem(w) for word in _words(question) for w in _MOD_SLANG.get(word, word).split()]
        classes = self._classes(words)
        if classes:
            used = {_stem(w) for name in classes for w in _plain_class(name).lower().split()} | {"chest"}
        elif item and item.data_class:
            classes, used = [item.data_class], set()
        else:
            return None
        known = {_stem(w) for name in classes for ladder in self.db.get(name).ladders for w in _words(ladder.tiers[0].text)}
        wanted = {w for w in words if w in known and w not in used and w not in _COMMON}
        if not wanted:
            return None
        found: dict[tuple, list[str]] = {}
        for name in classes:
            for ladder in self.db.get(name).ladders:
                text = {_stem(w) for w in _words(ladder.tiers[0].text)}
                if ladder.side and ladder.section in CRAFTED_SECTIONS | {"Base", "Desecrated Modifiers"} and wanted <= text:
                    best = max(ladder.tiers, key=lambda t: t.item_level)
                    usable = [t for t in ladder.tiers if item and item.item_level and t.item_level <= item.item_level]
                    here = max(usable, key=lambda t: t.item_level) if usable and name == item.data_class else None
                    size = len(text)
                    found.setdefault((ladder.section != "Base", size, ladder.section, ladder.side, best.item_level,
                                      best.text, best.name, len(ladder.tiers), here.text if here else ""), []).append(name)  # fmt: skip
        if not found:
            return Answer(
                f"I can't find a mod with “{' '.join(sorted(wanted))}” on {_class_list(classes)}.",
                None, ["Try the wording the game uses, such as “fire resistance” or “maximum life”."], [MOD_TABLES],
            )  # fmt: skip
        points = []
        for (_, _, section, side, level, text, name, count, here), names in sorted(found.items())[:8]:
            where = f" ({_class_list(names)})" if len(classes) > 1 else ""
            if section == "Base":
                line = f"{side.value.title()}{where}: best is {text}, from item level {level}. {count} tiers."
                if here and here != text:
                    line += f" Best on your loaded item: {here}."
            else:
                origin = "Desecration" if section == "Desecrated Modifiers" else name
                line = f"{side.value.title()}{where} from {origin}: {text}."
            points.append(line)
        if ignored := [w for w in dict.fromkeys(words) if w not in known | used | _COMMON]:
            points.append(f"Words I didn't recognise and ignored: {', '.join(ignored)}.")
        if len(found) > 8:
            points.append(f"{len(found) - 8} more. Add another word to narrow it down.")
        return Answer(f"Mods on {_class_list(classes)} matching your question", None, points, [MOD_TABLES])

    # --- notes ---

    @cached_property
    def notes(self) -> list[str]:
        """The bullets of crafting-rules.md."""
        out: list[str] = []
        for line in self._raw("crafting-rules.md"):
            if line.startswith("- "):
                out.append(line[2:])
            elif line.startswith("  ") and out:
                out[-1] += " " + line.strip()
        return [note.replace("**", "").replace("*", "") for note in out]

    def _notes(self, question: str) -> Answer:
        sets = [{_root(w) for w in _words(note)} for note in self.notes]
        common = Counter(w for words in sets for w in words)
        asked = {w for w in [*_words(question), *self._question_words(question)] if _stem(w) not in _COMMON}
        wanted = {_root(w) for w in asked}
        wanted = {w for w in wanted if w in common and common[w] <= len(sets) / 3}
        scored = [(sum(1 / common[w] for w in wanted & words), len(wanted & words), i) for i, words in enumerate(sets)]
        enough = min(2, len(wanted))
        best = [i for score, hits, i in sorted(scored, key=lambda s: (-s[0], s[2])) if hits and hits >= enough][:3]
        if not best:
            return Answer(
                "I don't know that one.", None,
                ["I only know what's in the bundled poe2db data and your crafting rules. Try naming the exact omen, "
                 "essence, orb or mod."],
            )  # fmt: skip
        return Answer("No direct answer, but these notes are the closest", None, [self.notes[i] for i in best], [NOTES])


# --- helpers --------------------------------------------------------------------------------

_NUMBERS = {"no": 0, "one": 1, "two": 2, "three": 3, **{str(n): n for n in range(10)}}
_COMMON = {
    "can", "use", "with", "what", "which", "how", "do", "doe", "is", "are", "on", "in", "to", "for", "and", "or", "it",
    "my", "i", "you", "if", "get", "have", "ha", "be", "best", "highest", "max", "level", "item", "need", "roll",
    "tier", "mod", "when", "will", "at", "from", "one", "same", "this", "that", "work", "not", "there", "should",
    "modifier", "add", "per", "your", "all", "of", "the", "a", "an", "by", "any", "about", "t1",
}  # fmt: skip


def _other(side: Side) -> Side:
    return Side.SUFFIX if side is Side.PREFIX else Side.PREFIX


def _many(side: Side) -> str:
    return "prefixes" if side is Side.PREFIX else "suffixes"


def _omen_side(omen: Thing) -> Side | None:
    if "Sinistral" in omen.name:
        return Side.PREFIX
    return Side.SUFFIX if "Dextral" in omen.name else None


def _an(kind: str) -> str:
    return f"{'an' if kind[0] in 'AEIOU' else 'a'} {kind}"


def _plural(kind: str) -> str:
    if kind.startswith("Orb of"):
        return kind.replace("Orb", "Orbs", 1)
    return {"bone": "desecration"}.get(kind, f"{kind}s")


def _plain_action(thing: Thing) -> str:
    return "the desecration" if thing.kind is BONE else f"the {thing.name}"


def _plain_class(name: str) -> str:
    return re.sub(r"(_(str|dex|int))+$", "", name).replace("_", " ")


def _class_list(names: list[str]) -> str:
    return ", ".join(dict.fromkeys(_plain_class(n) for n in names))


def _removable(item: Item, side: Side | None = None) -> list[str]:
    return [m.text for m in item.mods if m.side and rules.can_remove(m.fractured) and side in (None, m.side)]


def _item_and_omen(item: Item | None, omen: Thing, side: Side | None) -> list[str]:
    if item is None or side is None or item.data_class is None:
        return []
    start = f"Your loaded item ({item.name or item.base}): "
    if reason := rules.blocked_reason(item):
        return [start + reason]
    if "remove" in omen.text:
        pool = _removable(item, side)
        if not pool:
            return [f"{start}it has no {side.value} that can be removed, so this won't work on it."]
        return [f"{start}it would remove {'one of: ' if len(pool) > 1 else ''}{'; '.join(pool)}."]
    count = rules.open_slots(item, side)
    return [f"{start}{count or 'no'} open {side.value} slot{'' if count == 1 else 's'}."]


def _merge(answers: list[Answer]) -> Answer:
    if len(answers) == 1:
        return answers[0]
    verdicts = {a.verdict for a in answers}
    points = [p for a in answers for p in (f"{a.verdict}: {a.headline}", *a.points)]
    sources = [s for a in answers for s in a.sources]
    headline = "The same goes for each" if len(verdicts) == 1 else "It depends which one"
    verdict = verdicts.pop() if len(verdicts) == 1 else None
    return Answer(headline, verdict, list(dict.fromkeys(points)), list(dict.fromkeys(sources)))
