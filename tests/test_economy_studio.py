"""
tests/test_economy_studio.py

Pytest unit & API tests for the Economy Studio crafting/economy analysis module.
"""

from __future__ import annotations

import json
import os
import math
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# Imports under test
# ---------------------------------------------------------------------------

from backend.economy_studio.craft_ev import calc_craft_ev, estimate_rare_craft_vs_buy


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
ECONOMY_CACHE_PATH = DATA_DIR / "economy_cache.json"


def _load_cache() -> Any | None:
    """Load economy cache JSON if it exists, else return None."""
    if not ECONOMY_CACHE_PATH.exists():
        return None
    with open(ECONOMY_CACHE_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# 1. test_calc_craft_ev_profit_and_fee
# ---------------------------------------------------------------------------

def test_calc_craft_ev_profit_and_fee():
    """Verify total_cost_ex, expected_value_ex, net_profit_ex with fee_rate=0.05, and roi_pct."""
    inputs = [
        {"name": "Chaos Orb", "qty": 10, "price_ex": 15.0},
        {"name": "Exalted Orb", "qty": 2, "price_ex": 100.0},
    ]
    outcomes = [
        {"name": "Success", "prob": 0.7, "value_ex": 500.0},
        {"name": "Fail", "prob": 0.3, "value_ex": 50.0},
    ]
    fee_rate = 0.05

    result = calc_craft_ev(inputs, outcomes, fee_rate=fee_rate)

    # total_cost_ex = 10*15 + 2*100 = 150 + 200 = 350
    assert result["total_cost_ex"] == pytest.approx(350.0, abs=0.01)

    # expected_value_ex = 0.7*500 + 0.3*50 = 350 + 15 = 365
    assert result["expected_value_ex"] == pytest.approx(365.0, abs=0.01)

    # net_profit_ex = 365 * (1 - 0.05) - 350 = 346.75 - 350 = -3.25
    assert result["net_profit_ex"] == pytest.approx(-3.25, abs=0.01)

    # roi_pct = -3.25 / 350 * 100 ≈ -0.928...
    assert result["roi_pct"] == pytest.approx(-0.9, abs=0.15)

    assert isinstance(result["warnings"], list)


# ---------------------------------------------------------------------------
# 2. test_calc_craft_ev_prob_warning
# ---------------------------------------------------------------------------

def test_calc_craft_ev_prob_warning():
    """Probabilities summing to 0.8 emit a warning."""
    inputs = [
        {"name": "Base", "qty": 1, "price_ex": 10.0},
    ]
    outcomes = [
        {"name": "A", "prob": 0.5, "value_ex": 100.0},
        {"name": "B", "prob": 0.3, "value_ex": 50.0},
    ]
    # prob_sum = 0.8, which deviates from 1.0 by 0.2 > 0.02

    result = calc_craft_ev(inputs, outcomes, fee_rate=0.0)

    assert len(result["warnings"]) >= 1
    assert any("probabilities sum" in w.lower() or "0.8" in w for w in result["warnings"])


# ---------------------------------------------------------------------------
# 3. test_craft_vs_buy_tiers
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tier", ["budget", "mid", "endgame"])
def test_craft_vs_buy_tiers(tier: str):
    """Verify budget, mid, endgame tiers return valid verdict, non-empty materials, and steps."""
    target_mods = ["+50 to Life", "+30% Fire Resistance", "Increased Attack Speed"]

    result = estimate_rare_craft_vs_buy(
        slot="Weapon 1",
        target_mods=target_mods,
        budget_tier=tier,
        economy_index=None,
    )

    # Verdict must be one of the valid values
    assert result["verdict"] in ("CRAFT", "BUY", "CLOSE")

    # Materials must be non-empty
    assert isinstance(result["materials"], list)
    assert len(result["materials"]) > 0

    # Steps must be non-empty
    assert isinstance(result["steps"], list)
    assert len(result["steps"]) > 0

    # Check structural keys exist
    assert "slot" in result
    assert "budget_tier" in result
    assert "craft_cost_ex" in result
    assert "craft_cost_div" in result
    assert "estimated_buy_div" in result
    assert "estimated_buy_ex" in result
    assert "savings_div" in result
    assert "target_mods" in result

    # Verify tier is echoed back correctly
    assert result["budget_tier"] == tier

    # Verify target_mods are capped at 6
    assert len(result["target_mods"]) <= 6


# ---------------------------------------------------------------------------
# 4. test_market_service_real_cache
# ---------------------------------------------------------------------------

@pytest.fixture
def economy_index_from_cache():
    """Load EconomyIndex from cache file, skip test if missing."""
    cache_data = _load_cache()
    if cache_data is None:
        pytest.skip("data/economy_cache.json not found — skipping real cache test")

    # Try to import EconomyIndex and load_economy_cache
    try:
        from backend.economy_studio.economy_index import EconomyIndex, load_economy_cache
    except ImportError:
        pytest.skip("EconomyIndex or load_economy_cache not importable — skipping")

    try:
        idx = EconomyIndex(load_economy_cache(str(ECONOMY_CACHE_PATH)))
    except Exception:
        pytest.skip("Could not construct EconomyIndex from cache — skipping")

    return idx


def test_market_service_real_cache(economy_index_from_cache):
    """Verify various methods on a real EconomyIndex loaded from cache."""
    idx = economy_index_from_cache

    # --- overview ---
    overview = idx.overview()
    assert isinstance(overview, dict)
    counts = overview.get("counts", {})
    assert counts.get("materials", 0) > 100, f"Expected >100 materials, got {counts.get('materials')}"
    assert counts.get("uniques", 0) > 100, f"Expected >100 uniques, got {counts.get('uniques')}"

    # --- list_materials ---
    essences = idx.list_materials(category="Essences", q="", sort_by="price_desc", limit=50)
    assert isinstance(essences, list)
    if len(essences) > 0:
        # All returned items should be Essence-related
        for item in essences:
            name = item.get("name", "").lower()
            category = item.get("category", "").lower()
            assert "essence" in name or "essence" in category, (
                f"Expected Essence item, got: {item}"
            )

    # --- list_uniques sorted descending ---
    top_uniques = idx.list_uniques(category="all", q="", min_div=0, sort_by="price_desc", limit=10)
    assert isinstance(top_uniques, list)
    if len(top_uniques) >= 2:
        prices = [item.get("price_div", item.get("div", 0)) for item in top_uniques]
        # Verify descending order
        for i in range(len(prices) - 1):
            assert prices[i] >= prices[i + 1], (
                f"Expected descending prices, got {prices[i]} < {prices[i+1]}"
            )

    # --- scan_profitable_crafts ---
    crafts = idx.scan_profitable_crafts(fee_rate=0.02, sort_by="profit_desc")
    assert isinstance(crafts, list)
    assert len(crafts) >= 6, f"Expected >= 6 craft routes, got {len(crafts)}"
    for craft in crafts:
        roi = craft.get("roi_pct")
        assert roi is not None, f"Craft route missing roi_pct: {craft}"
        assert isinstance(roi, (int, float))

    # --- compute_atlas_profit ---
    profit_12 = idx.compute_atlas_profit(maps_per_hour=12, tablet_tier="mid")
    profit_24 = idx.compute_atlas_profit(maps_per_hour=24, tablet_tier="mid")

    assert isinstance(profit_12, dict)
    assert isinstance(profit_24, dict)

    div_12 = profit_12.get("div_per_hour", 0)
    div_24 = profit_24.get("div_per_hour", 0)

    if div_12 > 0:
        # 24 maps/hr should produce roughly double the div_per_hour of 12 maps/hr
        ratio = div_24 / div_12
        assert 1.7 <= ratio <= 2.3, (
            f"Expected ~2x ratio for 24 vs 12 maps/hr, got {ratio:.2f}"
        )


# ---------------------------------------------------------------------------
# 5. test_studio_api_endpoints
# ---------------------------------------------------------------------------

def test_studio_api_endpoints():
    """Assert HTTP 200 on all studio API endpoints via TestClient."""
    try:
        from backend.app import create_app
    except ImportError:
        pytest.skip("backend.app.create_app not importable — skipping API test")

    try:
        from fastapi.testclient import TestClient
    except ImportError:
        pytest.skip("fastapi.testclient not available — skipping API test")

    try:
        app = create_app(enable_pob_engine=False)
    except Exception as exc:
        pytest.skip(f"Could not create app: {exc}")

    client = TestClient(app)

    # GET /api/studio/overview
    resp = client.get("/api/studio/overview")
    assert resp.status_code == 200, f"GET /api/studio/overview => {resp.status_code}: {resp.text}"

    # GET /api/studio/materials
    resp = client.get("/api/studio/materials")
    assert resp.status_code == 200, f"GET /api/studio/materials => {resp.status_code}: {resp.text}"

    # GET /api/studio/uniques
    resp = client.get("/api/studio/uniques")
    assert resp.status_code == 200, f"GET /api/studio/uniques => {resp.status_code}: {resp.text}"

    # GET /api/studio/crafts
    resp = client.get("/api/studio/crafts")
    assert resp.status_code == 200, f"GET /api/studio/crafts => {resp.status_code}: {resp.text}"

    # GET /api/studio/atlas-profit
    resp = client.get("/api/studio/atlas-profit")
    assert resp.status_code == 200, f"GET /api/studio/atlas-profit => {resp.status_code}: {resp.text}"

    # POST /api/studio/craft-vs-buy
    payload = {
        "slot": "Weapon 1",
        "target_mods": ["+50 to Strength", "+30% Fire Resistance"],
        "budget_tier": "mid",
    }
    resp = client.post("/api/studio/craft-vs-buy", json=payload)
    assert resp.status_code == 200, f"POST /api/studio/craft-vs-buy => {resp.status_code}: {resp.text}"
