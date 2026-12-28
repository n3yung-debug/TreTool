"""User settings, saved as JSON in the user folder."""

from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from .paths import write_text_safely

DEFAULT_LEAGUE = "HC Conquerors of Wraeclast"


class Settings(BaseModel):
    league: str = DEFAULT_LEAGUE
    thin_market_units: float = Field(default=10, ge=0)
    always_on_top: bool = False
    include_bonded: bool = False
    owns_greater_annulment: bool = False

    @classmethod
    def load(cls, folder: Path) -> "Settings":
        try:
            return cls.model_validate_json((folder / "settings.json").read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            return cls()

    def save(self, folder: Path) -> None:
        write_text_safely(folder / "settings.json", self.model_dump_json(indent=2))
