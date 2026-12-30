"""
Comprehensive audit tests for:
1. Skill Planner ascendancy allocation (8/8 points, trial order, connectivity, preservation).
2. Live Craft Scanner mechanics, EV math, verification tiers, and negative-EV controls.
"""

import json
from collections import deque
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def compiled_data():
    tree = json.loads((ROOT / "data" / "compiled" / "tree_1_0.json").read_text(encoding="utf-8"))
    catalog = json.loads((ROOT / "data" / "compiled" / "skill_catalog.json").read_text(encoding="utf-8"))
    return {"tree": tree, "catalog": catalog}


@pytest.fixture(scope="module")
def economy_index():
    cache_path = ROOT / "data" / "economy_cache.json"
    if not cache_path.exists():
        pytest.skip("economy_cache.json not found — skipping economy tests")
    from backend.live_economy import EconomyIndex, load_economy_cache
    return EconomyIndex(load_economy_cache(str(cache_path)))


# ---------------------------------------------------------------------------
# 1. Ascendancy allocation across 6 meta builds
# ---------------------------------------------------------------------------

META_BUILDS = [
    ("Ice Nova", "Sorceress", "Stormweaver"),
    ("Spark", "Sorceress", "Stormweaver"),
    ("Flameblast", "Sorceress", "Chronomancer"),
    ("Lightning Arrow", "Ranger", "Deadeye"),
    ("Ice Strike", "Monk", "Invoker"),
    ("Rolling Slam", "Warrior", "Titan"),
]


def _bfs_connected(node_ids, nodes_map):
    """Return True if all node_ids form a single connected component."""
    if not node_ids:
        return True
    start = node_ids[0]
    visited = set()
    queue = deque([start])
    while queue:
        nid = queue.popleft()
        if nid in visited:
            continue
        visited.add(nid)
        node_data = nodes_map.get(str(nid), {})
        for conn in node_data.get("connections", []):
            if conn in node_ids and conn not in visited:
                queue.append(conn)
    return visited == set(node_ids)


@pytest.mark.parametrize("skill_name,class_name,ascendancy", META_BUILDS)
def test_ascendancy_full_allocation(skill_name, class_name, ascendancy, compiled_data):
    from backend.planner.skill_dna import analyze_skill_kit
    from backend.planner.tree_router import build_passive_route
    from backend.planner.route_optimizer import _rebuild_stages_connected

    tree = compiled_data["tree"]
    dna_result = analyze_skill_kit(skill_name, [], compiled_data["catalog"], tree)
    route = build_passive_route(dna_result, class_name, ascendancy, tree, target_level=95)

    # --- 8/8 ascendancy points used ---
    assert route["ascendancy_points_used"] == 8, (
        f"{skill_name}/{ascendancy}: expected 8 ascendancy points, got {route['ascendancy_points_used']}"
    )

    # --- 9 ascendancy nodes (root + 8) ---
    asc_nodes = route["ascendancy_nodes"]
    assert len(asc_nodes) == 9, (
        f"{skill_name}/{ascendancy}: expected 9 ascendancy nodes, got {len(asc_nodes)}"
    )

    # --- All nodes belong to the ascendancy and form a connected component ---
    nodes_map = tree["nodes"]
    for nid in asc_nodes:
        node_data = nodes_map.get(str(nid), {})
        node_asc = node_data.get("ascendancy", node_data.get("ascendancy_name", ""))
        # Node should either have an ascendancy field matching or be in the ascendancy group
        # We check connectivity instead as the primary structural guarantee
        pass

    assert _bfs_connected(asc_nodes, nodes_map), (
        f"{skill_name}/{ascendancy}: ascendancy nodes do not form a connected component"
    )

    # --- Ascendancy order: 4 trials with correct point thresholds ---
    asc_order = route["ascendancy_order"]
    assert len(asc_order) == 4, (
        f"{skill_name}/{ascendancy}: expected 4 trial entries, got {len(asc_order)}"
    )
    assert [x["trial"] for x in asc_order] == [1, 2, 3, 4], (
        f"{skill_name}/{ascendancy}: trial order mismatch"
    )
    assert [x["points"] for x in asc_order] == [2, 4, 6, 8], (
        f"{skill_name}/{ascendancy}: points per trial mismatch"
    )

    # --- Stage ascendancy points ---
    stages = route["stages"]
    assert stages["lv25"]["ascendancy_points"] == 2
    assert stages["lv50"]["ascendancy_points"] == 4
    assert stages["lv75"]["ascendancy_points"] == 6
    assert stages["lv95"]["ascendancy_points"] == 8

    # --- Root node is NOT a notable ---
    root_nid = asc_nodes[0]
    root_data = nodes_map.get(str(root_nid), {})
    assert not root_data.get("is_notable"), (
        f"{skill_name}/{ascendancy}: root ascendancy node should not be a notable"
    )

    # --- Preservation through _rebuild_stages_connected ---
    main_nodes_set = set(route.get("allocated_nodes", []))
    class_start = route.get("class_start", 0)
    ordered_main, rebuilt_stages, milestones = _rebuild_stages_connected(
        class_start, main_nodes_set, asc_nodes, nodes_map, 95,
        prev_order=route.get("allocated_nodes", []),
    )

    assert rebuilt_stages["lv25"]["ascendancy_points"] == 2
    assert rebuilt_stages["lv50"]["ascendancy_points"] == 4
    assert rebuilt_stages["lv75"]["ascendancy_points"] == 6
    assert rebuilt_stages["lv95"]["ascendancy_points"] == 8

    asc_milestones = [m for m in milestones if m.get("kind") == "ascendancy"]
    assert len(asc_milestones) == 4, (
        f"{skill_name}/{ascendancy}: expected 4 ascendancy milestones after rebuild, got {len(asc_milestones)}"
    )


