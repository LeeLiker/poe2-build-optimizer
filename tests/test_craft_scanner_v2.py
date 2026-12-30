"""Tests for Craft Scanner v2 (liquidity, div/hr, Alva limits, batch risk, custom recipes, watchlist)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).resolve().parent.parent

from backend.economy_studio.custom_crafts import CustomCraftsStore
from backend.economy_studio.market_service import scan_profitable_crafts
from backend.live_economy import EconomyIndex, load_economy_cache


@pytest.fixture(scope="session")
def economy_index():
    path = ROOT / "data" / "economy_cache.json"
    if not path.exists():
        pytest.skip("Economy cache missing")
    return EconomyIndex(load_economy_cache(str(path)))


def test_craft_scanner_v2_liquidity_limits_and_div_hr(economy_index):
    routes = scan_profitable_crafts(economy_index, fee_rate=0.02, batch_size=10)
    by_id = {r["id"]: r for r in routes}
    assert "breach_splinter_to_stone" in by_id
    assert "delirium_chain_9to1_best" in by_id
    assert "rune_reforge_3to1_2" in by_id

    for r in routes:
        assert r["liquidity_tier"] in ("High", "Medium", "Thin")
        assert r["crafts_per_hour"] > 0
        assert "div_per_hour" in r
        assert r["max_buy_ex"] >= 0.0
        assert r["min_sell_ex"] >= 0.0
        assert r["batch_runs"] == 10
        assert r["batch_minutes"] > 0

    # Deterministic route has 0% zero-hit risk; high-risk Vaal gem has > 0%
    assert by_id["breach_splinter_to_stone"]["zero_hit_risk_pct"] == 0.0
    if "uncut_gem20_vaal_gamble" in by_id:
        assert by_id["uncut_gem20_vaal_gamble"]["zero_hit_risk_pct"] > 0.0


def test_spread_rate_and_budget_batching(economy_index):
    r0 = {r["id"]: r for r in scan_profitable_crafts(economy_index, fee_rate=0.02, spread_rate=0.0)}
    r1 = {r["id"]: r for r in scan_profitable_crafts(economy_index, fee_rate=0.02, spread_rate=0.04)}
    assert r1["breach_splinter_to_stone"]["net_profit_ex"] < r0["breach_splinter_to_stone"]["net_profit_ex"]
    assert r1["breach_splinter_to_stone"]["max_buy_ex"] < r0["breach_splinter_to_stone"]["max_buy_ex"]

    rb = {r["id"]: r for r in scan_profitable_crafts(economy_index, budget_div=5.0)}
    assert rb["breach_splinter_to_stone"]["batch_runs"] >= 1
    assert rb["breach_splinter_to_stone"]["batch_cost_div"] <= 5.5

    sorted_dph = scan_profitable_crafts(economy_index, sort_by="div_hr_desc")
    assert sorted_dph[0]["div_per_hour"] >= sorted_dph[-1]["div_per_hour"]


def test_custom_crafts_store_and_watchlist(tmp_path, economy_index):
    store = CustomCraftsStore(path=tmp_path / "cc.json")
    rec = store.add_recipe(
        name="My Breach Flip",
        category="Breach",
        inputs=[{"name": "Breach Splinter", "qty": 300, "price_ex": 0.5}],
        outcomes=[{"name": "Breachstone", "prob": 100, "value_ex": 420.0}],
        cycle_sec=10.0,
        notes="Buy bulk splinters",
    )
    assert rec["outcomes"][0]["prob"] == 1.0
    assert len(store.list_recipes()) == 1

    wl_res = store.toggle_watch(rec["id"], min_roi_pct=5.0, watch=True)
    assert wl_res["watched"] is True

    routes = scan_profitable_crafts(
        economy_index,
        custom_recipes=store.list_recipes(),
        watchlist=store.get_watchlist(),
    )
    by_id = {r["id"]: r for r in routes}
    assert rec["id"] in by_id
    assert by_id[rec["id"]]["is_custom"] is True
    assert by_id[rec["id"]]["watched"] is True
    # Repriced live (Breach Splinter ~0.82 ex, NOT stale 0.5!)
    assert by_id[rec["id"]]["total_cost_ex"] > 180.0

    alerts = store.evaluate_alerts(routes)
    assert any(a["id"] == rec["id"] for a in alerts)

    assert store.delete_recipe(rec["id"]) is True
    assert store.list_recipes() == []


def test_craft_scanner_v2_api_endpoints():
    from backend.api import create_app

    app = create_app(enable_pob_engine=False)
    client = TestClient(app)

    r_list = client.get("/api/studio/crafts?batch_size=10&sort_by=div_hr_desc&spread_rate=0.01")
    assert r_list.status_code == 200
    body = r_list.json()
    assert "items" in body and "alerts" in body and "watchlist" in body
    assert len(body["items"]) >= 10
    assert body["items"][0]["batch_runs"] == 10

    r_create = client.post("/api/studio/crafts/custom", json={
        "name": "API Test Flip",
        "category": "Custom",
        "inputs": [{"name": "Exalted Orb", "qty": 10, "price_ex": 1.0}],
        "outcomes": [{"name": "Result", "prob": 1.0, "value_ex": 25.0}],
        "cycle_sec": 12.0,
    })
    assert r_create.status_code == 200
    rid = r_create.json()["recipe"]["id"]

    r_watch = client.post("/api/studio/crafts/watchlist", json={
        "route_id": rid,
        "min_roi_pct": 10.0,
        "watch": True,
    })
    assert r_watch.status_code == 200
    assert r_watch.json()["watched"] is True

    r_del = client.delete(f"/api/studio/crafts/custom/{rid}")
    assert r_del.status_code == 200
    assert r_del.json()["deleted"] is True


def test_craft_scanner_v3_one_essence_rule_and_honest_risk(economy_index):
    """Every non-reforge craft obeys PoE 2 v1.0 max-1-Essence rule & reports honest probabilistic risk."""
    routes = scan_profitable_crafts(economy_index, fee_rate=0.02, batch_size=10)
    assert len(routes) >= 15
    for r in routes:
        rid = r["id"]
        if "reforge" not in rid and "reroll" not in rid:
            ess = {
                str(i.get("name") or "").strip().lower()
                for i in (r.get("inputs") or [])
                if "essence of " in str(i.get("name") or "").lower()
            }
            assert len(ess) <= 1, f"Route {rid} violates PoE 2 1.0 1-Essence rule: {ess}"
        outcomes = r.get("outcomes") or []
        max_p = max((float(o.get("prob") or 0.0) for o in outcomes), default=1.0)
        if max_p < 0.99:
            assert float(r.get("expected_attempts") or 0.0) > 1.0, f"{rid} missing expected_attempts"
            zhr = float(r.get("zero_hit_risk_pct") or 0.0)
            assert 0.0 < zhr < 100.0, f"{rid} has dishonest zero_hit_risk_pct={zhr}"
        assert -100.0 <= float(r["roi_pct"]) <= 250.0, f"{rid} ROI out of bounds: {r['roi_pct']}%"
