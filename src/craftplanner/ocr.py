"""Screenshot path: image -> text lines -> a draft the user must confirm -> item text.

Reading uses the OCR built into Windows, so nothing extra is installed. OCR misreads numbers,
so a draft is never planned with until the user has checked it (ui/screenshot_dialog.py).
"""

import asyncio
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

from pydantic import BaseModel, Field
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from .moddb import CRAFTED_SECTIONS, SOCKET_SECTIONS, ClassMods, ModDb, copy_shape
from .models import Rarity

_MATCH = 0.82  # how alike a line and a known mod must be before the wording is corrected
_SMALLEST_TEXT_WIDTH = 1600  # small crops are enlarged: OCR struggles with tiny text


class OcrError(Exception):
    pass


# --- Reading the image (Windows only) -------------------------------------------------------


def available() -> bool:
    return sys.platform == "win32"


def read_image(image: QImage) -> list[str]:
    """Text lines, top to bottom."""
    if not available():
        raise OcrError("Reading screenshots only works on Windows.")
    if image.isNull():
        raise OcrError("That isn't an image this app can open.")
    # Qt's own thread can't wait on Windows' async calls, so use a fresh one.
    with ThreadPoolExecutor(1) as pool:
        return pool.submit(lambda: asyncio.run(_recognise(image))).result()


async def _recognise(image: QImage) -> list[str]:
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
    except ImportError as error:
        raise OcrError(f"Windows' text recognition couldn't be loaded ({error}).") from error

    engine = OcrEngine.try_create_from_language(Language("en-US"))
    engine = engine or OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise OcrError(
            "Windows has no text recognition for English installed. "
            "Add English under Settings > Time & language > Language & region."
        )
    limit = OcrEngine.max_image_dimension
    width = min(max(image.width(), min(image.width() * 3, _SMALLEST_TEXT_WIDTH)), limit)
    image = image.scaledToWidth(width, Qt.TransformationMode.SmoothTransformation)
    if image.height() > limit:
        image = image.scaledToHeight(limit, Qt.TransformationMode.SmoothTransformation)
    image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)  # BGRA in memory
    pixels = bytes(image.constBits())
    bitmap = SoftwareBitmap.create_copy_from_buffer(pixels, BitmapPixelFormat.BGRA8, image.width(), image.height())
    result = await engine.recognize_async(bitmap)
    words = [
        (w.bounding_rect.y + w.bounding_rect.height / 2, w.bounding_rect.height, w.bounding_rect.x, w.text)
        for line in result.lines
        for w in line.words
    ]
    return join_rows(words)


def join_rows(words: list[tuple[float, float, float, str]]) -> list[str]:
    """(middle, height, x, text) per word -> rows. OCR splits a row at wide gaps."""
    rows: list[list[tuple[float, float, float, str]]] = []
    for word in sorted(words):
        if rows and word[0] - rows[-1][-1][0] < 0.5 * max(word[1], rows[-1][-1][1]):
            rows[-1].append(word)
        else:
            rows.append([word])
    return [" ".join(w[3] for w in sorted(row, key=lambda w: w[2])) for row in rows]


# --- Cleaning up the text -------------------------------------------------------------------

_LOOKALIKES = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "S": "5", "B": "8", "Z": "2"})
_NUMBERISH = re.compile(r"(?<![A-Za-z])[+-]?[\dOolI|SBZ][\dOolI|SBZ.()\-]*%?(?![A-Za-z])")
_COPY_NUMBER_TEXT = re.compile(r"-?\d+(?:\.\d+)?(?:\(-?\d+(?:\.\d+)?--?\d+(?:\.\d+)?\))?")
_MERGED_LINES = re.compile(r"(?<=[A-Za-z])(?=\+?#)")


def fix_numbers(line: str) -> str:
    # "Co1d", "Leve1", "T0paz": a digit inside or ending a word is a letter.
    line = re.sub(r"(?<=[A-Za-z][a-z])[01](?![\d%])|(?<=[A-Za-z])[01](?=[a-z])", lambda m: "lo"[m[0] == "0"], line)
    line = re.sub(r"(?<=[\dOolI])\s*[—–]\s*(?=[\dOolI])", "-", line)
    line = re.sub(r"(?<=\d) (?=%)|(?<=\+) (?=\d)", "", line)

    def fix(match: re.Match) -> str:
        text = match[0]
        # Needs a digit, % or + sign, or words like "I" would turn into numbers.
        return text.translate(_LOOKALIKES) if re.search(r"[\d%+]", text) else text

    return _NUMBERISH.sub(fix, line)


def _known_lines(mods: ClassMods) -> set[str]:
    sections = SOCKET_SECTIONS | CRAFTED_SECTIONS | {"Base", "Desecrated Modifiers"}
    return {
        part
        for ladder in mods.ladders
        if ladder.section in sections
        for tier in ladder.tiers
        for part in _MERGED_LINES.split(tier.shape[0])
    }


def correct_line(line: str, known: set[str]) -> tuple[str, bool]:
    """(corrected line, recognised?). Only the wording is corrected, never a number."""
    line = fix_numbers(line)
    template, rolls = copy_shape([line])
    if template in known:
        return line, True
    numbers = _COPY_NUMBER_TEXT.findall(line)
    best, score = "", 0.0
    for candidate in known:
        if candidate.count("#") != len(rolls):
            continue
        ratio = SequenceMatcher(None, template.lower(), candidate.lower()).ratio()
        if ratio > score:
            best, score = candidate, ratio
    if score < _MATCH or len(numbers) != len(rolls):
        return line, False
    for number in numbers:
        best = best.replace("#", number, 1)
    return best, True


