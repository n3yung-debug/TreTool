import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from conftest import fake_client, overview

from craftplanner.prices import (
    ManualPrices,
    PriceBook,
    PriceCache,
    PriceError,
    TYPES,
    exalted_rate,
    format_amount,
    parse_overview,
    refresh_due,
)

LEAGUE = "HC Conquerors of Wraeclast"
NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


def test_snapshot_has_values_units_and_rate():
    snapshot = fake_client().snapshot(LEAGUE)
    book = PriceBook(snapshot, ManualPrices())
    omen = book.get("omen of light")
    assert (omen.divine, book.exalted(omen), omen.units) == (2, 330, 4)
    assert omen.is_thin(10) and not omen.is_thin(4)
    assert snapshot.exalted_per_divine == 165 and snapshot.failed == []


def test_reference_currency_is_read_not_assumed():
    payload = overview("Ritual")
    payload["core"] = {"primary": "exalted", "rates": {"divine": 0.005}}
    payload["lines"][0]["primaryValue"] = 400
    [price] = parse_overview(payload, "Ritual", NOW)
    assert price.divine == pytest.approx(2)


def test_failed_type_keeps_older_prices_and_their_time():
    old = fake_client().snapshot(LEAGUE)
    for price in old.prices:
        price.as_of -= timedelta(hours=5)
    new = fake_client(broken=("Ritual",)).snapshot(LEAGUE, old)
    omen = next(p for p in new.prices if p.name == "Omen of Light")
    assert new.failed == ["Ritual"] and new.checked_at - omen.as_of > timedelta(hours=4)
    assert new.oldest == omen.as_of


def test_retries_server_errors_but_not_refusals():
    calls = []
    with pytest.raises(PriceError, match="503"):
        fake_client(broken=("Currency",), calls=calls).snapshot(LEAGUE)
    assert calls == ["Currency"] * 3
    calls.clear()
    with pytest.raises(PriceError, match="404"):
        fake_client(status=404, calls=calls).snapshot(LEAGUE)
    assert calls == ["Currency"]


def test_one_request_per_type():
    calls = []
    fake_client(calls=calls).snapshot(LEAGUE)
    assert calls == list(TYPES)


def test_cache_round_trip_and_damage(tmp_path):
    cache = PriceCache(tmp_path)
    snapshot = fake_client().snapshot(LEAGUE)
    cache.save(snapshot)
    assert cache.load(LEAGUE) == snapshot
    assert cache.load("Standard") is None
    next((tmp_path / "prices").glob("*.json")).write_text("{broken")
    assert cache.load(LEAGUE) is None


def test_refresh_limits():
    snapshot = fake_client().snapshot(LEAGUE)
    snapshot.checked_at = NOW
    assert refresh_due(None, None, NOW)
    assert not refresh_due(snapshot, None, NOW + timedelta(minutes=59))
    assert refresh_due(snapshot, None, NOW + timedelta(minutes=60))
    assert not refresh_due(None, NOW, NOW + timedelta(minutes=59))  # a failure backs off too
    assert not refresh_due(snapshot, None, NOW + timedelta(seconds=30), manual=True)
    assert refresh_due(snapshot, None, NOW + timedelta(seconds=60), manual=True)


def test_manual_prices(tmp_path):
    manual = ManualPrices()
    manual.set("Omen of Light", 1, "divine", date(2026, 12, 28))
    manual.set("Swift Alloy", 330, "exalted", date(2026, 12, 28))
    manual.save(tmp_path)
    loaded = ManualPrices.load(tmp_path)
    book = PriceBook(fake_client().snapshot(LEAGUE), loaded)
    assert (book.get("Omen of Light").divine, book.get("Omen of Light").source) == (1, "manual")
    assert book.get("Swift Alloy").divine == 2
    assert book.get("Runic Alloy") is None  # "price needed", never zero
    assert PriceBook(None, loaded).get("Swift Alloy") is None  # no exchange rate yet


def test_damaged_manual_file_is_kept(tmp_path):
    (tmp_path / "manual_prices.json").write_text("{broken")
    assert ManualPrices.load(tmp_path).entries == []
    assert (tmp_path / "manual_prices.broken.json").read_text() == "{broken"


@pytest.mark.parametrize(
    ("value", "text"),
    [(1234.5, "1,234"), (12.5, "12.5"), (3, "3"), (0.00606, "0.0061"), (0, "<0.0001"), (None, "?")],
)
def test_format_amount(value, text):
    assert format_amount(value) == text


def test_real_poe_ninja_responses():
    """Verbatim responses for HC Conquerors of Wraeclast, fetched 2026-12-28."""
    folder = Path(__file__).parent / "fixtures" / "prices"
    currency, ritual = (json.loads((folder / f"{t}.json").read_text(encoding="utf-8")) for t in ("Currency", "Ritual"))
    assert exalted_rate(currency) == (1, 161)
    prices = {p.name: p for p in parse_overview(currency, "Currency", NOW) + parse_overview(ritual, "Ritual", NOW)}
    assert len(prices) == 80
    assert prices["Divine Orb"].divine == 1
    assert prices["Exalted Orb"].divine == pytest.approx(1 / 161, rel=1e-3)
    echoes = prices["Omen of Abyssal Echoes"]
    assert echoes.divine == 3.56 and echoes.units == pytest.approx(275.5 / 3.56)
