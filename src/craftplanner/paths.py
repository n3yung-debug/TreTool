"""Where bundled files live, both from source and inside a PyInstaller exe."""

import sys
from pathlib import Path


def data_dir() -> Path:
    bundle = getattr(sys, "_MEIPASS", None)
    root = Path(bundle) if bundle else Path(__file__).resolve().parents[2]
    return root / "data" / "poe2db"