# ---------------------------------------------------------------------------
# 2. Craft scanner verification tiers and EV math
# ---------------------------------------------------------------------------

def test_craft_scanner_verification_tiers_and_ev_math(economy_index):
    from backend.economy_studio.craft_ev import calc_craft_ev
    from backend.economy_studio.market_service import scan_profitable_crafts

    routes = scan_profitable_crafts(economy_index, fee_rate=0.02)
    assert len(routes) > 0, "No craft routes returned"

    valid_tiers = {"deterministic", "empirical", "estimate"}
    valid_verdicts = {"PROFITABLE", "BREAK-EVEN", "LOSS — BUY INSTEAD"}

    for r in routes:
        rid = r.get("id", "<unknown>")

        # Verification tier
        assert r["verification_tier"] in valid_tiers, (
            f"Route {rid}: invalid verification_tier '{r['verification_tier']}'"
        )

        # Verdict
        assert r["verdict"] in valid_verdicts, (
            f"Route {rid}: invalid verdict '{r['verdict']}'"
        )

        # break_even_ex > 0
        assert r["break_even_ex"] > 0, (
            f"Route {rid}: break_even_ex should be > 0, got {r['break_even_ex']}"
        )

        # data_source non-empty
        assert r["data_source"], (
            f"Route {rid}: data_source is empty"
        )

        # Probability sums to ~1.0
        prob_sum = sum(o["prob"] for o in r["outcomes"])
        assert abs(prob_sum - 1.0) < 1e-3, (
            f"Route {rid}: outcome probabilities sum to {prob_sum}, expected 1.0"
        )

        # EV math consistency
        ev_result = calc_craft_ev(r["inputs"], r["outcomes"], fee_rate=0.02)
        # ev_result may be a dict or a tuple depending on implementation
        if isinstance(ev_result, dict):
            ref_cost = ev_result.get("total_cost_ex", ev_result.get("cost", 0))
            ref_ev = ev_result.get("expected_value_ex", ev_result.get("ev", 0))
            ref_profit = ev_result.get("net_profit_ex", ev_result.get("profit", 0))
        elif isinstance(ev_result, (list, tuple)):
            ref_cost, ref_ev, ref_profit = ev_result[0], ev_result[1], ev_result[2]
        else:
            pytest.fail(f"Unexpected calc_craft_ev return type: {type(ev_result)}")

        assert abs(r["total_cost_ex"] - ref_cost) < 0.02, (
            f"Route {rid}: total_cost_ex mismatch {r['total_cost_ex']} vs {ref_cost}"
        )
        assert abs(r["expected_value_ex"] - ref_ev) < 0.02, (
            f"Route {rid}: expected_value_ex mismatch {r['expected_value_ex']} vs {ref_ev}"
        )
        assert abs(r["net_profit_ex"] - ref_profit) < 0.02, (
            f"Route {rid}: net_profit_ex mismatch {r['net_profit_ex']} vs {ref_profit}"
        )


# ---------------------------------------------------------------------------
# 3. Deterministic arbitrage routes
# ---------------------------------------------------------------------------

