import os
from pathlib import Path

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from craftplanner.moddb import default_db  # noqa: E402
from craftplanner.prices import NinjaClient  # noqa: E402

ITEMS = Path(__file__).parent / "fixtures" / "items"


def item_text(stem: str) -> str:
    return (ITEMS / f"{stem}.advanced.txt").read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def db():
    return default_db()


def overview(category: str) -> dict:
    """A made-up response in poe.ninja's shape."""
    rows = {
        "Currency": [("divine", "Divine Orb", 1.0, 5000.0), ("exalted", "Exalted Orb", 1 / 165, 9000.0)],
        "Ritual": [("omen-of-light", "Omen of Light", 2.0, 8.0)],
    }.get(category, [])
    return {
        "core": {"primary": "divine", "rates": {"exalted": 165.0}},
        "items": [{"id": i, "name": n} for i, n, _, _ in rows],
        "lines": [{"id": i, "primaryValue": v, "volumePrimaryValue": t} for i, _, v, t in rows],
    }


def fake_client(status: int = 200, broken: tuple[str, ...] = (), calls: list | None = None) -> NinjaClient:
    def handle(request: httpx.Request) -> httpx.Response:
        category = request.url.params.get("type")
        if calls is not None:
            calls.append(category or "leagues")
        if status != 200 or category in broken:
            return httpx.Response(status if status != 200 else 503)
        if category is None:
            return httpx.Response(200, json=[{"id": "HC Conquerors of Wraeclast"}, {"id": "Standard"}])
        return httpx.Response(200, json=overview(category))

    return NinjaClient(httpx.Client(transport=httpx.MockTransport(handle)), sleep=lambda _: None)
