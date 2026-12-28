"""Prices: poe.ninja's public exchange API, a disk cache, and the user's manual prices.

Every price is held in Divine Orbs together with where it came from and when.
"""

import re
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from . import __version__
from .paths import write_text_safely

API = "https://poe.ninja/poe2/api/economy"
TYPES = (
    "Currency", "Fragments", "Abyss", "Ritual", "Essences", "Runes", "Expedition",
    "Delirium", "Breach", "SoulCores", "Idols", "UncutGems", "LineageSupportGems",
)  # fmt: skip
MAX_AGE = timedelta(hours=1)  # poe.ninja itself updates about hourly
MIN_GAP = timedelta(minutes=1)  # floor for the manual Refresh button
_RETRY_WAITS = (2.0, 6.0)

# Not on poe.ninja's exchange. Bloodvial names aren't in the bundled data: the user adds them.
MANUAL_ITEMS = (
    "Crimson Iron", "Sanguine Iron", "Sovereign Iron", "Sanguar Resin",
    "Scarlet Hide", "Incurable Hide", "Undying Hide", "Sanguar Thread",
    "Vermilion Gold", "Auric Gold", "Eternal Gold", "Sanguar Oil", "Raw Bloodstone",
    "Runic Alloy", "Adaptive Alloy", "Protective Alloy", "Expansive Alloy", "Swift Alloy",
    "Cyclonic Alloy", "Prismatic Alloy", "Mystic Alloy", "Sovereign Alloy", "Celestial Alloy",
    "Transcendent Alloy", "The Runebinder's Alloy", "The Runefather's Alloy",
)  # fmt: skip


class PriceError(Exception):
    """A fetch failed in a way worth showing to the user."""


class Price(BaseModel):
    name: str
    category: str
    divine: float
    # Units traded, worked out from poe.ninja's traded value. None if unknown.
    units: float | None = None
    source: Literal["poe.ninja", "manual"] = "poe.ninja"
    as_of: datetime

    def is_thin(self, threshold: float) -> bool:
        return self.source == "poe.ninja" and (self.units is None or self.units < threshold)


class Snapshot(BaseModel):
    league: str
    checked_at: datetime
    exalted_per_divine: float
    prices: list[Price]
    failed: list[str] = Field(default_factory=list)  # types kept from an older fetch, or missing

    @property
    def oldest(self) -> datetime:
        return min((p.as_of for p in self.prices), default=self.checked_at)


def exalted_rate(payload: dict) -> tuple[float, float]:
    """(divines per primary unit, exalted per divine), read from the `core` block."""
    core = payload["core"]
    rates = {**core["rates"], core["primary"]: 1.0}
    divine, exalted = float(rates["divine"]), float(rates["exalted"])
    if divine <= 0 or exalted <= 0:
        raise ValueError("exchange rates must be positive")
    return divine, exalted / divine


def parse_overview(payload: dict, category: str, now: datetime) -> list[Price]:
    names = {entry["id"]: entry["name"] for entry in payload["items"]}
    if not payload["lines"]:
        return []
    divines_per_primary, _ = exalted_rate(payload)
    prices = []
    for line in payload["lines"]:
        value = line.get("primaryValue")
        if line["id"] not in names or not value or value <= 0:
            continue
        volume = line.get("volumePrimaryValue")
        prices.append(
            Price(
                name=names[line["id"]],
                category=category,
                divine=value * divines_per_primary,
                units=None if volume is None else volume / value,
                as_of=now,
            )
        )
    return prices


class NinjaClient:
    def __init__(self, http: httpx.Client | None = None, sleep: Callable[[float], None] = time.sleep):
        self._http = http or httpx.Client(
            timeout=20, headers={"User-Agent": f"PoE2CraftPlanner/{__version__}"}, follow_redirects=True
        )
        self._sleep = sleep

    def _get(self, path: str, **params: str) -> dict | list:
        for wait in (*_RETRY_WAITS, None):
            try:
                response = self._http.get(f"{API}/{path}", params=params)
            except httpx.HTTPError as error:
                problem = f"poe.ninja can't be reached ({type(error).__name__})"
            else:
                if response.status_code == 200:
                    try:
                        return response.json()
                    except ValueError:
                        raise PriceError("poe.ninja sent something that isn't JSON") from None
                problem = f"poe.ninja answered with error {response.status_code}"
                if response.status_code != 429 and response.status_code < 500:
                    break
                asked = response.headers.get("Retry-After", "")
                if asked.isdigit() and int(asked) > max(_RETRY_WAITS):
                    break  # told to stay away for longer than we'd wait here
            if wait is not None:
                self._sleep(wait)
        raise PriceError(problem)

    def leagues(self) -> list[str]:
        payload = self._get("leagues")
        entries = payload if isinstance(payload, list) else next(
            (value for value in payload.values() if isinstance(value, list)), []
        )
        names = [e if isinstance(e, str) else e.get("id") or e.get("name") for e in entries]
        if not any(names):
            raise PriceError("poe.ninja's league list has changed format")
        return [name for name in names if name]

    def snapshot(self, league: str, previous: Snapshot | None = None) -> Snapshot:
        """Fetch every type. One that fails keeps its older prices, with their older time."""
        now = datetime.now(UTC)
        kept: dict[str, list[Price]] = {}
        for price in previous.prices if previous else []:
            kept.setdefault(price.category, []).append(price)
        rate = previous.exalted_per_divine if previous else None
        prices, failed, error = [], [], None
        for category in TYPES:
            try:
                payload = self._get("exchange/current/overview", league=league, type=category)
                fetched = parse_overview(payload, category, now)
                if category == "Currency":
                    if not fetched:
                        raise PriceError(f"poe.ninja has no prices for {league}")
                    rate = exalted_rate(payload)[1]
                prices += fetched
            except PriceError as problem:
                error = problem
            except (KeyError, TypeError, ValueError, AttributeError):
                error = PriceError("poe.ninja's price data has changed format")
            else:
                continue
            if category == "Currency":
                raise error  # nothing else is usable without the exchange rate
            failed.append(category)
            prices += kept.get(category, [])
        return Snapshot(league=league, checked_at=now, exalted_per_divine=rate, prices=prices, failed=failed)