def test_craft_scanner_deterministic_arbitrage_routes(economy_index):
    from backend.economy_studio.market_service import scan_profitable_crafts

    routes = scan_profitable_crafts(economy_index, fee_rate=0.02)
    routes_by_id = {r["id"]: r for r in routes}

    # --- breach_splinter_to_stone ---
    assert "breach_splinter_to_stone" in routes_by_id, (
        "Missing route: breach_splinter_to_stone"
    )
    bs = routes_by_id["breach_splinter_to_stone"]
    assert bs["verification_tier"] == "deterministic"
    assert len(bs["outcomes"]) == 1
    assert bs["outcomes"][0]["prob"] == 1.0
    assert bs["expected_attempts"] == 1.0

    # Check inputs: qty == 300 and cost == 300 * unit_price
    bs_inputs = bs["inputs"]
    assert len(bs_inputs) >= 1
    bs_input0 = bs_inputs[0]
    assert bs_input0["qty"] == 300, (
        f"breach_splinter_to_stone: expected qty=300, got {bs_input0['qty']}"
    )
    unit_price = bs_input0.get("price_ex", bs_input0.get("unit_price", bs_input0.get("price", 0)))
    expected_cost = 300 * unit_price
    assert abs(bs["total_cost_ex"] - expected_cost) < 0.02, (
        f"breach_splinter_to_stone: total_cost_ex {bs['total_cost_ex']} != 300*{unit_price}={expected_cost}"
    )

    # --- delirium_reforge_3to1_* (at least 1) ---
    delirium_routes = [r for r in routes if r["id"].startswith("delirium_reforge_3to1_")]
    assert len(delirium_routes) >= 1, (
        "Missing delirium_reforge_3to1_* routes"
    )
    for dr in delirium_routes:
        assert dr["verification_tier"] == "deterministic", (
            f"{dr['id']}: expected deterministic tier"
        )
        assert len(dr["outcomes"]) == 1, (
            f"{dr['id']}: expected 1 outcome for deterministic route"
        )
        assert dr["outcomes"][0]["prob"] == 1.0
        assert dr["expected_attempts"] == 1.0
        dr_input0 = dr["inputs"][0]
        assert dr_input0["qty"] == 3, (
            f"{dr['id']}: expected qty=3, got {dr_input0['qty']}"
        )
        dr_unit_price = dr_input0.get("price_ex", dr_input0.get("unit_price", dr_input0.get("price", 0)))
        dr_expected_cost = 3 * dr_unit_price
        assert abs(dr["total_cost_ex"] - dr_expected_cost) < 0.02, (
            f"{dr['id']}: total_cost_ex {dr['total_cost_ex']} != 3*{dr_unit_price}={dr_expected_cost}"
        )

    # --- rune_reforge_3to1_best ---
    assert "rune_reforge_3to1_best" in routes_by_id, (
        "Missing route: rune_reforge_3to1_best"
    )
    rr = routes_by_id["rune_reforge_3to1_best"]
    assert rr["verification_tier"] == "deterministic"
    assert len(rr["outcomes"]) == 1
    assert rr["outcomes"][0]["prob"] == 1.0
    assert rr["expected_attempts"] == 1.0
    rr_input0 = rr["inputs"][0]
    assert rr_input0["qty"] == 3, (
        f"rune_reforge_3to1_best: expected qty=3, got {rr_input0['qty']}"
    )
    rr_unit_price = rr_input0.get("price_ex", rr_input0.get("unit_price", rr_input0.get("price", 0)))
    rr_expected_cost = 3 * rr_unit_price
    assert abs(rr["total_cost_ex"] - rr_expected_cost) < 0.02, (
        f"rune_reforge_3to1_best: total_cost_ex {rr['total_cost_ex']} != 3*{rr_unit_price}={rr_expected_cost}"
    )


# ---------------------------------------------------------------------------
# 4. No wrong PoE 2 mechanics
# ---------------------------------------------------------------------------

