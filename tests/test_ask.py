import pytest
from conftest import item_text

from craftplanner.ask import NO, OMEN, UNSURE, YES, Asker, omen_triggers
from craftplanner.item_parser import parse_item
from craftplanner.ui.ask_view import EXAMPLES


@pytest.fixture(scope="module")
def asker(db):
    return Asker(db)


@pytest.fixture(scope="module")
def ring(db):
    return parse_item(item_text("ring_rare_brood_finger"), db)


def text(answer):
    return "\n".join([answer.headline, *answer.points])


def test_the_question_that_started_this(asker):
    answer = asker.ask("Can I use an omen of sinistral crystallisation with an essence of the abyss")
    assert answer.verdict == YES
    assert "Corrupted Essence" in text(answer) and "Failed to apply item" in text(answer)
    assert "prefix or a suffix" in text(answer)


@pytest.mark.parametrize(
    ("question", "verdict"),
    [
        ("does dextral crystalization work with perfect essence of battle?", YES),
        ("sinistral cristallisation omen and swift alloy", YES),
        ("can i use sinistral crystallisation on a greater essence of the body", NO),
        ("omen of sinistral crystallisation with bloodbound essence", UNSURE),
        ("sinistral exaltation with perfect exalted orb", YES),
        ("whittling with greater chaos orb", UNSURE),
        ("whittling with chaos orb", YES),
        ("omen of light with annul", YES),
        ("omen of the liege with preserved rib", NO),
        ("omen of the liege with preserved jawbone", YES),
        ("sinistral or dextral necromancy with a bone", YES),
        ("omen of sanctification with a divine", YES),
        ("omen of amelioration with chaos orb", NO),
        ("omen of chaotic rarity with a chaos orb", NO),
        ("greater exaltation and sinistral exaltation together", UNSURE),
        ("sinistral exaltation and dextral exaltation", NO),
        ("essence of the breach and perfect essence of the mind on one amulet", NO),
        ("who won the world cup", None),
    ],
)
def test_verdicts(asker, question, verdict):
    answer = asker.ask(question)
    assert answer.verdict == verdict, text(answer)


def test_unknown_question_says_so(asker):
    assert "don't know" in asker.ask("who won the world cup").headline
    assert "first" in asker.ask("  ").headline


def test_which_mod_goes_by_counts(asker):
    either = asker.ask("essence of the breach with 3 suffix and 1 prefix")
    assert "either" in either.headline and "guides" in text(either)
    only = asker.ask("essence of the breach with 3 prefixes and one suffix")
    assert "Only a prefix" in only.headline


def test_loaded_item(asker, ring, db):
    assert "maximum Mana" in text(asker.ask("sinistral crystallisation with essence of the abyss", ring))
    full = asker.ask("can I use an exalted orb on my ring", ring)
    assert full.verdict == NO and "no open slot" in text(full)
    assert asker.ask("can I use a perfect essence of the mind on this item", ring).verdict == YES
    assert asker.ask("can I use a perfect essence of battle on my item", ring).verdict == NO
    assert asker.ask("can I use essence of the body on my item", ring).verdict == NO  # needs a magic item
    assert "Copy an item" in text(asker.ask("can I use an exalted orb on my item"))
    crafted = parse_item(item_text("amulet_rare_grim_rosary_breach_catalyst_fractured"), db)
    assert "already has a crafted mod" in text(asker.ask("perfect essence of the infinite on my amulet", crafted))


def test_mod_questions(asker, ring):
    assert "35% increased Movement Speed, from item level 82" in text(asker.ask("best movement speed on boots"))
    assert "Critical Damage" in text(asker.ask("crit damage on gloves"))
    assert "ignored: flurble" in text(asker.ask("flurble res on rings"))
    assert "can't find" in asker.ask("movement speed on rings").headline or "ignored" in text(
        asker.ask("movement speed on rings")
    )


def test_notes_and_augments(asker):
    assert "can't be fractured" in text(asker.ask("can I fracture a desecrated mod"))
    assert "+1 Suffix Modifier allowed" in text(asker.ask("what does serles triumph do"))


def test_every_crafting_omen_is_understood(asker):
    """An omen that names an orb, essence or desecration must have a trigger, or answers would say No."""
    for thing in asker.things:
        if thing.kind == OMEN and any(w in thing.text for w in (" Orb ", "Orb of", "Essence", "Desecrat")):
            assert omen_triggers(thing.text), thing


def test_every_known_name_is_found(asker):
    for thing in asker.things:
        assert thing in asker.find(thing.name), thing.name


def test_examples_have_answers(asker):
    for question in EXAMPLES:
        assert "don't know" not in asker.ask(question).headline
