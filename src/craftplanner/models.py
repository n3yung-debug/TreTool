"""Data models for a parsed item."""

from enum import StrEnum

from pydantic import BaseModel, Field


class Rarity(StrEnum):
    NORMAL = "Normal"
    MAGIC = "Magic"
    RARE = "Rare"
    UNIQUE = "Unique"


class Side(StrEnum):
    PREFIX = "prefix"
    SUFFIX = "suffix"


class ModKind(StrEnum):
    EXPLICIT = "explicit"  # a prefix or suffix
    IMPLICIT = "implicit"
    UNIQUE = "unique"
    ENCHANT = "enchant"  # "{ Enhancement }", e.g. an anointed passive
    CORRUPTION = "corruption"
    RUNE = "rune"  # any socketed augment; the copy never names it


class Roll(BaseModel):
    """A number in a mod line. low/high keep the copy's order and may be descending."""

    value: float
    low: float | None = None
    high: float | None = None


class TierRef(BaseModel):
    """A tier in the bundled data that a mod line matches."""

    section: str
    side: Side | None
    name: str
    tier: int
    item_level: int


class ItemMod(BaseModel):
    kind: ModKind
    lines: list[str]
    side: Side | None = None
    name: str | None = None
    tier: int | None = None
    tags: list[str] = Field(default_factory=list)
    rolls: list[Roll] = Field(default_factory=list)
    fractured: bool = False
    desecrated: bool = False
    crafted: bool = False
    unrevealed: bool = False
    # "34% Increased" in the header. The numbers in `lines` are the values BEFORE this.
    scaling_percent: int | None = None
    matches: list[TierRef] = Field(default_factory=list)
    # Prefix/suffix and tier came from the data, not from the copy itself.
    inferred: bool = False
    ambiguous: bool = False

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


class Item(BaseModel):
    item_class: str
    rarity: Rarity
    name: str | None = None
    base: str
    item_level: int | None = None
    quality: int | None = None
    quality_type: str | None = None  # e.g. "Attack Modifiers" for a catalyst
    properties: dict[str, str] = Field(default_factory=dict)
    required_level: int | None = None
    required_attributes: dict[str, int] = Field(default_factory=dict)
    sockets: int = 0
    granted_skills: list[str] = Field(default_factory=list)
    mods: list[ItemMod] = Field(default_factory=list)
    corruptions: int = 0  # 0, 1 ("Corrupted") or 2 ("Twice Corrupted")
    mirrored: bool = False
    fractured: bool = False
    unidentified: bool = False
    note: str | None = None
    other_text: list[str] = Field(default_factory=list)  # flavour and usage text
    advanced: bool = False
    data_class: str | None = None  # file stem in data/poe2db/mods, None if not covered
    warnings: list[str] = Field(default_factory=list)

    def side_mods(self, side: Side) -> list[ItemMod]:
        return [m for m in self.mods if m.kind is ModKind.EXPLICIT and m.side is side]