# --- The draft ------------------------------------------------------------------------------


class Draft(BaseModel):
    data_class: str | None = None
    rarity: Rarity = Rarity.RARE
    name: str = ""
    base: str = ""
    item_level: int | None = None
    sockets: int = 0
    mods: list[str] = Field(default_factory=list)
    unsure: list[str] = Field(default_factory=list)  # lines not recognised as a known mod
    corrupted: bool = False


_HEADER = re.compile(r"\b(prefix|suffix|implicit|unique) modifier\b", re.I)
_LEVEL = re.compile(r"item level\W*([\dOolISB]+)", re.I)
_PROPERTY = re.compile(
    r"^(quality|armour|evasion( rating)?|energy shield|block chance|(physical|fire|cold|lightning|chaos|elemental) damage"
    r"|critical hit chance|attacks per second|weapon range|sockets?|requires|radius|limited to|note|runic ward"
    r"|grants skill)\b.*[:;]",
    re.I,
)
_STATUS = ("fractured item", "mirrored", "unidentified")


def _words(data_class: str) -> str:
    return re.sub(r"(_(str|dex|int))+$", "", data_class).replace("_", " ")


def guess_class(lines: list[str], db: ModDb) -> str | None:
    """From a class name or gem in the tooltip. Armour types come from the defences shown."""
    text = [re.sub(r"[^a-z ]", "", line.lower()).strip() for line in lines]
    for stem in db.classes:
        name = _words(stem).lower()
        if name == stem.replace("_", " ").lower():
            singular = name.removesuffix("s")
            jewel = stem in ("Ruby", "Emerald", "Sapphire", "Diamond")
            if name in text or singular in text or (jewel and any(name in t.split() for t in text[:3])):
                return stem
        elif name in text or name.removesuffix("s") in text:
            found = [
                attribute
                for attribute, defence in (("str", "armour"), ("dex", "evasion"), ("int", "energy shield"))
                if any(line.lower().startswith(defence) and re.search(r"[:;]", line) for line in lines)
            ]
            full = "_".join([_words(stem).replace(" ", "_"), *found])
            return full if full in db.classes else None
    return None


def make_draft(lines: list[str], db: ModDb, data_class: str | None = None) -> Draft:
    lines = [fix_numbers(line.strip()) for line in lines if line.strip()]
    draft = Draft(data_class=data_class or guess_class(lines, db))
    known = _known_lines(db.get(draft.data_class)) if draft.data_class else set()
    title: list[str] = []
    in_title, tags = True, ""
    for line in lines:
        lower = line.lower()
        if level := _LEVEL.search(line):
            draft.item_level = int(level[1].translate(_LOOKALIKES))
            in_title = False
        elif _PROPERTY.match(line):
            if lower.startswith("socket"):
                draft.sockets = len(re.findall(r"\bS\b", line.split(":")[-1]))
            in_title = False
        elif _HEADER.search(line):
            found = re.findall(r"fractured|crafted|desecrated|prefix|suffix|implicit", lower.split("modifier")[0])
            tags = "".join(f" ({tag})" for tag in found)
            in_title = False
        elif lower in ("corrupted", "twice corrupted"):
            draft.corrupted = True
        elif lower in _STATUS or lower.startswith(("place into", "right click", "shift click")):
            continue
        else:
            text, recognised = correct_line(line, known)
            if in_title and not recognised and not re.search(r"\d", text):
                title.append(line)
                continue
            in_title = False
            draft.mods.append(text + tags)
            if not recognised and "implicit" not in tags:
                draft.unsure.append(text + tags)
    kind = _words(draft.data_class).lower() if draft.data_class else ""
    title = [t for t in title if t.lower().rstrip("s") != kind.rstrip("s")]
    if title:
        draft.name = title[0] if len(title) > 1 else ""
        draft.base = title[1] if len(title) > 1 else title[0]
    if draft.data_class in ("Ruby", "Emerald", "Sapphire", "Diamond"):
        draft.base = draft.data_class
    return draft


def compose(draft: Draft) -> str:
    """The draft as plain item text for item_parser."""
    data_class = draft.data_class or ""
    jewel = data_class in ("Ruby", "Emerald", "Sapphire", "Diamond")
    attributes = [a.title() for a in re.findall(r"_(str|dex|int)(?=_|$)", data_class)]
    base = data_class if jewel else draft.base or "Unknown Base"
    sections = [
        [
            f"Item Class: {'Jewels' if jewel else _words(data_class)}",
            f"Rarity: {draft.rarity}",
            *([draft.name or "Unnamed"] if draft.rarity is Rarity.RARE else []),
            base,
        ]
    ]
    if attributes:  # tells the parser which armour type this is
        sections.append(["Requires: " + ", ".join(f"1 {a}" for a in attributes)])
    if draft.sockets:
        sections.append(["Sockets: " + "S " * draft.sockets])
    if draft.item_level is not None:
        sections.append([f"Item Level: {draft.item_level}"])
    lines = [line.strip() for line in draft.mods if line.strip()]
    for tag in ("(rune)", "(enchant)", "(implicit)"):
        sections.append([line for line in lines if line.endswith(tag)])
    sections.append([line for line in lines if not line.endswith(("(rune)", "(enchant)", "(implicit)"))])
    if draft.corrupted:
        sections.append(["Corrupted"])
    return "\n--------\n".join("\n".join(section) for section in sections if section)
