"""Unit tests for backend.live_economy (mocked HTTP)."""

import json
import sys
import urllib.error
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.live_economy import (
    EconomyIndex,
    choose_active_league,
    fetch_economy_snapshot,
    load_economy_cache,
    save_economy_cache,
    sync_economy,
)


class _FakeClient:
    def __init__(self, routes: dict):
        self.routes = routes

    def __call__(self, url: str):
        for frag, payload in self.routes.items():
            if frag in url:
                if isinstance(payload, BaseException):
                    raise payload
                return payload
        raise urllib.error.HTTPError(url, 404, "Not Found", None, None)


_EXCHANGE_CURRENCY = {
    "core": {
        "primary": "divine",
        "secondary": "chaos",
        "rates": {"exalted": 380.0, "chaos": 25.0},
        "items": [
            {"id": "divine", "name": "Divine Orb"},
            {"id": "exalted", "name": "Exalted Orb"},
        ],
    },
    "items": [
        {"id": "divine", "name": "Divine Orb"},
        {"id": "exalted", "name": "Exalted Orb"},
        {"id": "chaos", "name": "Chaos Orb"},
    ],
    "lines": [
        {"id": "divine", "primaryValue": 1.0, "volumePrimaryValue": 1000.0},
        {"id": "exalted", "primaryValue": 0.00263, "volumePrimaryValue": 500.0},
        {"id": "chaos", "primaryValue": 0.04, "volumePrimaryValue": 800.0},
    ],
}

_STASH_UNIQUES = {
    "core": {"primary": "divine", "rates": {"exalted": 380.0, "chaos": 25.0}},
    "lines": [
        {
            "name": "Mageblood",
            "baseType": "Utility Belt",
            "primaryValue": 400.0,
            "listingCount": 500,
            "corrupted": False,
            "sparkLine": {"totalChange": 2.5},
        },
        {
            "name": "Mageblood",
            "baseType": "Utility Belt",
            "primaryValue": 250.0,
            "listingCount": 50,
            "corrupted": True,
        },
        {
            "name": "Astramentis",
            "baseType": "Stellar Amulet",
            "primaryValue": 1.2,
            "listingCount": 1200,
            "corrupted": False,
        },
    ],
}


def test_choose_active_league_prefers_seasonal():
    leagues = [
        {"id": "Standard", "name": "Standard"},
        {"id": "Conquerors of Wraeclast", "name": "Conquerors of Wraeclast"},
    ]
    assert choose_active_league(leagues) == "Conquerors of Wraeclast"
    assert choose_active_league(leagues, requested="standard") == "Standard"


def test_fetch_economy_snapshot_converts_div_and_ex_and_handles_partial_errors():
    client = _FakeClient({
        "/leagues": [
            {"id": "Conquerors of Wraeclast", "name": "Conquerors of Wraeclast"},
            {"id": "Standard", "name": "Standard"},
        ],
        "type=Currency": _EXCHANGE_CURRENCY,
        "type=UniqueAccessories": _STASH_UNIQUES,
        "type=Runes": ValueError("bad json"),
    })
    snap = fetch_economy_snapshot(http_get=client)
    assert snap["league"] == "Conquerors of Wraeclast"
    assert snap["rates"]["ex_per_div"] == pytest.approx(380.0)
    assert snap["currency_prices"]["Divine Orb"]["price_ex"] == pytest.approx(380.0)
    assert snap["currency_prices"]["Exalted Orb"]["price_ex"] == pytest.approx(1.0)
    assert snap["currency_prices"]["Chaos Orb"]["price_ex"] == pytest.approx(0.04 * 380.0)
    assert any("Runes" in e for e in snap["errors"])

    idx = EconomyIndex(snap)
    assert idx.get_price_ex("divine orb") == pytest.approx(380.0)
    assert idx.get_price_div("Divine Orb") == pytest.approx(1.0)

    mb = idx.get_unique_price("Mageblood", "Utility Belt", allow_corrupted=False)
    assert mb is not None and mb["price_div"] == pytest.approx(400.0)
    assert mb["corrupted"] is False


def test_sync_economy_preserves_cache_on_total_failure(tmp_path: Path):
    cache_path = tmp_path / "economy_cache.json"
    existing = {
        "schema": "poe2_build_economy_v1",
        "league": "Conquerors of Wraeclast",
        "rates": {"ex_per_div": 350.0},
        "currency_prices": {"Divine Orb": {"price_ex": 350.0, "price_div": 1.0, "category": "Currency", "volume_ex": 1.0}},
        "unique_prices": [],
        "errors": [],
    }
    save_economy_cache(existing, cache_path)
    out = sync_economy(cache_path=cache_path, http_get=_FakeClient({}))
    assert out["rates"]["ex_per_div"] == pytest.approx(350.0)
    assert load_economy_cache(cache_path) == existing
