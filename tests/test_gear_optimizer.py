"""Tests for Phase 4A: affix compiler, Trade2 links, live PoB2 gear audit, synthesis & compare."""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import backend.api as api_mod
from backend.optimizer.gear_optimizer import (
    compare_pasted_item,
    normalize_pasted_item,
    run_gear_audit,
    synthesize_slot_targets,
)
from backend.pob_data.affix_compiler import (
    get_legal_mods_for_base,
    load_item_affixes,
    load_trade_stats,
    roll_mod_line,
)
from backend.pob_data.compiler import DEFAULT_POB_DIR
from backend.pob_engine import PoB2Engine
from backend.trade_links import build_trade_url

FIXTURES = _ROOT / "tests" / "fixtures"
HAS_POB2 = (Path(DEFAULT_POB_DIR) / "lua51.dll").is_file()


def test_affix_compiler_and_ordered_weight_rule():
    aff = load_item_affixes(_ROOT / "data" / "compiled" / "item_affixes.json")
    assert len(aff["mods"]) > 1000
    assert len(aff["bases"]) > 1000

    pre, suf = get_legal_mods_for_base(aff, "Amethyst Ring", "Ring 1", max_ilvl=82)
    assert len(pre) > 50 and len(suf) > 50

    # Ensure ordered weightKey exclusion works: synthetic mod blocked by `ring: 0` before `default: 1`
    fake_aff = {
        "bases": {"test ring": {"name": "Test Ring", "type": "Ring", "tags": ["ring", "default"]}},
        "mods": [
            {"id": "blocked", "type": "Prefix", "level": 1, "wk": ["ring", "default"], "wv": [0, 1], "lines": ["+10"]},
            {"id": "allowed", "type": "Suffix", "level": 1, "wk": ["ring", "default"], "wv": [1, 0], "lines": ["+10"]},
        ],
    }
    p2, s2 = get_legal_mods_for_base(fake_aff, "Test Ring", "Ring 1", max_ilvl=82)
    assert p2 == []
    assert [m["id"] for m in s2] == ["allowed"]
    assert roll_mod_line("+(20-30) to maximum Energy Shield", 0.5) == "+25 to maximum Energy Shield"


def test_trade_url_builder_matches_official_ids():
    ts = load_trade_stats(_ROOT / "data" / "compiled" / "trade_stats.json")
    res = build_trade_url(
        league="Conquerors of Wraeclast",
        slot="Ring 1",
        target_mods=[
            {"template": "+(40-50) to maximum Energy Shield", "weight": 6.0},
            {"template": "+(31-35)% to Cold Resistance", "weight": 5.0},
        ],
        trade_stats=ts,
        max_budget_div=10.0,
    )
    assert res["url"].startswith("https://www.pathofexile.com/trade2/search/poe2/Conquerors%20of%20Wraeclast?q=")
    assert len(res["matched_stats"]) == 2
    assert res["category"] == "accessory.ring"


def test_normalize_pasted_item_strips_ingame_headers():
    pasted = """Item Class: Rings
Rarity: Rare
Pain Spiral
Amethyst Ring
--------
Requirements:
Level: 65
--------
Item Level: 81
--------
+23% to Chaos Resistance (implicit)
--------
+48 to maximum Energy Shield
+38% to Cold Resistance
+22 to Intelligence
"""
    norm = normalize_pasted_item(pasted)
    assert "Item Class:" not in norm
    assert "--------" not in norm
    assert "+23% to Chaos Resistance" in norm
    assert "+48 to maximum Energy Shield" in norm


@pytest.mark.skipif(not HAS_POB2, reason="PoB2 lua51.dll not installed")
def test_live_pob2_gear_audit_synthesize_and_compare():
    raw_xml = (FIXTURES / "sample_pob2.xml").read_text(encoding="utf-8")
    aff = load_item_affixes(_ROOT / "data" / "compiled" / "item_affixes.json")
    ts = load_trade_stats(_ROOT / "data" / "compiled" / "trade_stats.json")
    eng = PoB2Engine(DEFAULT_POB_DIR)
    try:
        audit = run_gear_audit(raw_xml, eng, mode="balanced")
        assert audit["baseline"]["dps"] > 50000
        assert len(audit["stat_weights"]) >= 15
        assert len(audit["slot_audits"]) >= 8
        assert "Ring 1" in audit["slot_audits"]
        # Real PoB2 DNA: +1 Fire Spell > +1 Chaos Spell on Flameblast/Blackflame
        assert audit["stat_weights"]["fire_lvl"]["dps_pct"] > audit["stat_weights"]["chaos_lvl"]["dps_pct"]

        syn = synthesize_slot_targets(
            raw_xml=raw_xml,
            slot="Ring 1",
            affix_data=aff,
            trade_stats=ts,
            engine=eng,
            mode="balanced",
            max_budget_div=15.0,
            league="Conquerors of Wraeclast",
        )
        assert len(syn["targets"]) == 3
        for t in syn["targets"]:
            assert t["delta"] is not None
            assert t["trade_url"].startswith("https://www.pathofexile.com/trade2/search/poe2/")
            assert len(t["prefixes"]) >= 1

        pasted = """Item Class: Rings
Rarity: Rare
Test Band
Amethyst Ring
--------
+23% to Chaos Resistance (implicit)
--------
+55 to maximum Energy Shield
+42% to Cold Resistance
+35% to Fire Resistance
+28 to Intelligence
"""
        cmp_res = compare_pasted_item(raw_xml, "Ring 1", pasted, eng)
        assert "dps_pct" in cmp_res["delta"]
        assert "ehp_pct" in cmp_res["delta"]
        assert isinstance(cmp_res["warnings"], list)
    finally:
        eng.close()


@pytest.mark.skipif(not HAS_POB2, reason="PoB2 lua51.dll not installed")
def test_gear_api_endpoints_end_to_end():
    app = api_mod.create_app(
        compiled_dir=_ROOT / "data" / "compiled",
        economy_cache_path=_ROOT / "data" / "economy_cache.json",
    )
    client = TestClient(app)
    code = (FIXTURES / "sample_pob2_code.txt").read_text(encoding="utf-8")

    r_bases = client.get("/api/gear/bases/Ring 1")
    assert r_bases.status_code == 200
    assert len(r_bases.json()["bases"]) > 5

    r_aud = client.post("/api/gear/audit", json={"build_input": code, "mode": "balanced"})
    assert r_aud.status_code == 200
    assert r_aud.json()["ranked_slots"]

    r_syn = client.post("/api/gear/synthesize", json={"build_input": code, "slot": "Helmet", "mode": "balanced"})
    assert r_syn.status_code == 200
    assert len(r_syn.json()["targets"]) == 3

    r_cmp = client.post(
        "/api/gear/compare",
        json={
            "build_input": code,
            "slot": "Ring 1",
            "item_text": "Rarity: RARE\nQuick Ring\nRuby Ring\n+30% to Cold Resistance\n+50 to maximum Energy Shield",
        },
    )
    assert r_cmp.status_code == 200
    assert "ehp_pct" in r_cmp.json()["delta"]
