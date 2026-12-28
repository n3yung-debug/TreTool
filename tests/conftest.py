import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from craftplanner.moddb import default_db  # noqa: E402

ITEMS = Path(__file__).parent / "fixtures" / "items"


def item_text(stem: str) -> str:
    return (ITEMS / f"{stem}.advanced.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def db():
    return default_db()
