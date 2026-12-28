"""Where bundled and writable files live, both from source and inside a PyInstaller exe."""

import os
import sys
from pathlib import Path


def data_dir() -> Path:
    bundle = getattr(sys, "_MEIPASS", None)
    root = Path(bundle) if bundle else Path(__file__).resolve().parents[2]
    return root / "data" / "poe2db"


def user_dir() -> Path:
    """Settings, price cache and manual prices. Never next to the exe."""
    base = os.environ.get("APPDATA") or Path.home() / ".config"
    return Path(base) / "PoE2CraftPlanner"


def write_text_safely(path: Path, text: str) -> None:
    """Replace a file in one step, so a crash can't leave half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)
