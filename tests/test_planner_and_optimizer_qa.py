"""End-to-end accuracy & connectivity QA tests for Skill-First Build Planner and Ready-Build Optimizer."""

import json
from collections import deque
from pathlib import Path

import pytest

from backend.pob_data.compiler import load_compiled_data
from backend.pob_parser import parse_build
from backend.live_economy import EconomyIndex, load_economy_cache
from backend.optimizer.recommender import recommend_upgrades
from backend.planner.pob_exporter import generate_full_plan


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_adj(tree: dict) -> dict[int, set[int]]:
    """Build an undirected adjacency dict from tree node connections."""
    adj: dict[int, set[int]] = {}
    nodes = tree.get("nodes", {})
    for node_id_str, node_data in nodes.items():
        nid = int(node_id_str)
        if nid not in adj:
            adj[nid] = set()
        for conn in node_data.get("connections", []):
            cid = int(conn)
            adj.setdefault(nid, set()).add(cid)
            adj.setdefault(cid, set()).add(nid)
    return adj


def _is_connected(node_ids: set[int], adj: dict[int, set[int]]) -> bool:
    """Run BFS and check all node_ids are mutually reachable."""
    if not node_ids:
        return True
    start = next(iter(node_ids))
    if start not in adj:
        return False
    visited: set[int] = set()
    queue: collections.deque[int] = deque([start])
    while queue:
        current = queue.popleft()
        if current in visited:
            continue
        visited.add(current)
        for neighbor in adj.get(current, set()):
            if neighbor not in visited:
                queue.append(neighbor)
    return node_ids.issubset(visited)


# ---------------------------------------------------------------------------
# Module-scoped fixtures (skip gracefully if data files are missing)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def compiled_data():
    compiled_dir = Path("data/compiled")
    if not compiled_dir.exists():
        pytest.skip("data/compiled directory not found")
    return load_compiled_data("data/compiled")


@pytest.fixture(scope="module")
def economy_index():
    cache_path = Path("data/economy_cache.json")
    if not cache_path.exists():
        pytest.skip("data/economy_cache.json not found")
    return EconomyIndex(load_economy_cache("data/economy_cache.json"))


