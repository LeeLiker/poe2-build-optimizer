"""Comprehensive tests for Atlas Profit v2 (completion rate, budget fit, hybrid towers, live session)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
import pytest

ROOT = Path(__file__).resolve().parent.parent

from backend.economy_studio.atlas_session import AtlasFarmSession, compute_hybrid_atlas_plan
from backend.economy_studio.market_service import compute_atlas_profit
from backend.live_economy import EconomyIndex, compute_meta_shifts, load_economy_cache


@pytest.fixture(scope="session")
def economy_index():
    path = ROOT / "data" / "economy_cache.json"
    if not path.exists():
        pytest.skip("Economy cache missing")
    return EconomyIndex(load_economy_cache(str(path)))


def test_completion_rate_penalizes_trials_more_than_maps(economy_index):
    base = compute_atlas_profit(economy_index, maps_per_hour=12.0, tablet_tier="mid", completion_rate_pct=100.0)
    pen = compute_atlas_profit(economy_index, maps_per_hour=12.0, tablet_tier="mid", completion_rate_pct=80.0)

    b_map = {s["id"]: s for s in base["strategies"]}
    p_map = {s["id"]: s for s in pen["strategies"]}

    # Costs stay 100% unchanged
    assert p_map["trial_of_chaos"]["cost_per_map_ex"] == b_map["trial_of_chaos"]["cost_per_map_ex"]
    assert p_map["breach_juicing"]["cost_per_map_ex"] == b_map["breach_juicing"]["cost_per_map_ex"]

    # Trial gross drops 20%, Map gross drops 9% (20% * 0.45)
    trial_drop_ratio = p_map["trial_of_chaos"]["gross_per_map_ex"] / b_map["trial_of_chaos"]["gross_per_map_ex"]
    map_drop_ratio = p_map["breach_juicing"]["gross_per_map_ex"] / b_map["breach_juicing"]["gross_per_map_ex"]
    assert trial_drop_ratio == pytest.approx(0.80, abs=0.01)
    assert map_drop_ratio == pytest.approx(0.91, abs=0.01)
    assert trial_drop_ratio < map_drop_ratio


def test_budget_fit_jackpot_and_metadata(economy_index):
    res = compute_atlas_profit(
        economy_index,
        maps_per_hour=12.0,
        tablet_tier="mid",
        starting_budget_div=2.0,
        live_status={"class_name": "Sorceress", "deaths": 3, "level": 80, "live_maps_per_hour": 14.2, "maps_completed": 5},
    )
    by_id = {s["id"]: s for s in res["strategies"]}
    assert by_id["ritual_omens"]["budget_fit"] in ("High Dry-Streak Risk", "Tight Bankroll")
    assert by_id["ritual_omens"]["jackpot_share_pct"] >= 30.0
    assert by_id["breach_juicing"]["profit_in_10_runs_pct"] > by_id["ritual_omens"]["profit_in_10_runs_pct"]
    assert by_id["breach_juicing"]["build_fit"] == "Best Match"
    assert by_id["trial_of_chaos"]["build_fit"] == "High Death Risk"
    for s in res["strategies"]:
        assert len(s["atlas_tree_order"]) >= 3
        assert len(s["avoid_waystone_mods"]) >= 2
        assert s["craft_synergy"]["target_tab"] in ("crafts", "coach")
    assert res["live_pace"]["available"] is True
    assert isinstance(res["meta_shifts"], list)


def test_hybrid_atlas_plan_scales_with_towers(economy_index):
    p1 = compute_hybrid_atlas_plan(economy_index, ["breach", "delirium"], tower_overlaps=1, maps_per_hour=12.0)
    p3 = compute_hybrid_atlas_plan(economy_index, ["breach", "delirium"], tower_overlaps=3, maps_per_hour=12.0)
    assert p3["overlap_mult"] > p1["overlap_mult"]
    assert p3["gross_per_map_ex"] > p1["gross_per_map_ex"]
    assert p3["div_per_hour"] > p1["div_per_hour"]
    assert len(p3["atlas_tree_order"]) >= 3
    assert len(p3["avoid_waystone_mods"]) >= 2


def test_atlas_farm_session_lifecycle(tmp_path):
    sess = AtlasFarmSession(path=tmp_path / "sess.json")
    s0 = sess.start_session("breach_juicing", "Breach Density", 8.5, live_status={"maps_completed": 10, "deaths": 1})
    assert s0["active"] is True
    assert s0["maps_run"] == 0

    sess.log_drop("Divine Orb", 1, 360.0)
    sess.log_drop("Breachstone", 1, 340.0)
    sess.log_map(2)
    s1 = sess.get_summary(live_status={"maps_completed": 12, "deaths": 2}, ex_per_div=360.0)
    assert s1["maps_run"] == 4
    assert s1["deaths_in_session"] == 1
    assert s1["gross_logged_ex"] == pytest.approx(700.0)
    assert len(s1["quick_drop_presets"]) >= 3

    sess.stop_session()
    s2 = sess.get_summary(ex_per_div=360.0)
    assert s2["active"] is False


def test_atlas_v2_api_endpoints(tmp_path):
    from backend.api import create_app

    app = create_app(enable_pob_engine=False)
    client = TestClient(app)

    r_prof = client.get("/api/studio/atlas-profit?completion_rate=85&budget_div=5")
    assert r_prof.status_code == 200
    assert r_prof.json()["completion_rate_pct"] == 85.0

    r_hyb = client.post("/api/studio/atlas-profit/hybrid", json={
        "mechanics": ["breach", "ritual"],
        "tower_overlaps": 2,
        "maps_per_hour": 12.0,
        "completion_rate": 95.0,
    })
    assert r_hyb.status_code == 200
    assert r_hyb.json()["tower_overlaps"] == 2

    # Session lifecycle using isolated session path
    app.state = getattr(app, "state", None)
    r_start = client.post("/api/studio/atlas-session/start", json={
        "strategy_id": "breach_juicing",
        "strategy_name": "Breach Test",
        "expected_div_hr": 7.5,
    })
    assert r_start.status_code == 200
    assert r_start.json()["active"] is True

    r_drop = client.post("/api/studio/atlas-session/drop", json={"name": "Divine Orb", "qty": 1})
    assert r_drop.status_code == 200
    assert r_drop.json()["gross_logged_ex"] > 0

    r_map = client.post("/api/studio/atlas-session/map", json={"count": 1})
    assert r_map.status_code == 200
    assert r_map.json()["maps_run"] >= 1

    r_stop = client.post("/api/studio/atlas-session/stop")
    assert r_stop.status_code == 200
    assert r_stop.json()["active"] is False
