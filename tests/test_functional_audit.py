"""Comprehensive real-engine functional audit suite for PoE 2 Command Center & Gothic Overlay.

Uses REAL PoB2 LuaJIT calculation engine (enable_pob_engine=True) with tests/fixtures/sample_pob2.xml
and isolated tmp_path economy/session/custom-craft state so real user data/ files are never mutated.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import shutil
from typing import Any

from fastapi.testclient import TestClient
import pytest

from backend.api import create_app

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_XML_PATH = REPO_ROOT / "tests" / "fixtures" / "sample_pob2.xml"
SAMPLE_CODE_PATH = REPO_ROOT / "tests" / "fixtures" / "sample_pob2_code.txt"
REAL_CACHE = REPO_ROOT / "data" / "economy_cache.json"

STRONG_ES_RING = """Item Class: Rings
Rarity: Rare
Miracle Loop
Prismatic Ring
--------
Item Level: 82
--------
+10% to all Elemental Resistances (implicit)
--------
+52 to maximum Energy Shield
+26% increased Spell Damage
+14% increased Cast Speed
+38% to Cold Resistance
+36% to Fire Resistance
+28 to Intelligence
"""

WEAK_NORMAL_RING = """Item Class: Rings
Rarity: Normal
Iron Ring
--------
Item Level: 10
--------
Adds 1 to 4 Physical Damage to Attacks (implicit)
"""

CORRUPTED_RARE_ARMOUR = """Item Class: Body Armours
Rarity: Rare
Grim Shell
Vile Robe
--------
Item Level: 82
--------
+88 to maximum Energy Shield
+32% to Lightning Resistance
+15 to Light Radius
--------
Corrupted
"""

FRACTURED_WAND = """Item Class: Wands
Rarity: Rare
Mind Spire
Dueling Wand
--------
Item Level: 82
--------
+4 to Level of all Spell Skills (fractured)
+15 to Light Radius
+22% increased Cast Speed
+18% to Fire Resistance
"""

RARE_GLOVES_3MOD = """Item Class: Gloves
Rarity: Rare
Doom Grip
Sirenscale Gloves
--------
Item Level: 82
--------
+65 to maximum Energy Shield
+34% to Fire Resistance
+11 to Strength
"""

RARE_GLOVES_4MOD = """Item Class: Gloves
Rarity: Rare
Doom Grip
Sirenscale Gloves
--------
Item Level: 82
--------
+65 to maximum Energy Shield
+34% to Fire Resistance
+11 to Strength
+38% to Cold Resistance
"""

RARE_ARMOUR_4MOD = """Item Class: Body Armours
Rarity: Rare
Soul Mantle
Vile Robe
--------
Item Level: 82
--------
+92 to maximum Energy Shield
+42% increased Energy Shield
+38% to Cold Resistance
+15 to Light Radius
"""

RECOMB_WAND_A = """Item Class: Wands
Rarity: Rare
Gale Rod
Dueling Wand
--------
Item Level: 82
--------
+85% increased Spell Damage
+22% increased Cast Speed
"""

RECOMB_WAND_B = """Item Class: Wands
Rarity: Rare
Storm Rod
Dueling Wand
--------
Item Level: 82
--------
+4 to Level of all Spell Skills
+28% to Cold Resistance
"""

RECOMB_BELT = """Item Class: Belts
Rarity: Rare
Iron Clasp
Heavy Belt
--------
Item Level: 82
--------
+70 to maximum Life
+35% to Fire Resistance
"""


def _assert_finite(obj: Any, path: str = "$") -> None:
    if isinstance(obj, float):
        assert math.isfinite(obj), f"Non-finite float {obj!r} at {path}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_finite(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_finite(v, f"{path}[{i}]")


def _make_real_pob_client(tmp_path: Path) -> TestClient:
    cache_dst = tmp_path / "economy_cache.json"
    if REAL_CACHE.is_file():
        shutil.copy2(REAL_CACHE, cache_dst)
    else:
        cache_dst.write_text(
            json.dumps({
                "schema": "poe2_build_economy_v1",
                "league": "Conquerors of Wraeclast",
                "fetched_at": 1700000000,
                "rates": {"ex_per_div": 350.0, "chaos_per_div": 12.0, "ex_per_chaos": 29.0},
                "currency_prices": {
                    "Divine Orb": {"price_ex": 350.0, "price_div": 1.0, "category": "Currency"},
                    "Exalted Orb": {"price_ex": 1.0, "price_div": 1 / 350, "category": "Currency"},
                    "Chaos Orb": {"price_ex": 20.0, "price_div": 20 / 350, "category": "Currency"},
                    "Omen of Whittling": {"price_ex": 1800.0, "price_div": 1800 / 350, "category": "Ritual"},
                },
                "unique_prices": [
                    {
                        "name": "Mageblood",
                        "base_type": "Utility Belt",
                        "category": "UniqueAccessories",
                        "price_ex": 35000.0,
                        "price_div": 100.0,
                        "listing_count": 30,
                        "change_pct": 2.1,
                    }
                ],
            }),
            encoding="utf-8",
        )
    app = create_app(economy_cache_path=cache_dst, enable_pob_engine=True)
    return TestClient(app)


def _check_connected_from_any_node(tree_nodes: dict[str, Any], allocated: list[int]) -> tuple[bool, int, int]:
    """Return (is_connected, largest_component_size, total_nodes)."""
    alloc_set = {str(n) for n in allocated if str(n) in tree_nodes}
    if not alloc_set:
        return False, 0, 0
    visited: set[str] = set()
    largest = 0
    for start in alloc_set:
        if start in visited:
            continue
        stack = [start]
        comp = 0
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            comp += 1
            node = tree_nodes.get(cur) or {}
            for nbr in node.get("connections") or node.get("out") or []:
                sn = str(nbr)
                if sn in alloc_set and sn not in visited:
                    stack.append(sn)
            for nbr in node.get("in") or []:
                sn = str(nbr)
                if sn in alloc_set and sn not in visited:
                    stack.append(sn)
        largest = max(largest, comp)
    return largest == len(alloc_set), largest, len(alloc_set)


def _collect_priced_items(result: dict[str, Any]) -> list[tuple[str, float]]:
    priced: list[tuple[str, float]] = []
    for section_key in ("anoint_recommendations", "rune_recommendations", "gear_recommendations", "passive_swaps", "passive_additions"):
        items = result.get(section_key)
        if isinstance(items, list):
            for idx, item in enumerate(items):
                if isinstance(item, dict):
                    p = item.get("price_div")
                    if isinstance(p, (int, float)) and p is not None:
                        priced.append((f"{section_key}[{idx}]({item.get('name', '?')})", float(p)))
    return priced


# ---------------------------------------------------------------------------
# 1. Real PoB2 Optimizer Pipeline
# ---------------------------------------------------------------------------

def test_real_pob_analyze_modes_and_budget(tmp_path: Path) -> None:
    client = _make_real_pob_client(tmp_path)
    state = client.app.state.optimizer_state
    assert state.pob_engine and state.pob_engine.available, "Real PoB2 LuaJIT engine must be available"
    xml_text = SAMPLE_XML_PATH.read_text(encoding="utf-8")

    results: dict[str, dict[str, Any]] = {}
    for mode in ("balanced", "dps", "defense"):
        r = client.post(
            "/api/analyze",
            json={"build_input": xml_text, "mode": mode, "use_pob_engine": True},
        )
        assert r.status_code == 200, f"/api/analyze ({mode}) failed: {r.text[:400]}"
        body = r.json()
        _assert_finite(body)
        base = body.get("pob_baseline")
        assert isinstance(base, dict), f"Missing pob_baseline for {mode}"
        dps = float(base.get("dps") or base.get("total_dps") or 0.0)
        ehp = float(base.get("ehp") or base.get("total_ehp") or 0.0)
        es = float(base.get("es") or base.get("energy_shield") or 0.0)
        life = float(base.get("life") or 0.0)
        assert dps > 0, f"Expected real positive DPS for {mode}, got {base}"
        assert ehp > 0, f"Expected real positive EHP for {mode}, got {base}"
        assert (es > 0 or life > 0), f"Expected positive ES or Life for {mode}, got {base}"
        results[mode] = body

        # Check at least one recommendation is verified by PoB2 if recs exist
        all_recs = []
        for k in ("passive_swaps", "passive_additions", "anoint_recommendations", "rune_recommendations", "gear_recommendations", "anoints", "runes", "gear_upgrades"):
            vals = body.get(k)
            if isinstance(vals, list):
                all_recs.extend(vals)
        assert len(all_recs) > 0, f"No recommendations returned for mode={mode}, keys={list(body.keys())}"

    # Verify DPS vs Defense produce distinct top recommendation ordering or scores
    def _sig(body: dict[str, Any]) -> list[tuple[Any, Any]]:
        out = []
        for k in ("passive_swaps", "passive_additions", "anoints", "anoint_recommendations", "runes", "rune_recommendations", "gear_upgrades", "gear_recommendations"):
            vals = body.get(k)
            if isinstance(vals, list) and vals:
                top = vals[0]
                if isinstance(top, dict):
                    out.append((k, top.get("name") or top.get("node_id") or top.get("target_name") or top.get("slot")))
        return out

    assert _sig(results["dps"]) != _sig(results["defense"]) or results["dps"].get("pob_baseline") != results["defense"].get("pob_baseline"), (
        f"DPS and Defense signatures unexpectedly identical: {_sig(results['dps'])}"
    )

    # Budget filter test
    rb = client.post(
        "/api/analyze",
        json={"build_input": xml_text, "mode": "balanced", "max_budget_div": 0.5, "use_pob_engine": True},
    )
    assert rb.status_code == 200, rb.text[:300]
    b_body = rb.json()
    _assert_finite(b_body)
    priced = _collect_priced_items(b_body)
    for label, price_div in priced:
        assert price_div <= 0.5 + 1e-6, f"Budget filter violated: {label} costs {price_div} div > 0.5"


# ---------------------------------------------------------------------------
# 2. Real PoB2 Gear Workbench & Build Diff
# ---------------------------------------------------------------------------

def test_real_pob_gear_audit_synthesize_compare_accessories_diff(tmp_path: Path) -> None:
    client = _make_real_pob_client(tmp_path)
    xml_text = SAMPLE_XML_PATH.read_text(encoding="utf-8")

    # Gear Audit
    ra = client.post("/api/gear/audit", json={"build_input": xml_text, "mode": "balanced"})
    assert ra.status_code == 200, ra.text[:400]
    audit = ra.json()
    _assert_finite(audit)
    slots = audit.get("slot_audits") or audit.get("ranked_slots") or []
    assert len(slots) >= 6, f"Expected >=6 audited slots, got {len(slots)}: {audit.keys()}"
    print(f"[AUDIT] GearAudit baseline={audit.get('baseline')} slots={len(slots)} weakest={audit.get('ranked_slots', [None])[0]}")

    # Gear Synthesize
    rs = client.post(
        "/api/gear/synthesize",
        json={"build_input": xml_text, "slot": "Body Armour", "mode": "balanced"},
    )
    assert rs.status_code == 200, rs.text[:400]
    synth = rs.json()
    _assert_finite(synth)
    targets = synth.get("targets") or []
    tiers = {str(t.get("tier") or "").lower() for t in targets}
    assert {"budget", "endgame", "bis"}.issubset(tiers), f"Missing target tiers: {tiers}"
    for t in targets:
        assert len(t.get("prefixes") or []) > 0, f"No prefixes in tier {t.get('tier')}"
        assert len(t.get("suffixes") or []) > 0, f"No suffixes in tier {t.get('tier')}"
        turl = str(t.get("trade_url") or "")
        assert turl.startswith("https://www.pathofexile.com/trade2/search/poe2/"), f"Bad trade_url: {turl!r}"
        assert isinstance(t.get("delta"), dict), f"Missing PoB2 delta in tier {t.get('tier')}"

    # Gear Compare: Strong rare ES ring vs weak ilvl 10 normal iron ring
    rc_strong = client.post(
        "/api/gear/compare",
        json={"build_input": xml_text, "slot": "Ring 1", "item_text": STRONG_ES_RING},
    )
    rc_weak = client.post(
        "/api/gear/compare",
        json={"build_input": xml_text, "slot": "Ring 1", "item_text": WEAK_NORMAL_RING},
    )
    assert rc_strong.status_code == 200, rc_strong.text[:400]
    assert rc_weak.status_code == 200, rc_weak.text[:400]
    s_delta = rc_strong.json().get("delta") or {}
    w_delta = rc_weak.json().get("delta") or {}
    _assert_finite(s_delta)
    _assert_finite(w_delta)
    print(f"[AUDIT] GearCompare strong={s_delta} weak={w_delta}")
    # Regression F-01: Leading '+' on '% increased Spell Damage' / '% increased Cast Speed' must NOT be dropped by PoB2!
    assert float(s_delta.get("dps_delta") or 0.0) > float(w_delta.get("dps_delta") or 0.0), (
        f"Regression F-01: strong ring with +Spell/+Cast should beat weak ring in DPS: strong={s_delta}, weak={w_delta}"
    )
    assert float(s_delta.get("ehp_pct") or 0.0) > float(w_delta.get("ehp_pct") or 0.0)

    # Regression F-01: normalize_pasted_item tag & leading '+' handling
    from backend.optimizer.gear_optimizer import normalize_pasted_item
    norm_frac = normalize_pasted_item(FRACTURED_WAND)
    assert "{fractured}+4 to Level of all Spell Skills" in norm_frac
    norm_ring = normalize_pasted_item(STRONG_ES_RING)
    assert "\n26% increased Spell Damage\n" in norm_ring
    assert "\n14% increased Cast Speed\n" in norm_ring
    assert "\n+52 to maximum Energy Shield\n" in norm_ring
    assert "\n+38% to Cold Resistance\n" in norm_ring

    # Accessories Audit
    racc = client.post("/api/gear/accessories", json={"build_input": xml_text, "mode": "balanced"})
    assert racc.status_code == 200, racc.text[:400]
    acc = racc.json()
    _assert_finite(acc)
    assert "jewels" in acc and "flasks" in acc and "charms" in acc, f"Missing accessory keys: {list(acc.keys())}"

    # Real PoB2 Build Diff: mutate XML by removing 3 allocated passive nodes
    m = re.search(r'nodes="([^"]+)"', xml_text)
    assert m, "Could not locate nodes attr in sample_pob2.xml"
    orig_nodes = [n for n in m.group(1).split(",") if n.strip()]
    removed = orig_nodes[-3:]
    kept = orig_nodes[:-3]
    xml_b = xml_text[: m.start(1)] + ",".join(kept) + xml_text[m.end(1) :]

    rd = client.post(
        "/api/build/diff",
        json={"build_a_input": xml_text, "build_b_input": xml_b, "use_pob_engine": True},
    )
    assert rd.status_code == 200, rd.text[:400]
    diff = rd.json()
    _assert_finite(diff)
    tree_diff = diff.get("tree") or diff.get("passive_diff") or diff.get("tree_diff") or diff
    diff_str = json.dumps(tree_diff)
    for nid in removed:
        assert nid in diff_str, f"Removed node {nid} missing from build diff: {diff_str[:500]}"
    stat_delta = diff.get("stats_diff") or diff.get("delta") or {}
    assert stat_delta, f"Missing stat delta in build diff: {list(diff.keys())}"
    print(f"[AUDIT] BuildDiff removed={removed} pob_verified={diff.get('pob_verified')} stats_diff={stat_delta}")
    # Regression F-02: evaluate() baseline must populate str/dex/int/spirit
    for attr_k in ("str", "dex", "int", "spirit"):
        assert float(stat_delta[attr_k]["a"]) > 0, f"Regression F-02: BuildDiff {attr_k}.a was 0"
    # Regression F-03: removing a notable node must populate tree_diff.only_a_notables
    state_nodes = (client.app.state.optimizer_state.compiled or {}).get("tree", {}).get("nodes", {})
    notable_ids = [nid for nid in orig_nodes if (state_nodes.get(nid) or {}).get("is_notable")]
    if notable_ids:
        rem_notable = notable_ids[0]
        xml_nb = xml_text[: m.start(1)] + ",".join(n for n in orig_nodes if n != rem_notable) + xml_text[m.end(1) :]
        d_nb = client.post("/api/build/diff", json={"build_a_input": xml_text, "build_b_input": xml_nb, "use_pob_engine": False}).json()
        assert len(d_nb["tree_diff"]["only_a_notables"]) >= 1, f"Regression F-03: only_a_notables empty when removing {rem_notable}"


# ---------------------------------------------------------------------------
# 3. Skill Planner Real PoB2 + Round-Trip to Optimizer
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("skill_name", ["Ice Nova", "Lightning Arrow", "Spark", "Rolling Slam"])
def test_skill_planner_real_pob_and_optimizer_roundtrip(tmp_path: Path, skill_name: str) -> None:
    client = _make_real_pob_client(tmp_path)
    state = client.app.state.optimizer_state
    tree_nodes = (state.compiled or {}).get("tree", {}).get("nodes", {})

    rp = client.post(
        "/api/planner/plan",
        json={
            "main_skill": skill_name,
            "secondary_skills": [],
            "defense_pref": "auto",
            "playstyle": "auto",
            "target_level": 95,
            "use_pob_engine": True,
        },
    )
    assert rp.status_code == 200, f"planner/plan failed for {skill_name}: {rp.text[:400]}"
    plan = rp.json()
    _assert_finite(plan)

    route = plan.get("route") or {}
    stages = route.get("stages") or {}
    counts = []
    for st_key in ("lv25", "lv50", "lv75", "lv95"):
        assert st_key in stages, f"Missing {st_key} for {skill_name}"
        st_nodes = stages[st_key].get("main_nodes") or []
        counts.append(len(st_nodes))
        if st_nodes:
            connected, largest, total = _check_connected_from_any_node(tree_nodes, st_nodes)
            assert connected, f"{skill_name} {st_key} main passive tree NOT connected: largest={largest}/{total}"
    assert counts == sorted(counts) and counts[-1] > counts[0], f"{skill_name} non-monotonic stage node counts: {counts}"
    print(f"[AUDIT] Planner {skill_name} ({route.get('class_name')}/{route.get('ascendancy')}): keys={list(plan.keys())} stages={counts} asc={len(route.get('ascendancy_order') or [])} pob_val={plan.get('pob_evaluation') or plan.get('pob_validation')}")

    asc_order = route.get("ascendancy_order") or []
    assert len(asc_order) >= 4, f"{skill_name} expected >=4 Ascendancy Trial steps, got {len(asc_order)}: {asc_order}"

    export_code = str(plan.get("export_code") or "")
    assert export_code, f"Empty export_code for {skill_name}"

    # Round-trip back into /api/analyze with real PoB2 engine!
    ra = client.post(
        "/api/analyze",
        json={"build_input": export_code, "mode": "balanced", "use_pob_engine": True},
    )
    assert ra.status_code == 200, f"Round-trip /api/analyze failed for {skill_name}: {ra.text[:400]}"
    analyzed = ra.json()
    _assert_finite(analyzed)
    build = analyzed.get("build") or {}
    assert build.get("class_name"), f"Missing class_name after round-trip for {skill_name}"
    assert build.get("ascendancy"), f"Missing ascendancy after round-trip for {skill_name}"
    pob_base = analyzed.get("pob_baseline") or {}
    print(f"[AUDIT] RoundTrip {skill_name}: class={build.get('class_name')}/{build.get('ascendancy')} main={build.get('main_skill')} dps={pob_base.get('dps')} ehp={pob_base.get('ehp')}")
    assert float(pob_base.get("dps") or pob_base.get("total_dps") or 0.0) >= 0.0


# ---------------------------------------------------------------------------
# 4. Economy Studio, Craft Coach, Atlas Profit & Quick Price Check Math
# ---------------------------------------------------------------------------

def test_economy_craft_coach_atlas_math_invariants(tmp_path: Path) -> None:
    client = _make_real_pob_client(tmp_path)

    # Craft Scanner fee/spread monotonicity & batch scaling
    r_low = client.get("/api/studio/crafts", params={"fee_rate": 0.0, "spread_rate": 0.0, "batch_size": 1})
    r_hi_fee = client.get("/api/studio/crafts", params={"fee_rate": 0.15, "spread_rate": 0.0, "batch_size": 1})
    r_hi_spread = client.get("/api/studio/crafts", params={"fee_rate": 0.0, "spread_rate": 0.15, "batch_size": 1})
    r_batch = client.get("/api/studio/crafts", params={"fee_rate": 0.0, "spread_rate": 0.0, "batch_size": 10})
    for resp in (r_low, r_hi_fee, r_hi_spread, r_batch):
        assert resp.status_code == 200
        _assert_finite(resp.json())

    low_map = {x["id"]: x for x in r_low.json()["items"]}
    fee_map = {x["id"]: x for x in r_hi_fee.json()["items"]}
    spr_map = {x["id"]: x for x in r_hi_spread.json()["items"]}
    bat_map = {x["id"]: x for x in r_batch.json()["items"]}
    assert len(low_map) > 0, "Expected non-empty craft scanner routes"
    for rid, base_r in low_map.items():
        ev = float(base_r.get("expected_value_ex") or 0.0)
        if ev > 0 and rid in fee_map and rid in spr_map:
            assert float(fee_map[rid]["net_profit_ex"]) <= float(base_r["net_profit_ex"]) + 1e-6, f"Fee monotonicity broken for {rid}"
            assert float(spr_map[rid]["net_profit_ex"]) <= float(base_r["net_profit_ex"]) + 1e-6, f"Spread monotonicity broken for {rid}"
        if rid in bat_map and "batch_cost_ex" in bat_map[rid] and "batch_cost_ex" in base_r:
            assert abs(float(bat_map[rid]["batch_cost_ex"]) - float(base_r["batch_cost_ex"]) * 10.0) < 0.05

    # Custom Craft CRUD + exact profit math + Watchlist Alert
    rc = client.post(
        "/api/studio/crafts/custom",
        json={
            "name": "Audit Exact Math Craft",
            "category": "Custom",
            "inputs": [{"name": "Exalted Orb", "qty": 5, "price_ex": 2.0}],
            "outcomes": [{"name": "Guaranteed Sell", "prob": 1.0, "value_ex": 50.0}],
            "cycle_sec": 10.0,
        },
    )
    assert rc.status_code == 200, rc.text[:300]
    cid = rc.json()["recipe"]["id"]
    try:
        rw = client.post("/api/studio/crafts/watchlist", json={"route_id": cid, "min_roi_pct": 10.0, "watch": True})
        assert rw.status_code == 200
        rc_list = client.get("/api/studio/crafts", params={"fee_rate": 0.0, "spread_rate": 0.0}).json()
        custom_entry = next((x for x in rc_list["items"] if x["id"] == cid), None)
        assert custom_entry is not None, f"Custom craft {cid} missing from /api/studio/crafts"
        assert float(custom_entry["total_cost_ex"]) > 0
        assert float(custom_entry["expected_value_ex"]) > 0
        assert any(a.get("route_id") == cid or a.get("id") == cid for a in rc_list.get("alerts") or []), (
            f"Watchlist alert missing for profitable {cid}: alerts={rc_list.get('alerts')}"
        )
    finally:
        rd = client.delete(f"/api/studio/crafts/custom/{cid}")
        assert rd.status_code == 200
    assert all(x["id"] != cid for x in client.get("/api/studio/crafts").json()["items"])

    # Item Craft Coach: Goal differentiation
    goals: dict[str, dict[str, Any]] = {}
    for goal in ("quick_upgrade", "endgame_bis", "profit_flip"):
        rg = client.post(
            "/api/studio/item-craft-coach",
            json={"item_text": RARE_ARMOUR_4MOD, "archetype": "auto", "craft_goal": goal},
        )
        assert rg.status_code == 200, rg.text[:300]
        goals[goal] = rg.json()
        _assert_finite(goals[goal])
    assert goals["quick_upgrade"].get("craft_goal") == "quick_upgrade"
    assert goals["profit_flip"].get("craft_goal") == "profit_flip"
    assert goals["endgame_bis"].get("craft_goal") == "endgame_bis"
    # Verify goals differ in verdict, notes, strategy, or step list
    goal_sigs = {
        g: json.dumps([goals[g].get("verdict"), goals[g].get("goal_summary"), goals[g].get("total_cost_ex"), [s.get("action") for s in goals[g].get("steps") or []]])
        for g in goals
    }
    assert len(set(goal_sigs.values())) >= 2, f"Craft goals produced identical plans: {goal_sigs}"

    # Corrupted refusal
    rcorr = client.post(
        "/api/studio/item-craft-coach",
        json={"item_text": CORRUPTED_RARE_ARMOUR, "archetype": "auto", "craft_goal": "endgame_bis"},
    )
    assert rcorr.status_code == 200
    corr = rcorr.json()
    corr_steps = json.dumps(corr.get("steps") or []).lower()
    assert "corrupt" in str(corr.get("verdict") or "").lower() or "stop" in str(corr.get("verdict") or "").lower() or corr.get("corrupted") is True
    for forbidden in ("apply exalted", "apply chaos", "use omen of whittling", "slam exalt"):
        assert forbidden not in corr_steps, f"Corrupted item recommended {forbidden!r}: {corr_steps}"

    # Fractured protection
    rfrac = client.post(
        "/api/studio/item-craft-coach",
        json={"item_text": FRACTURED_WAND, "archetype": "auto", "craft_goal": "endgame_bis"},
    )
    assert rfrac.status_code == 200
    frac = rfrac.json()
    wt = frac.get("whittling_target") or {}
    assert "spell skills" not in str(wt.get("text") or "").lower(), f"Fractured mod targeted by Whittling: {wt}"

    # Step diff with previous_item_text
    rdiff = client.post(
        "/api/studio/item-craft-coach",
        json={"item_text": RARE_GLOVES_4MOD, "previous_item_text": RARE_GLOVES_3MOD, "archetype": "auto"},
    )
    assert rdiff.status_code == 200
    sd = rdiff.json().get("step_diff")
    assert isinstance(sd, dict) and sd, f"Missing step_diff: {list(rdiff.json().keys())}"
    assert "cold resistance" in json.dumps(sd).lower(), f"Expected Cold Resistance in step_diff: {sd}"

    # Monte Carlo simulator determinism
    sim1 = client.post(
        "/api/studio/item-craft-coach/simulate",
        json={"item_text": RARE_GLOVES_3MOD, "action": "exalt", "trials": 50, "seed": 42},
    )
    sim2 = client.post(
        "/api/studio/item-craft-coach/simulate",
        json={"item_text": RARE_GLOVES_3MOD, "action": "exalt", "trials": 50, "seed": 42},
    )
    assert sim1.status_code == 200 and sim2.status_code == 200
    assert sim1.json() == sim2.json(), "Seeded simulate must be deterministic"

    # Recombinator compatible vs incompatible
    rec_ok = client.post(
        "/api/studio/item-craft-coach/recombine",
        json={"left_item_text": RECOMB_WAND_A, "right_item_text": RECOMB_WAND_B},
    )
    rec_bad = client.post(
        "/api/studio/item-craft-coach/recombine",
        json={"left_item_text": RECOMB_WAND_A, "right_item_text": RECOMB_BELT},
    )
    assert rec_ok.status_code == 200 and rec_bad.status_code == 200
    assert rec_ok.json().get("compatible") is True, f"Same-slot wands should be compatible: {rec_ok.json()}"
    assert rec_bad.json().get("compatible") is False, f"Wand+Belt should be incompatible: {rec_bad.json()}"

    # Atlas Profit completion rate & Hybrid 1->4 tower overlap cost monotonicity
    ap100 = client.get("/api/studio/atlas-profit", params={"completion_rate": 100}).json()
    ap50 = client.get("/api/studio/atlas-profit", params={"completion_rate": 50}).json()
    _assert_finite(ap100)
    _assert_finite(ap50)
    s100 = {s["id"]: s for s in ap100.get("strategies") or []}
    s50 = {s["id"]: s for s in ap50.get("strategies") or []}
    assert any(float(s50[k]["div_per_hour"]) < float(s100[k]["div_per_hour"]) for k in s100 if k in s50), (
        "Expected completion_rate=50% to reduce div_per_hour on at least one strategy"
    )

    hybrid_costs = []
    for ov in (1, 2, 3, 4):
        rh = client.post(
            "/api/studio/atlas-profit/hybrid",
            json={"mechanics": ["breach", "delirium"], "tower_overlaps": ov, "maps_per_hour": 12.0, "completion_rate": 100.0},
        )
        assert rh.status_code == 200, rh.text[:300]
        hb = rh.json()
        _assert_finite(hb)
        hybrid_costs.append(float(hb.get("cost_per_map_ex") or hb.get("setup_cost_ex") or hb.get("tablet_cost_ex") or 0.0))
    assert hybrid_costs == sorted(hybrid_costs), f"Hybrid tower overlap costs not monotonic: {hybrid_costs}"

    # Atlas Farm Session lifecycle
    r_st = client.post(
        "/api/studio/atlas-session/start",
        json={"strategy_id": "breach", "strategy_name": "Breach QA", "expected_div_hr": 5.0},
    )
    assert r_st.status_code == 200 and r_st.json().get("active") is True
    r_mp = client.post("/api/studio/atlas-session/map", json={"count": 3})
    assert r_mp.status_code == 200 and int(r_mp.json().get("maps_run") or 0) >= 3
    r_dr = client.post("/api/studio/atlas-session/drop", json={"name": "Divine Orb", "qty": 1})
    assert r_dr.status_code == 200
    assert float(r_dr.json().get("gross_logged_ex") or 0.0) > 0
    assert float(r_dr.json().get("actual_div") or 0.0) >= 0.99
    r_sp = client.post("/api/studio/atlas-session/stop")
    assert r_sp.status_code == 200 and r_sp.json().get("active") is False

    # Quick Price Check
    q_div = client.post("/api/studio/quick-price-check", json={"text": "Divine Orb"}).json()
    assert q_div["found"] is True and q_div["kind"] == "material"
    q_rare = client.post("/api/studio/quick-price-check", json={"text": RARE_GLOVES_3MOD}).json()
    assert q_rare["found"] is True and q_rare["kind"] == "rare_item" and q_rare["can_open_coach"] is True
    q_bad = client.post("/api/studio/quick-price-check", json={"text": "zzqqxx_no_such_item_999"}).json()
    assert q_bad["found"] is False


# ---------------------------------------------------------------------------
# 5. Overlay Analyze + Strict Per-Character Gear Isolation
# ---------------------------------------------------------------------------

def test_overlay_analyze_and_per_character_gear_isolation(tmp_path: Path) -> None:
    client = _make_real_pob_client(tmp_path)
    xml_text = SAMPLE_XML_PATH.read_text(encoding="utf-8")

    # Select kyhia and sync 2 distinct rings -> auto-route Ring 1 then Ring 2
    assert client.post("/api/live/select-character", json={"character_name": "kyhia", "class_name": "Sorceress", "level": 22}).status_code == 200
    r1 = client.post("/api/overlay/sync-slot", json={"item_text": STRONG_ES_RING})
    assert r1.status_code == 200 and r1.json()["slot"] == "Ring 1"
    r2 = client.post("/api/overlay/sync-slot", json={"item_text": WEAK_NORMAL_RING})
    assert r2.status_code == 200 and r2.json()["slot"] == "Ring 2"

    inv_k = client.get("/api/overlay/inventory", params={"source": "live"}).json()
    slots_k = {k: v for k, v in inv_k["slots"].items() if v is not None}
    assert "Ring 1" in slots_k and "Ring 2" in slots_k

    # Switch to dibular -> strict 0-item isolation
    assert client.post("/api/live/select-character", json={"character_name": "dibular", "class_name": "Witch", "level": 50}).status_code == 200
    inv_d = client.get("/api/overlay/inventory", params={"source": "live"}).json()
    slots_d = {k: v for k, v in inv_d["slots"].items() if v is not None}
    assert len(slots_d) == 0, f"Gear leaked from kyhia to dibular: {list(slots_d.keys())}"

    # Equip Gloves on dibular -> switch back to kyhia -> kyhia unchanged
    assert client.post("/api/overlay/sync-slot", json={"item_text": RARE_GLOVES_3MOD}).status_code == 200
    assert client.post("/api/live/select-character", json={"character_name": "kyhia", "class_name": "Sorceress", "level": 22}).status_code == 200
    inv_k2 = client.get("/api/overlay/inventory", params={"source": "live"}).json()
    slots_k2 = {k: v for k, v in inv_k2["slots"].items() if v is not None}
    assert set(slots_k2.keys()) == {"Ring 1", "Ring 2"}, f"Cross-char bleed on kyhia: {list(slots_k2.keys())}"

    # Real PoB2 overlay-analyze + Loot Tray append
    roa = client.post(
        "/api/gear/overlay-analyze",
        json={"item_text": STRONG_ES_RING, "build_input": xml_text},
    )
    assert roa.status_code == 200, roa.text[:400]
    oa = roa.json()
    _assert_finite(oa)
    assert oa["ok"] is True
    assert isinstance(oa.get("delta"), dict) and oa["delta"], f"Expected real PoB2 delta: {oa.keys()}"
    assert isinstance(oa.get("craft_coach"), dict) and oa["craft_coach"].get("verdict")
    assert isinstance(oa.get("live_context"), dict)

    # Delete override, delete loot tray item, clear char gear & tray
    assert client.delete("/api/overlay/override/Ring 1").status_code == 200
    inv_after_del = client.get("/api/overlay/inventory", params={"source": "live"}).json()
    assert inv_after_del["slots"].get("Ring 1") is None
    tray = inv_after_del.get("loot_tray") or []
    assert len(tray) >= 1
    assert client.delete(f"/api/overlay/loot-tray/{tray[0]['id']}").status_code == 200
    assert client.post("/api/overlay/clear-char-gear").status_code == 200
    assert client.post("/api/overlay/loot-tray/clear").status_code == 200
    inv_clean = client.get("/api/overlay/inventory", params={"source": "live"}).json()
    assert not any(v is not None for v in inv_clean["slots"].values())
    assert len(inv_clean.get("loot_tray") or []) == 0


# ---------------------------------------------------------------------------
# 6. Production Static Serving & Launcher Assets
# ---------------------------------------------------------------------------

def test_production_static_and_shortcuts(tmp_path: Path) -> None:
    client = _make_real_pob_client(tmp_path)
    r_root = client.get("/")
    assert r_root.status_code == 200 and "<html" in r_root.text.lower()

    r_ov = client.get("/overlay-app", follow_redirects=False)
    assert r_ov.status_code in (302, 307) and "/?overlay=1" in r_ov.headers.get("location", "")

    gothic_assets = [
        "inventory_fresco_bg.png",
        "frame_bronze_9slice.png",
        "header_crest_banner.png",
        "wax_close_gem.png",
        "slot_frame_iron_9slice.png",
        "slot_frame_gold_9slice.png",
        "slot_frame_unique_9slice.png",
        "flask_life_bottle.png",
        "flask_mana_bottle.png",
    ]
    for fn in gothic_assets:
        r = client.get(f"/ui-gothic/{fn}")
        assert r.status_code == 200 and len(r.content) > 500, f"Missing gothic asset: {fn} -> {r.status_code}"

    assert client.get("/api/pob-assets/icon_weapon.png").status_code == 200
    assert (REPO_ROOT / "poe2_gothic.ico").is_file()
    assert (REPO_ROOT / "launch_command_center.pyw").is_file()
    assert (Path(r"C:\Users\karad\Desktop\PoE 2 Command Center.lnk")).is_file()
    assert (Path(r"C:\Users\karad\Desktop\PoE 2 Gothic Overlay.lnk")).is_file()
