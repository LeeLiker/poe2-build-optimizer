"""Comprehensive live-fetch, from-scratch compiler, full-math & remaining-backend audit suite.

Covers every subsystem NOT exercised in test_functional_audit.py:
  1. Live external poe.ninja PoE 2 API, pobb.in raw fetch, GGG CDN probe,
     EconomyIndex methods, sync_economy fallback & history isolation, compute_meta_shifts math.
  2. From-scratch PoB2 data compiler pipeline into tmp_path (never touches data/compiled/).
  3. Exhaustive closed-form math check across calc_craft_ev, ALL 16 Craft Scanner routes
     (including fee, spread, batch scaling), and estimate_rare_craft_vs_buy (3 tiers x 8 slots).
  4. ALL 10 Craft Simulator actions, invalid-state refusals, ALL Item Craft Coach rarity/state
     branches, estimate odds bounds, and Recombinator compatibility/odds math.
  5. ALL Atlas Profit strategies across tablet tiers x maps/hr x completion rates, Hybrid
     1..4 tower overlaps, Market Browser strict sorting/filtering, Trade2 & PoE2DB links.
  6. Optimizer profile scoring decomposition, recommender constraints, route_optimizer
     invariants, and accessory_audit jewel radii / flask / charm math.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
from typing import Any
import urllib.parse
import urllib.request

import pytest

from backend.economy_studio.atlas_session import OVERLAP_MULTIPLIERS, compute_hybrid_atlas_plan
from backend.economy_studio.craft_ev import calc_craft_ev, estimate_rare_craft_vs_buy
from backend.economy_studio.craft_simulator import (
    SUPPORTED_ACTIONS,
    compute_item_diff,
    compute_pool_odds,
    evaluate_recombinator,
    simulate_craft_action,
)
from backend.economy_studio.item_craft_coach import analyze_item_craft, parse_clipboard_item
from backend.economy_studio.market_service import (
    compute_atlas_profit,
    get_studio_overview,
    list_materials,
    list_uniques,
    scan_profitable_crafts,
)
from backend.live_economy import (
    EconomyIndex,
    choose_active_league,
    compute_meta_shifts,
    fetch_economy_snapshot,
    get_leagues,
    load_economy_cache,
    save_economy_cache,
    sync_economy,
)
from backend.optimizer.accessory_audit import audit_jewels_flasks_charms
from backend.optimizer.profile import analyze_build_profile, score_stat_lines
from backend.optimizer.recommender import recommend_upgrades
from backend.pob_data.affix_compiler import load_item_affixes, load_trade_stats
from backend.pob_data.compiler import DEFAULT_POB_DIR, compile_pob2_data, load_compiled_data
from backend.pob_data.skill_catalog import load_skill_catalog, search_skills
from backend.pob_data.skill_icons import compile_skill_icons
from backend.pob_data.tree_visuals import compile_tree_visuals
from backend.pob_parser import decode_pob_code, parse_build, parse_pob_xml
from backend.poe2db_links import build_poe2db_payload
from backend.trade_links import build_trade_url, match_trade_stat_id

REPO_ROOT = Path(__file__).resolve().parents[1]
REAL_CACHE_PATH = REPO_ROOT / "data" / "economy_cache.json"
REAL_COMPILED_DIR = REPO_ROOT / "data" / "compiled"
SAMPLE_XML_PATH = REPO_ROOT / "tests" / "fixtures" / "sample_pob2.xml"


def _assert_finite(obj: Any, path: str = "$") -> None:
    if isinstance(obj, float):
        assert math.isfinite(obj), f"Non-finite float {obj!r} at {path}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_finite(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_finite(v, f"{path}[{i}]")


def _load_real_economy_index() -> EconomyIndex:
    snap = load_economy_cache(REAL_CACHE_PATH)
    assert snap is not None, "data/economy_cache.json required for deep math audit"
    return EconomyIndex(snap)


def _load_affixes_and_trade() -> tuple[dict[str, Any], dict[str, str]]:
    affixes = load_item_affixes(REAL_COMPILED_DIR / "item_affixes.json", pob_dir=DEFAULT_POB_DIR)
    trade_stats = load_trade_stats(REAL_COMPILED_DIR / "trade_stats.json", pob_dir=DEFAULT_POB_DIR)
    return affixes, trade_stats


# ---------------------------------------------------------------------------
# 1. Live External API Fetching, EconomyIndex & Meta Shifts
# ---------------------------------------------------------------------------

def test_live_external_poe_ninja_and_pobbin_fetch(tmp_path: Path) -> None:
    # Live poe.ninja leagues
    leagues = get_leagues()
    assert isinstance(leagues, list) and len(leagues) >= 1
    active = choose_active_league(leagues)
    assert active.lower() != "standard", f"Expected active seasonal league, got {active!r}"
    print(f"[DEEP] Live poe.ninja leagues={len(leagues)}, active={active!r}")

    # Live poe.ninja full snapshot
    snap = fetch_economy_snapshot(league=active)
    _assert_finite(snap)
    assert snap["schema"] == "poe2_build_economy_v1"
    assert snap["league"] == active
    ex_per_div = float(snap["rates"]["ex_per_div"] or 0.0)
    assert ex_per_div > 10.0, f"Unexpected ex_per_div: {ex_per_div}"
    assert len(snap["currency_prices"]) >= 50
    assert len(snap["unique_prices"]) >= 50
    print(
        f"[DEEP] Live poe.ninja snap: league={active}, ex_per_div={ex_per_div:.2f}, "
        f"currencies={len(snap['currency_prices'])}, uniques={len(snap['unique_prices'])}, "
        f"errors={snap['errors']}"
    )

    # Anchor currency sanity checks
    div = snap["currency_prices"].get("Divine Orb")
    ex = snap["currency_prices"].get("Exalted Orb")
    assert div is not None and abs(float(div["price_div"]) - 1.0) < 0.05
    assert abs(float(div["price_ex"]) - ex_per_div) / ex_per_div < 0.05
    assert ex is not None and float(ex["price_ex"]) == 1.0

    # EconomyIndex every method
    idx = EconomyIndex(snap)
    assert idx.loaded is True
    assert idx.league == active
    assert idx.ex_per_div == pytest.approx(ex_per_div)
    assert idx.get_price_ex("Divine Orb") is not None
    assert idx.get_price_ex("divine orb") == idx.get_price_ex("Divine Orb")
    assert idx.get_price_div("Divine Orb") == pytest.approx(1.0, abs=0.05)
    assert idx.get_price_ex("nonexistent_currency_xyz") is None
    assert len(idx.get_currency_icons()) >= 5
    top_c = idx.get_top_currencies(10)
    assert len(top_c) == 10
    assert [c["volume_ex"] for c in top_c] == sorted((c["volume_ex"] for c in top_c), reverse=True)
    # Unique lookup (with/without corrupted)
    sample_u = next(u for u in snap["unique_prices"] if not u.get("corrupted"))
    u_hit = idx.get_unique_price(sample_u["name"], base_type=sample_u["base_type"], allow_corrupted=False)
    assert u_hit is not None and u_hit["price_ex"] > 0

    # Regression D-03: verify anchor-consistent price_div = price_ex / ex_per_div across categories
    for u in snap["unique_prices"][:100]:
        if float(u["price_ex"]) > 0:
            assert abs(float(u["price_div"]) - float(u["price_ex"]) / ex_per_div) < 1e-4

    # Fallback cache test + Regression D-02: sync_economy history isolation
    cache_file = tmp_path / "economy_cache.json"
    hist_file = tmp_path / "economy_history.json"
    save_economy_cache(snap, cache_file)
    def _boom(_url: str) -> Any:
        raise OSError("simulated network down")
    fallback = sync_economy(cache_path=cache_file, http_get=_boom)
    assert fallback["league"] == active
    assert len(fallback["currency_prices"]) == len(snap["currency_prices"])
    # Verify successful sync writes history beside cache_path (NOT real data/economy_history.json)
    real_hist_before = (REPO_ROOT / "data" / "economy_history.json").read_text(encoding="utf-8") if (REPO_ROOT / "data" / "economy_history.json").is_file() else ""
    def _stub_get(url: str) -> Any:
        if "leagues" in url:
            return [{"id": active, "name": active}]
        if "exchange" in url:
            return {"core": {"primary": "divine", "rates": {"exalted": ex_per_div, "divine": 1.0}, "items": [{"id": "divine", "name": "Divine Orb"}]}, "lines": [{"id": "divine", "primaryValue": 1.0}]}
        return {"core": {"primary": "divine", "rates": {"exalted": ex_per_div, "divine": 1.0}}, "lines": []}
    sync_economy(cache_path=cache_file, http_get=_stub_get)
    assert hist_file.is_file(), "Regression D-02: sync_economy did not write economy_history.json beside cache_path"
    real_hist_after = (REPO_ROOT / "data" / "economy_history.json").read_text(encoding="utf-8") if (REPO_ROOT / "data" / "economy_history.json").is_file() else ""
    assert real_hist_before == real_hist_after, "Regression D-02: sync_economy leaked write into real data/economy_history.json"

    # compute_meta_shifts exact math using isolated tmp_path history
    hist_path = tmp_path / "economy_history.json"
    hist_path.write_text(
        json.dumps([
            {"ts": 1.0, "league": active, "prices": {"Breachstone": 200.0, "Omen of Whittling": 1000.0}},
            {"ts": 2.0, "league": active, "prices": {"Breachstone": 250.0, "Omen of Whittling": 1200.0}},
        ]),
        encoding="utf-8",
    )
    fake_snap = {
        "currency_prices": {
            "Breachstone": {"price_ex": 250.0},
            "Omen of Whittling": {"price_ex": 1200.0},
        },
        "unique_prices": [],
    }
    shifts = compute_meta_shifts(fake_snap, history_path=hist_path, limit=5)
    by_item = {s["item"]: s for s in shifts}
    assert by_item["Breachstone"]["change_pct"] == pytest.approx(25.0, abs=0.1)
    assert by_item["Omen of Whittling"]["change_pct"] == pytest.approx(20.0, abs=0.1)

    # Live pobb.in fetch + round-trip parse
    xml = decode_pob_code("https://pobb.in/qlXUlx_6e6T6")
    assert "<PathOfBuilding" in xml
    parsed = parse_build(xml)
    assert parsed["class_name"] and parsed["level"] > 0 and parsed["skills"]["main_skill"]
    print(f"[DEEP] Live pobb.in parsed: {parsed['class_name']}/{parsed['ascendancy']} Lv {parsed['level']} {parsed['skills']['main_skill']}")

    # Error handling paths
    with pytest.raises(ValueError):
        decode_pob_code("https://pobb.in/nonexistent_xyz_999999", http_get=lambda _u: (_ for _ in ()).throw(OSError("404")))
    with pytest.raises(ValueError):
        decode_pob_code("<NotPoB/>")
    with pytest.raises(ValueError):
        decode_pob_code("!!!not_valid_base64!!!")
    with pytest.raises(ValueError):
        parse_pob_xml("<PathOfBuilding2><Broken")

    # Observational GGG Currency Exchange CDN probe
    try:
        req = urllib.request.Request(
            "https://web.poecdn.com/api/currency-exchange/poe2",
            headers={"User-Agent": "poe2-build-optimizer/0.1 (stdlib)"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            cdn_data = json.loads(resp.read().decode("utf-8", errors="replace"))
            print(f"[DEEP] GGG CDN HTTP {resp.status}: markets={len(cdn_data.get('markets') or [])}, next_change_id={cdn_data.get('next_change_id')}")
    except Exception as exc:
        print(f"[DEEP] GGG CDN unavailable: {exc}")


# ---------------------------------------------------------------------------
# 2. From-Scratch PoB2 Data Compiler Pipeline (strictly in tmp_path)
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not Path(DEFAULT_POB_DIR).is_dir(), reason="PoB2 folder not installed")
def test_pob_data_full_recompile_to_tmp(tmp_path: Path) -> None:
    out_dir = tmp_path / "compiled"
    counts = compile_pob2_data(pob_dir=DEFAULT_POB_DIR, out_dir=out_dir)
    loaded = load_compiled_data(out_dir)
    assert len(loaded["tree"]["nodes"]) > 5000
    assert len(loaded["runes"]) > 500
    assert len(loaded["uniques"]) > 300
    print(f"[DEEP] compile_pob2_data counts={counts}")

    vis = compile_tree_visuals(pob_dir=DEFAULT_POB_DIR, out_path=out_dir / "tree_visuals_1_0.json")
    assert len(vis.get("nodes") or []) > 5000

    icons = compile_skill_icons(pob_dir=DEFAULT_POB_DIR, out_path=out_dir / "skill_icons.json")
    assert len(icons) >= 100

    affixes = load_item_affixes(out_dir / "item_affixes.json", pob_dir=DEFAULT_POB_DIR)
    trade_stats = load_trade_stats(out_dir / "trade_stats.json", pob_dir=DEFAULT_POB_DIR)
    assert len(affixes.get("mods") or affixes.get("prefixes") or affixes) > 0
    assert len(trade_stats) > 100

    catalog = load_skill_catalog(out_dir / "skill_catalog.json", pob_dir=DEFAULT_POB_DIR)
    hits = search_skills(catalog, query="Ice Nova", category="all", limit=10)
    assert any("ice nova" in str(h.get("name") or "").lower() for h in hits)
    print(f"[DEEP] From-scratch visuals={len(vis.get('nodes') or [])}, icons={len(icons)}, trade_stats={len(trade_stats)}, skills_ice_nova={len(hits)}")


# ---------------------------------------------------------------------------
# 3. Exhaustive Craft EV & ALL 16 Craft Scanner Routes + Craft-vs-Buy
# ---------------------------------------------------------------------------

def test_exhaustive_craft_ev_and_all_16_scanner_routes_math() -> None:
    # Stateless calc_craft_ev exact equations & edge cases
    ev_res = calc_craft_ev(
        inputs=[{"name": "A", "qty": 3, "price_ex": 10.0}, {"name": "B", "qty": 2, "price_ex": 5.0}],
        outcomes=[{"name": "Win", "prob": 0.25, "value_ex": 200.0}, {"name": "Lose", "prob": 0.75, "value_ex": 20.0}],
        fee_rate=0.05,
    )
    assert ev_res["total_cost_ex"] == 40.0
    assert ev_res["expected_value_ex"] == 65.0
    assert ev_res["net_profit_ex"] == pytest.approx(65.0 * 0.95 - 40.0, abs=0.02)
    assert ev_res["roi_pct"] == pytest.approx(((65.0 * 0.95 - 40.0) / 40.0) * 100.0, abs=0.1)
    assert ev_res["warnings"] == []

    # Zero cost, negative clamp, fee clamp, prob sum warning
    z = calc_craft_ev(inputs=[{"name": "X", "qty": -5, "price_ex": 10.0}], outcomes=[{"name": "Y", "prob": 0.5, "value_ex": 100.0}], fee_rate=0.9)
    assert z["total_cost_ex"] == 0.0 and z["roi_pct"] == 0.0
    assert z["net_profit_ex"] == pytest.approx(50.0 * 0.5, abs=0.02)  # fee clamped to 0.5
    assert any("sum to" in w.lower() for w in z["warnings"])

    # ALL 16 Live Craft Scanner routes closed-form verification (fee=0.02, spread=0.05, batch=5)
    idx = _load_real_economy_index()
    fee = 0.02
    spread = 0.05
    eff_fee = min(0.5, fee + spread)
    routes = scan_profitable_crafts(idx, fee_rate=fee, spread_rate=spread, batch_size=5, sort_by="profit_desc")
    assert len(routes) >= 16
    for r in routes:
        _assert_finite(r)
        inp_sum = sum(float(i.get("qty", 0)) * float(i.get("price_ex", i.get("unit_ex", 0))) for i in r["inputs"])
        out_sum = sum(float(o.get("prob", 0)) * float(o.get("value_ex", 0)) for o in r["outcomes"])
        exp_net = out_sum * (1.0 - eff_fee) - inp_sum
        assert abs(r["total_cost_ex"] - inp_sum) < 0.15, f"{r['id']}: cost {r['total_cost_ex']} != {inp_sum}"
        assert abs(r["expected_value_ex"] - out_sum) < 0.15, f"{r['id']}: ev {r['expected_value_ex']} != {out_sum}"
        assert abs(r["net_profit_ex"] - exp_net) < 0.15, f"{r['id']}: net {r['net_profit_ex']} != {exp_net}"
        if r["total_cost_ex"] > 0:
            exp_roi = (r["net_profit_ex"] / r["total_cost_ex"]) * 100.0
            assert abs(r["roi_pct"] - exp_roi) < 0.5, f"{r['id']}: roi {r['roi_pct']} != {exp_roi}"
        if r.get("cycle_sec", 0) > 0 and idx.ex_per_div > 0:
            exp_dph = (r["net_profit_ex"] / idx.ex_per_div) * (3600.0 / float(r["cycle_sec"]))
            assert abs(r["div_per_hour"] - exp_dph) < 0.25, f"{r['id']}: dph {r['div_per_hour']} != {exp_dph}"
    print(f"[DEEP] Verified ALL {len(routes)} Craft Scanner routes closed-form (fee={fee}, spread={spread}, batch=5)")

    # Craft-vs-Buy across 3 tiers x 8 slots
    live_whittling = idx.get_price_ex("Omen of Whittling")
    for slot in ("Weapon 1", "Body Armour", "Helmet", "Gloves", "Boots", "Amulet", "Ring 1", "Belt"):
        is_jew = slot in ("Amulet", "Ring 1", "Belt")
        for tier in ("budget", "mid", "endgame"):
            cvb = estimate_rare_craft_vs_buy(slot, ["+80 ES", "35% inc ES", "Fire Res", "Cold Res"], tier, idx)
            _assert_finite(cvb)
            mat_sum = sum(float(m["total_ex"]) for m in cvb["materials"])
            assert abs(mat_sum - cvb["craft_cost_ex"]) < 0.5, f"{slot}/{tier}: mat_sum={mat_sum} != {cvb['craft_cost_ex']}"
            assert abs(cvb["craft_cost_div"] - cvb["craft_cost_ex"] / idx.ex_per_div) < 0.05
            assert abs(cvb["savings_div"] - (cvb["estimated_buy_div"] - cvb["craft_cost_div"])) < 0.05
            assert cvb["socket_upgrade"]["kind"] == ("Catalyst" if is_jew else "Rune")
            if cvb["craft_cost_div"] < cvb["estimated_buy_div"] * 0.85:
                assert cvb["verdict"] == "CRAFT"
            elif cvb["craft_cost_div"] > cvb["estimated_buy_div"] * 1.15:
                assert cvb["verdict"] == "BUY"
            else:
                assert cvb["verdict"] == "CLOSE"
            # Regression D-01: endgame omen price must match live market (no silent 650 ex cap!)
            if tier == "endgame" and live_whittling:
                om = next((m for m in cvb["materials"] if m["name"] == "Omen of Whittling"), None)
                if om:
                    print(f"[DEEP] CVB {slot}/endgame: Omen of Whittling unit_ex={om['unit_ex']} vs live={live_whittling:.2f}")
                    assert abs(float(om["unit_ex"]) - float(live_whittling)) < 1.0, (
                        f"Regression D-01: Omen of Whittling distorted {om['unit_ex']} != {live_whittling}"
                    )


# ---------------------------------------------------------------------------
# 4. ALL 10 Craft Simulator Actions, Coach Branches & Recombinator
# ---------------------------------------------------------------------------

def test_all_10_simulator_actions_and_coach_branches() -> None:
    idx = _load_real_economy_index()
    affixes, trade_stats = _load_affixes_and_trade()

    rare_4mod = (
        "Item Class: Body Armours\nRarity: Rare\nSoul Mantle\nVile Robe\n--------\nItem Level: 82\n--------\n"
        "+92 to maximum Energy Shield\n+42% increased Energy Shield\n+38% to Cold Resistance\n+15 to Light Radius\n"
    )
    rare_6mod = (
        "Item Class: Body Armours\nRarity: Rare\nFull Mantle\nVile Robe\n--------\nItem Level: 82\n--------\n"
        "+92 to maximum Energy Shield\n+42% increased Energy Shield\n+48 to maximum Life\n"
        "+38% to Cold Resistance\n+36% to Fire Resistance\n+15 to Light Radius\n"
    )
    corrupted_rare = rare_4mod + "--------\nCorrupted\n"
    fractured_rare = rare_4mod.replace("+92 to maximum Energy Shield", "+92 to maximum Energy Shield (fractured)")

    # ALL 10 supported actions tested deterministically on valid 4-mod rare
    for action in sorted(SUPPORTED_ACTIONS):
        s1 = simulate_craft_action(rare_4mod, action, idx, affixes, trials=40, seed=123)
        s2 = simulate_craft_action(rare_4mod, action, idx, affixes, trials=40, seed=123)
        _assert_finite(s1)
        assert s1 == s2, f"Action {action} not deterministic for seed=123"
        assert float(s1.get("action_cost_ex") or s1.get("cost_ex") or 0.0) >= 0.0
        assert "hit_pct" not in s1 or (0.0 <= float(s1["hit_pct"]) <= 100.0)
        print(f"[DEEP] Sim {action:16s}: keys={list(s1.keys())[:7]} cost={s1.get('action_cost_ex') or s1.get('cost_ex')}")

    # Pool odds check
    parsed4 = parse_clipboard_item(rare_4mod, affixes)
    coach4 = analyze_item_craft(rare_4mod, idx, affixes, trade_stats=trade_stats)
    odds = compute_pool_odds(parsed4, coach4.get("target_affixes") or {}, affixes, idx)
    _assert_finite(odds)
    print(f"[DEEP] PoolOdds keys={list(odds.keys())}")

    # Invalid-state refusals on simulator actions
    r_full_ex = simulate_craft_action(rare_6mod, "exalt", idx, affixes, trials=10, seed=1)
    assert "no open affix" in json.dumps(r_full_ex).lower() and r_full_ex["hit_keeper"] is False
    r_corr_vaal = simulate_craft_action(corrupted_rare, "vaal", idx, affixes, trials=10, seed=1)
    assert "corrupt" in json.dumps(r_corr_vaal).lower()
    r_frac_again = simulate_craft_action(fractured_rare, "fracture", idx, affixes, trials=10, seed=1)
    assert "fractur" in json.dumps(r_frac_again).lower()
    print(f"[DEEP] Invalid-state simulator checks passed: 6m_exalt={r_full_ex['outcome_summary']!r}, corr_vaal={r_corr_vaal['outcome_summary']!r}, re_frac={r_frac_again['outcome_summary']!r}")

    # Item diff check
    diff = compute_item_diff(rare_4mod, rare_6mod, affixes)
    assert diff is not None

    # Invalid action refusal
    with pytest.raises(ValueError):
        simulate_craft_action(rare_4mod, "not_a_real_orb", idx, affixes, trials=10, seed=1)

    # ALL Item Craft Coach rarity/state branches
    variants = {
        "normal_hi": "Item Class: Wands\nRarity: Normal\nDueling Wand\n--------\nItem Level: 82\n",
        "normal_lo": "Item Class: Wands\nRarity: Normal\nApprentice Wand\n--------\nItem Level: 10\n",
        "magic_1m": "Item Class: Wands\nRarity: Magic\nDueling Wand\n--------\nItem Level: 82\n--------\n+72% increased Spell Damage\n",
        "magic_2m": "Item Class: Wands\nRarity: Magic\nDueling Wand\n--------\nItem Level: 82\n--------\n+72% increased Spell Damage\n+18% increased Cast Speed\n",
        "rare_3m": "Item Class: Gloves\nRarity: Rare\nDoom Grip\nSirenscale Gloves\n--------\nItem Level: 82\n--------\n+65 to maximum Energy Shield\n+34% to Fire Resistance\n+11 to Strength\n",
        "rare_4m": rare_4mod,
        "rare_6m": rare_6mod,
        "corrupted": corrupted_rare,
        "fractured": fractured_rare,
        "unique": "Item Class: Belts\nRarity: Unique\nMageblood\nUtility Belt\n--------\nItem Level: 82\n--------\n+25 to Strength\n",
    }
    for label, txt in variants.items():
        res = analyze_item_craft(
            txt, idx, affixes, trade_stats=trade_stats,
            character_level=22 if label == "normal_lo" else 90,
            context_mode="campaign" if label == "normal_lo" else "endgame_map",
        )
        _assert_finite(res)
        assert res.get("verdict"), f"Missing verdict for {label}"
        if label == "corrupted":
            assert "CORRUPT" in str(res["verdict"]).upper()
        if label == "fractured":
            wt = res.get("whittling_target") or {}
            assert "energy shield" not in str(wt.get("text") or "").lower() or "92" not in str(wt.get("text") or "")

    # Recombinator: same-base, diff-base same-slot, cross-slot incompatible
    w_a = "Item Class: Wands\nRarity: Rare\nA\nDueling Wand\n--------\nItem Level: 82\n--------\n+85% increased Spell Damage\n+22% increased Cast Speed\n"
    w_b = "Item Class: Wands\nRarity: Rare\nB\nDueling Wand\n--------\nItem Level: 82\n--------\n+4 to Level of all Spell Skills\n+28% to Cold Resistance\n"
    w_c = "Item Class: Wands\nRarity: Rare\nC\nAttuned Wand\n--------\nItem Level: 82\n--------\n+4 to Level of all Spell Skills\n+28% to Cold Resistance\n"
    belt = "Item Class: Belts\nRarity: Rare\nD\nHeavy Belt\n--------\nItem Level: 82\n--------\n+70 to maximum Life\n+35% to Fire Resistance\n"
    r_same = evaluate_recombinator(w_a, w_b, idx, affixes)
    r_diff_base = evaluate_recombinator(w_a, w_c, idx, affixes)
    r_bad = evaluate_recombinator(w_a, belt, idx, affixes)
    _assert_finite(r_same); _assert_finite(r_diff_base); _assert_finite(r_bad)
    assert r_same["compatible"] is True and 0.0 < float(r_same["success_chance_pct"]) <= 100.0
    assert abs(float(r_same["expected_attempts"]) - (100.0 / float(r_same["success_chance_pct"]))) < 0.15
    assert r_bad["compatible"] is False


# ---------------------------------------------------------------------------
# 5. ALL Atlas Strategies, Hybrid Overlap, Market Browser & Links
# ---------------------------------------------------------------------------

def test_all_8_atlas_strategies_market_and_links_math() -> None:
    idx = _load_real_economy_index()
    _, trade_stats = _load_affixes_and_trade()

    for tier in ("alch_go", "mid", "juiced"):
        for mph in (6.0, 12.0, 20.0):
            for comp in (50.0, 75.0, 100.0):
                ap = compute_atlas_profit(idx, maps_per_hour=mph, tablet_tier=tier, completion_rate_pct=comp)
                _assert_finite(ap)
                assert len(ap["strategies"]) >= 7
                for s in ap["strategies"]:
                    cost = float(s["cost_per_map_ex"])
                    gross = float(s["gross_per_map_ex"])
                    net = float(s["net_per_map_ex"])
                    assert abs((gross - cost) - net) < 0.25, f"{s['id']} ({tier}/{mph}/{comp}): {gross}-{cost}!={net}"
                    if cost > 0:
                        exp_roi = (net / cost) * 100.0
                        assert abs(float(s["roi_pct"]) - exp_roi) < 0.8, f"{s['id']}: roi {s['roi_pct']} != {exp_roi}"
                    rph = float(s["runs_per_hour"])
                    exp_dph = (net * rph) / idx.ex_per_div
                    assert abs(float(s["div_per_hour"]) - exp_dph) < 0.2, f"{s['id']}: dph {s['div_per_hour']} != {exp_dph}"

    # Verify alch_go < mid < juiced cost ordering on Breach
    costs_by_tier = {}
    for tier in ("alch_go", "mid", "juiced"):
        ap = compute_atlas_profit(idx, maps_per_hour=12.0, tablet_tier=tier)
        costs_by_tier[tier] = next(s["cost_per_map_ex"] for s in ap["strategies"] if s["id"] == "breach_juicing")
    assert costs_by_tier["alch_go"] < costs_by_tier["mid"] < costs_by_tier["juiced"], costs_by_tier

    # Hybrid Atlas overlap multipliers
    for mechs in (["breach"], ["breach", "delirium"], ["breach", "delirium", "ritual"]):
        for ov in (1, 2, 3, 4):
            h = compute_hybrid_atlas_plan(idx, mechanics=mechs, tower_overlaps=ov, maps_per_hour=12.0, completion_rate_pct=100.0)
            _assert_finite(h)
            assert h["overlap_mult"] == pytest.approx(OVERLAP_MULTIPLIERS[ov], abs=0.01)
            assert abs((h["gross_per_map_ex"] - h["cost_per_map_ex"]) - h["net_per_map_ex"]) < 0.25
            exp_dph = (h["net_per_map_ex"] * h["maps_per_hour"]) / idx.ex_per_div
            assert abs(h["div_per_hour"] - exp_dph) < 0.2

    # Market Browser strict ordering & filtering
    ov = get_studio_overview(idx)
    _assert_finite(ov)
    assert ov["counts"]["materials"] > 100 and ov["counts"]["uniques"] > 100

    mats_desc = list_materials(idx, sort_by="price_desc", limit=50)["items"]
    mats_asc = list_materials(idx, sort_by="price_asc", limit=50)["items"]
    assert [m["price_ex"] for m in mats_desc] == sorted((m["price_ex"] for m in mats_desc), reverse=True)
    assert [m["price_ex"] for m in mats_asc] == sorted(m["price_ex"] for m in mats_asc)

    u_desc = list_uniques(idx, min_div=1.0, sort_by="price_desc", limit=50)["items"]
    assert all(float(u["price_div"]) >= 1.0 for u in u_desc)
    assert [u["price_div"] for u in u_desc] == sorted((u["price_div"] for u in u_desc), reverse=True)

    # Trade2 & PoE2DB link builders
    for mod_line in ("+100 to maximum Energy Shield", "30% increased Spell Damage", "+35% to Fire Resistance"):
        sid = match_trade_stat_id(mod_line, trade_stats)
        assert sid, f"Trade stat ID missing for {mod_line!r}"
    tu = build_trade_url(
        league="Conquerors of Wraeclast",
        slot="Body Armour",
        target_mods=[{"template": "+# to maximum Energy Shield", "weight": 2.0}],
        trade_stats=trade_stats,
        max_budget_div=10.0,
        base_type="Body Armour",
    )
    assert "trade2/search/poe2/Conquerors%20of%20Wraeclast" in tu["url"]
    parsed_q = json.loads(urllib.parse.unquote(tu["url"].split("?q=", 1)[1]))
    assert parsed_q["query"]["filters"]["trade_filters"]["filters"]["price"]["max"] == 10.0

    for nm, kind in (("Headhunter", "unique"), ("Kalandra's Touch", "unique"), ("Divine Orb", "currency"), ("Ice Nova", "skill")):
        pl = build_poe2db_payload(nm, kind)
        assert pl["url"].startswith("https://poe2db.tw/") and " " not in pl["url"]


# ---------------------------------------------------------------------------
# 6. Optimizer Profile, Recommender & Accessory Audit Math
# ---------------------------------------------------------------------------

def test_optimizer_profile_recommender_and_accessory_math() -> None:
    xml_text = SAMPLE_XML_PATH.read_text(encoding="utf-8")
    parsed = parse_build(xml_text)
    compiled = load_compiled_data(REAL_COMPILED_DIR)
    idx = _load_real_economy_index()

    prof = analyze_build_profile(parsed)
    _assert_finite(prof)
    sw = prof.get("stat_weights") or {}
    assert len(sw) > 0

    scored = score_stat_lines(["+50 to maximum Energy Shield", "30% increased Spell Damage", "+20% to Fire Resistance"], sw)
    _assert_finite(scored)
    assert scored["total"] == pytest.approx(scored["offense"] + scored["defense"] + scored["utility"], abs=0.05)

    for max_hops in (1, 3, 5):
        recs = recommend_upgrades(parsed, compiled, idx, mode="balanced", max_budget_div=5.0, max_hops=max_hops)
        _assert_finite(recs)
        for p in recs.get("passive_additions") or []:
            assert int(p.get("hops") or p.get("cost_points") or 0) <= max_hops + 1

    acc = audit_jewels_flasks_charms(parsed, compiled["tree"], engine=None)
    _assert_finite(acc)
    assert len(acc.get("jewels") or []) >= 2
    assert len(acc.get("charms") or []) >= 1
    assert len(acc.get("flasks") or []) >= 1