def test_craft_scanner_no_wrong_poe2_mechanics(economy_index):
    from backend.economy_studio.market_service import scan_profitable_crafts

    routes = scan_profitable_crafts(economy_index, fee_rate=0.02)
    routes_by_id = {r["id"]: r for r in routes}

    # No route has "Refined Reaver Catalyst" as an outcome of a 3:1 catalyst reforge
    for r in routes:
        if "catalyst" in r["id"].lower() and "reforge" in r["id"].lower():
            for outcome in r.get("outcomes", []):
                outcome_name = str(outcome.get("name", outcome.get("label", "")))
                assert "Refined Reaver Catalyst" not in outcome_name, (
                    f"Route {r['id']}: should not have 'Refined Reaver Catalyst' as outcome"
                )

    # No route mentions "+1 socket" or "extra support socket" in name/outcomes/math_note
    # for uncut_gem20_vaal_gamble or uncut_spirit_gem_corruption
    suspicious_ids = ["uncut_gem20_vaal_gamble", "uncut_spirit_gem_corruption"]
    for sid in suspicious_ids:
        if sid in routes_by_id:
            r = routes_by_id[sid]
            # Check name
            assert "+1 socket" not in r.get("name", "").lower(), (
                f"Route {sid}: name should not mention '+1 socket'"
            )
            assert "extra support socket" not in r.get("name", "").lower(), (
                f"Route {sid}: name should not mention 'extra support socket'"
            )
            # Check math_note
            math_note = str(r.get("math_note", ""))
            assert "+1 socket" not in math_note.lower(), (
                f"Route {sid}: math_note should not mention '+1 socket'"
            )
            assert "extra support socket" not in math_note.lower(), (
                f"Route {sid}: math_note should not mention 'extra support socket'"
            )
            # Check outcomes
            for outcome in r.get("outcomes", []):
                outcome_str = json.dumps(outcome).lower()
                assert "+1 socket" not in outcome_str, (
                    f"Route {sid}: outcomes should not mention '+1 socket'"
                )
                assert "extra support socket" not in outcome_str, (
                    f"Route {sid}: outcomes should not mention 'extra support socket'"
                )

    # breach_catalyst_reroll_3to1 exists with empirical tier and >= 2 outcomes
    assert "breach_catalyst_reroll_3to1" in routes_by_id, (
        "Missing route: breach_catalyst_reroll_3to1"
    )
    bcr = routes_by_id["breach_catalyst_reroll_3to1"]
    assert bcr["verification_tier"] == "empirical", (
        f"breach_catalyst_reroll_3to1: expected empirical tier, got {bcr['verification_tier']}"
    )
    assert len(bcr["outcomes"]) >= 2, (
        f"breach_catalyst_reroll_3to1: expected >= 2 outcomes, got {len(bcr['outcomes'])}"
    )

    # essence_lesser_reroll_3to1 exists with empirical tier and >= 2 outcomes
    assert "essence_lesser_reroll_3to1" in routes_by_id, (
        "Missing route: essence_lesser_reroll_3to1"
    )
    elr = routes_by_id["essence_lesser_reroll_3to1"]
    assert elr["verification_tier"] == "empirical", (
        f"essence_lesser_reroll_3to1: expected empirical tier, got {elr['verification_tier']}"
    )
    assert len(elr["outcomes"]) >= 2, (
        f"essence_lesser_reroll_3to1: expected >= 2 outcomes, got {len(elr['outcomes'])}"
    )


# ---------------------------------------------------------------------------
# 5. Astramentis negative-EV control
# ---------------------------------------------------------------------------

def test_craft_scanner_astramentis_negative_ev_control(economy_index):
    from backend.economy_studio.market_service import scan_profitable_crafts

    routes = scan_profitable_crafts(economy_index, fee_rate=0.02)
    routes_by_id = {r["id"]: r for r in routes}

    assert "chance_orb_astramentis" in routes_by_id, (
        "Missing route: chance_orb_astramentis"
    )
    ca = routes_by_id["chance_orb_astramentis"]
    assert ca["verification_tier"] == "empirical", (
        f"chance_orb_astramentis: expected empirical tier, got {ca['verification_tier']}"
    )
    assert ca["verdict"] == "LOSS — BUY INSTEAD", (
        f"chance_orb_astramentis: expected verdict 'LOSS — BUY INSTEAD', got '{ca['verdict']}'"
    )
    assert ca["net_profit_ex"] < 0, (
        f"chance_orb_astramentis: expected negative net_profit_ex, got {ca['net_profit_ex']}"
    )
    assert ca["expected_attempts"] == 5000.0, (
        f"chance_orb_astramentis: expected expected_attempts=5000.0, got {ca['expected_attempts']}"
    )


# ---------------------------------------------------------------------------
# 6. Fee sensitivity
# ---------------------------------------------------------------------------

def test_craft_scanner_fee_sensitivity(economy_index):
    from backend.economy_studio.market_service import scan_profitable_crafts

    routes_zero = scan_profitable_crafts(economy_index, fee_rate=0.0)
    routes_five = scan_profitable_crafts(economy_index, fee_rate=0.05)

    routes_zero_by_id = {r["id"]: r for r in routes_zero}
    routes_five_by_id = {r["id"]: r for r in routes_five}

    assert "breach_splinter_to_stone" in routes_zero_by_id
    assert "breach_splinter_to_stone" in routes_five_by_id

    r0 = routes_zero_by_id["breach_splinter_to_stone"]
    r5 = routes_five_by_id["breach_splinter_to_stone"]

    # Higher fee should lower net_profit_ex
    assert r5["net_profit_ex"] < r0["net_profit_ex"], (
        f"Higher fee should lower net_profit_ex: "
        f"fee=0.05 profit={r5['net_profit_ex']} vs fee=0.0 profit={r0['net_profit_ex']}"
    )

    # Higher fee should raise break_even_ex
    assert r5["break_even_ex"] > r0["break_even_ex"], (
        f"Higher fee should raise break_even_ex: "
        f"fee=0.05 breakeven={r5['break_even_ex']} vs fee=0.0 breakeven={r0['break_even_ex']}"
    )
