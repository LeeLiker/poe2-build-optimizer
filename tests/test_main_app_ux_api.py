"""Unit tests for Phase 4 main-app UX endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api import create_app


def _write_fake_economy(path: Path) -> None:
    snap = {
        "schema": "poe2_build_economy_v1",
        "league": "Conquerors of Wraeclast",
        "fetched_at": 1700000000,
        "rates": {"ex_per_div": 360.0, "chaos_per_div": 12.0, "ex_per_chaos": 30.0},
        "currency_prices": {
            "Divine Orb": {"price_ex": 360.0, "price_div": 1.0, "category": "Currency", "icon": None},
            "Exalted Orb": {"price_ex": 1.0, "price_div": 0.0028, "category": "Currency", "icon": None},
            "Chaos Orb": {"price_ex": 30.0, "price_div": 0.083, "category": "Currency", "icon": None},
            "Omen of Whittling": {"price_ex": 1800.0, "price_div": 5.0, "category": "Ritual", "icon": None},
        },
        "unique_prices": [
            {
                "name": "Mageblood",
                "base_type": "Heavy Belt",
                "category": "UniqueAccessories",
                "price_ex": 36000.0,
                "price_div": 100.0,
                "listing_count": 42,
                "change_pct": 5.2,
                "icon": "https://example.com/mageblood.webp",
                "corrupted": False,
            }
        ],
    }
    path.write_text(json.dumps(snap), encoding="utf-8")


def _make_client(tmp_path: Path) -> TestClient:
    cache_path = tmp_path / "economy_cache.json"
    _write_fake_economy(cache_path)
    app = create_app(economy_cache_path=cache_path, enable_pob_engine=False)
    return TestClient(app)


def test_live_active_build_endpoint_returns_active_session_build(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    r_set = client.post(
        "/api/session/active",
        json={
            "source": "optimizer",
            "label": "Test Stormweaver",
            "build_input": "https://pobb.in/TEST123",
        },
    )
    assert r_set.status_code == 200

    res = client.get("/api/live/active-build")
    assert res.status_code == 200
    body = res.json()
    assert body["available"] is True
    assert body["label"] == "Test Stormweaver"
    assert body["build_input"] == "https://pobb.in/TEST123"
    assert isinstance(body["local_builds"], list)


def test_live_active_build_endpoint_empty_graceful(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.get("/api/live/active-build")
    assert res.status_code == 200
    body = res.json()
    assert isinstance(body["available"], bool)
    assert isinstance(body["local_builds"], list)
    assert "build_input" in body


def test_quick_price_check_currency_name(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.post("/api/studio/quick-price-check", json={"text": "Divine Orb"})
    assert res.status_code == 200
    body = res.json()
    assert body["found"] is True
    assert body["kind"] == "material"
    assert body["name"] == "Divine Orb"
    assert body["price_ex"] == 360.0
    assert body["price_div"] == 1.0


def test_quick_price_check_unique_clipboard(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    clipboard = (
        "Item Class: Belts\n"
        "Rarity: Unique\n"
        "Mageblood\n"
        "Heavy Belt\n"
        "--------\n"
        "Item Level: 84\n"
        "--------\n"
        "+25 to Strength\n"
    )
    res = client.post("/api/studio/quick-price-check", json={"text": clipboard})
    assert res.status_code == 200
    body = res.json()
    assert body["found"] is True
    assert body["kind"] == "unique"
    assert body["name"] == "Mageblood"
    assert body["price_div"] == 100.0
    assert body["listing_count"] == 42


def test_quick_price_check_rare_clipboard_suggests_coach(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    clipboard = (
        "Item Class: Wands\n"
        "Rarity: Rare\n"
        "Storm Bite\n"
        "Dueling Wand\n"
        "--------\n"
        "Item Level: 82\n"
        "--------\n"
        "+78% increased Spell Damage\n"
        "+19% increased Cast Speed\n"
    )
    res = client.post("/api/studio/quick-price-check", json={"text": clipboard})
    assert res.status_code == 200
    body = res.json()
    assert body["found"] is True
    assert body["kind"] == "rare_item"
    assert body["can_open_coach"] is True
    assert "Craft Coach" in body["note"]


def test_quick_price_check_unknown_query(tmp_path: Path) -> None:
    client = _make_client(tmp_path)
    res = client.post("/api/studio/quick-price-check", json={"text": "NonexistentXYZ999"})
    assert res.status_code == 200
    body = res.json()
    assert body["found"] is False
    assert body["matches"] == []