@pytest.fixture(scope="module")
def skill_catalog():
    catalog_path = Path("data/compiled/skill_catalog.json")
    if not catalog_path.exists():
        pytest.skip("data/compiled/skill_catalog.json not found")
    return json.loads(catalog_path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Test 1: Planner route connectivity and keystones for three archetypes
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("skill", ["Flameblast", "Lightning Arrow", "Rolling Slam"])
def test_planner_route_connectivity_and_keystones_three_archetypes(
    skill, compiled_data, economy_index, skill_catalog
):
    plan = generate_full_plan(
        skill,
        [],
        skill_catalog,
        compiled_data,
        economy_index,
        engine=None,
        target_level=95,
        use_pob_engine=False,
    )

    tree = compiled_data["tree"]
    nodes = tree.get("nodes", {})
    adj = _build_adj(tree)
    stages = plan["route"]["stages"]

    # --- Stage connectivity checks ---
    for stage_key in ("lv25", "lv50", "lv75", "lv95"):
        stage = stages[stage_key]
        main_nodes = {int(n) for n in stage["main_nodes"]}
        assert _is_connected(main_nodes, adj), (
            f"Stage {stage_key} main_nodes are not BFS-connected for skill '{skill}'"
        )
        for nid in main_nodes:
            node_data = nodes.get(str(nid), {})
            assert not node_data.get("ascendancy"), (
                f"Ascendancy node {nid} leaked into main_nodes at stage {stage_key}"
            )

    # --- lv95 ascendancy points check ---
    lv95 = stages["lv95"]
    assert lv95["ascendancy_points"] <= 8, (
        f"lv95 ascendancy_points ({lv95['ascendancy_points']}) exceeds 8 for '{skill}'"
    )

    # --- Ascendancy recommendations ---
    rec_names = [a["ascendancy"] for a in plan["kit_analysis"].get("recommended_ascendancies", [])]
    top_ascendancy = rec_names[0] if rec_names else None
    allocated_keystones = {
        nodes[str(n)]["name"]
        for n in lv95["main_nodes"]
        if (nodes.get(str(n)) or {}).get("is_keystone")
    }

    if skill == "Lightning Arrow":
        assert "Deadeye" in rec_names[:2], (
            f"'Deadeye' not in top 2 recommended ascendancies for Lightning Arrow: {rec_names[:2]}"
        )
        assert top_ascendancy != "Smith of Kitava", (
            "Top ascendancy for Lightning Arrow should NOT be 'Smith of Kitava'"
        )
        assert "Chaos Inoculation" not in allocated_keystones
        assert "Embrace the Night" not in allocated_keystones

    elif skill == "Rolling Slam":
        assert top_ascendancy in {"Titan", "Warbringer", "Smith of Kitava"}, (
            f"Top ascendancy for Rolling Slam should be melee, got '{top_ascendancy}'"
        )
        assert "Embrace the Night" not in allocated_keystones

    elif skill == "Flameblast":
        assert top_ascendancy not in {"Smith of Kitava", "Titan", "Warbringer", "Deadeye"}, (
            f"Top ascendancy for Flameblast should be caster, got '{top_ascendancy}'"
        )

    # --- Gear blueprint checks ---
    gear_blueprint = plan.get("gear_blueprint", {})
    slots = gear_blueprint.get("slots", [])
    assert len(slots) > 0
    for slot_data in slots:
        icon = slot_data.get("icon", "")
        assert isinstance(icon, str) and len(icon) > 0, (
            f"Slot '{slot_data.get('slot')}' has empty or non-string icon"
        )

    # --- Recommended runes check ---
    recommended_runes = gear_blueprint.get("recommended_runes", [])
    assert len(recommended_runes) > 0, "recommended_runes should be non-empty"
    for rune_entry in recommended_runes:
        assert "name" in rune_entry, f"Rune entry missing 'name': {rune_entry}"
        assert "stats" in rune_entry, f"Rune entry missing 'stats': {rune_entry}"


# ---------------------------------------------------------------------------
# Test 2: Ready-Build Optimizer paths and leaf-safe removals
# ---------------------------------------------------------------------------

def test_ready_build_optimizer_paths_and_leaf_safe_removals(compiled_data, economy_index):
    fixture_path = Path("tests/fixtures/sample_pob2.xml")
    if not fixture_path.exists():
        pytest.skip("tests/fixtures/sample_pob2.xml not found")

    parsed = parse_build(fixture_path.read_text(encoding="utf-8"))
    result = recommend_upgrades(
        parsed,
        compiled_data,
        economy_index,
        mode="balanced",
        max_budget_div=15.0,
        max_hops=3,
    )

    tree = compiled_data["tree"]
    nodes = tree.get("nodes", {})
    allocated_raw = parsed["tree"].get("allocated_nodes", [])
    main_alloc = {
        int(n) for n in allocated_raw if not (nodes.get(str(int(n))) or {}).get("ascendancy")
    }

    adj = _build_adj(tree)

    # Assert main_alloc is connected
    assert _is_connected(main_alloc, adj), "main_alloc is not BFS-connected"

    # Assert every passive_addition keeps connectivity
    for addition in result.get("passive_additions", []):
        path = addition.get("path_node_ids") or addition.get("path") or []
        path_node_ids = {int(pid) for pid in path}
        if addition.get("node_id") is not None:
            path_node_ids.add(int(addition["node_id"]))
        if path_node_ids:
            assert _is_connected(main_alloc | path_node_ids, adj), (
                f"passive_addition breaks connectivity: {addition}"
            )

    # Assert every passive_removal (top 5) is leaf-safe
    for removal in result.get("passive_removals", [])[:5]:
        node_id = int(removal.get("node_id", removal.get("id", 0)))
        assert _is_connected(main_alloc - {node_id}, adj), (
            f"passive_removal of node {node_id} breaks connectivity (not leaf-safe)"
        )

    assert len(result.get("anoint_recommendations", [])) > 0
    assert len(result.get("component_recommendations", [])) > 0
