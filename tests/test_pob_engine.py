"""Tests for the headless PoB2 LuaJIT calculation engine and delta enrichment."""

from pathlib import Path
import sys

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backend.live_economy import EconomyIndex, load_economy_cache
from backend.optimizer.recommender import recommend_upgrades
from backend.pob_data.compiler import DEFAULT_POB_DIR, load_compiled_data
from backend.pob_engine import PoB2Engine, enrich_with_pob_deltas
from backend.pob_parser import parse_pob_xml

FIXTURES = _ROOT / "tests" / "fixtures"
HAS_POB2 = (Path(DEFAULT_POB_DIR) / "lua51.dll").is_file()


def test_enrich_gracefully_handles_unavailable_engine():
    recs = {"passive_additions": [{"node_id": 1, "score": 10}]}
    out = enrich_with_pob_deltas("<PathOfBuilding2/>", recs, {}, "balanced", None)
    assert out is None
    assert recs["passive_additions"][0]["node_id"] == 1


@pytest.mark.skipif(not HAS_POB2, reason="PoB2 lua51.dll not installed")
def test_real_pob2_engine_filters_false_positives_and_computes_deltas():
    raw_xml = (FIXTURES / "sample_pob2.xml").read_text(encoding="utf-8")
    parsed = parse_pob_xml(raw_xml)
    compiled = load_compiled_data(_ROOT / "data" / "compiled")
    econ = EconomyIndex(load_economy_cache(_ROOT / "data" / "economy_cache.json"))
    recs = recommend_upgrades(parsed, compiled, econ, mode="balanced", max_budget_div=15.0)

    engine = PoB2Engine(DEFAULT_POB_DIR)
    try:
        baseline = enrich_with_pob_deltas(raw_xml, recs, compiled, "balanced", engine)
    finally:
        engine.close()

    assert baseline is not None
    assert baseline["engine"] == "PoB2 LuaJIT"
    assert baseline["dps"] > 50000
    assert baseline["ehp"] > 10000
    assert baseline["es"] > 5000

    # False positives should be filtered out (Sacred Flame -16.4% DPS, Dark Entries 0.0%, Dreamcatcher 0.0%)
    uniq_names = [u["suggested_unique"] for u in recs["item_recommendations"]["unique_upgrades"]]
    assert "Sacred Flame" not in uniq_names
    for u in recs["item_recommendations"]["unique_upgrades"]:
        assert u["pob_verified"] is True
        assert u["dps_pct"] > 0 or u["ehp_pct"] > 0

    add_names = [a["name"] for a in recs["passive_additions"]]
    assert "Dark Entries" not in add_names
    for a in recs["passive_additions"]:
        assert a["pob_verified"] is True
        assert a["dps_pct"] > 0 or a["ehp_pct"] > 0

    anoint_names = [a["name"] for a in recs["anoint_recommendations"]]
    assert "Dreamcatcher" not in anoint_names


@pytest.mark.skipif(not HAS_POB2, reason="PoB2 lua51.dll not installed")
def test_eval_supports_flameblast():
    import base64, json, zlib
    from backend.planner.pob_exporter import generate_full_plan

    cat_path = _ROOT / "data" / "compiled" / "skill_catalog.json"
    if not cat_path.is_file():
        pytest.skip("skill_catalog.json missing")
    catalog = json.loads(cat_path.read_text(encoding="utf-8"))
    compiled = load_compiled_data(_ROOT / "data" / "compiled")
    plan = generate_full_plan("Flameblast", ["Archmage"], catalog, compiled, use_pob_engine=False)
    base_xml = zlib.decompress(base64.urlsafe_b64decode(plan["export_code"])).decode("utf-8")

    engine = PoB2Engine(DEFAULT_POB_DIR)
    try:
        res = engine.eval_supports(base_xml)
    finally:
        engine.close()

    assert res is not None and res.get("ok") is True, res
    assert res["baseline"]["dps"] > 100
    strong = [s for s in res["supports"] if float(s.get("dps_pct") or 0) >= 8.0]
    assert len(strong) >= 5, f"Expected >=5 strong supports (>=8% DPS), top10={res['supports'][:10]}"