class PriceCache:
    def __init__(self, folder: Path):
        self._folder = folder / "prices"

    def _path(self, league: str) -> Path:
        return self._folder / f"{re.sub(r'[^A-Za-z0-9]+', '_', league)}.json"

    def load(self, league: str) -> Snapshot | None:
        try:
            snapshot = Snapshot.model_validate_json(self._path(league).read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            return None
        return snapshot if snapshot.league == league else None

    def save(self, snapshot: Snapshot) -> None:
        write_text_safely(self._path(snapshot.league), snapshot.model_dump_json())


def refresh_due(snapshot: Snapshot | None, last_try: datetime | None, now: datetime, manual: bool = False) -> bool:
    gap = MIN_GAP if manual else MAX_AGE
    latest = max((t for t in (snapshot and snapshot.checked_at, last_try) if t), default=None)
    return latest is None or now - latest >= gap


class ManualPrice(BaseModel):
    name: str
    amount: float = Field(gt=0)
    currency: Literal["exalted", "divine"] = "exalted"
    entered: date


class ManualPrices(BaseModel):
    entries: list[ManualPrice] = Field(default_factory=list)

    @classmethod
    def load(cls, folder: Path) -> "ManualPrices":
        path = folder / "manual_prices.json"
        try:
            return cls.model_validate_json(path.read_text(encoding="utf-8"))
        except OSError:
            return cls()
        except ValidationError:
            # Hand-typed data: keep the unreadable file instead of overwriting it later.
            path.replace(path.with_suffix(".broken.json"))
            return cls()

    def save(self, folder: Path) -> None:
        write_text_safely(folder / "manual_prices.json", self.model_dump_json(indent=2))

    def set(self, name: str, amount: float | None, currency: str, today: date) -> None:
        self.entries = [e for e in self.entries if e.name.lower() != name.lower()]
        if amount is not None:
            self.entries.append(ManualPrice(name=name, amount=amount, currency=currency, entered=today))

    def get(self, name: str) -> ManualPrice | None:
        return next((e for e in self.entries if e.name.lower() == name.lower()), None)


class PriceBook:
    """Looks up one price per item name. A manual price wins over poe.ninja."""

    def __init__(self, snapshot: Snapshot | None, manual: ManualPrices):
        self.exalted_per_divine = snapshot.exalted_per_divine if snapshot else None
        self._prices = {p.name.lower(): p for p in snapshot.prices} if snapshot else {}
        for entry in manual.entries:
            if entry.currency == "divine":
                divine = entry.amount
            elif self.exalted_per_divine:
                divine = entry.amount / self.exalted_per_divine
            else:
                continue  # no exchange rate yet
            self._prices[entry.name.lower()] = Price(
                name=entry.name,
                category="Manual",
                divine=divine,
                source="manual",
                as_of=datetime(entry.entered.year, entry.entered.month, entry.entered.day, tzinfo=UTC),
            )

    def get(self, name: str) -> Price | None:
        """None means "price needed": never treat it as free."""
        return self._prices.get(name.lower())

    def all(self) -> list[Price]:
        return sorted(self._prices.values(), key=lambda p: (-p.divine, p.name))

    def exalted(self, price: Price) -> float | None:
        return price.divine * self.exalted_per_divine if self.exalted_per_divine else None


def format_amount(value: float | None) -> str:
    if value is None:
        return "?"
    if value >= 100:
        return f"{value:,.0f}"
    if value >= 1:
        return f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{value:.2g}" if value >= 0.0001 else "<0.0001"
