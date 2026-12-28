"""Tests for backend.planner.tree_router.build_passive_route."""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path

import pytest

from backend.planner.tree_router import build_passive_route


def _is_connected(start: int, node_ids: set[int], adj: dict[int, list[int]]) -> bool:
    """BFS from start within node_ids; return True if all node_ids are reachable."""
    if not node_ids:
        return True
    if start not in node_ids:
        return False
    visited: set[int] = set()
    queue: deque[int] = deque([start])
    while queue:
        cur = queue.popleft()
        if cur in visited:
            continue
        visited.add(cur)
        for nb in adj.get(cur, []):
            if nb in node_ids and nb not in visited:
                queue.append(nb)
    return visited >= node_ids


@pytest.fixture(scope="module")
def skill_catalog() -> dict:
    path = Path("data/compiled/skill_catalog.json")
    if not path.exists():
        pytest.skip("data/compiled/skill_catalog.json not found")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def tree_data() -> dict:
    path = Path("data/compiled/tree_1_0.json")
    if not path.exists():
        pytest.skip("data/compiled/tree_1_0.json not found")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def flameblast_dna(skill_catalog, tree_data):
    from backend.planner.skill_dna import analyze_skill_kit

    return analyze_skill_kit("Flameblast", ["Archmage"], skill_catalog, tree_data)


def test_flameblast_route_real_tree(flameblast_dna, tree_data):
    route = build_passive_route(
        flameblast_dna,
        "Sorceress",
        "Chronomancer",
        tree_data,
        target_level=95,
    )

    # Basic point counts
    assert route["main_points_used"] > 40
    assert route["main_points_used"] <= 118
    assert route["ascendancy_points_used"] <= 8
    assert len(route["heatmap"]) > 50
    assert len(route["milestones"]) >= 5

    # Build main-tree adjacency (non-ascendancy nodes only)
    nodes_raw = tree_data.get("nodes", {})
    nodes: dict[int, dict] = {}
    for nid_str, nd in nodes_raw.items():
        nid = int(nd.get("id", nid_str))
        nodes[nid] = nd

    main_adj: dict[int, list[int]] = {}
    for nid, nd in nodes.items():
        if nd.get("ascendancy"):
            continue
        conns = nd.get("connections", [])
        main_adj[nid] = [
            int(c) for c in conns
            if int(c) in nodes and not nodes[int(c)].get("ascendancy")
        ]

    class_start = route["class_start"]
    allocated = route["allocated_nodes"]
    stages = route["stages"]

    # Stage main point counts are non-decreasing
    assert stages["lv25"]["main_points"] <= stages["lv50"]["main_points"]
    assert stages["lv50"]["main_points"] <= stages["lv75"]["main_points"]
    assert stages["lv75"]["main_points"] <= stages["lv95"]["main_points"]

    # Each stage's main nodes must be BFS-connected from class_start
    for stage_name in ("lv25", "lv50", "lv75", "lv95"):
        stage_node_ids = set(stages[stage_name]["main_nodes"])
        assert _is_connected(class_start, stage_node_ids, main_adj), (
            f"Stage {stage_name} main nodes are not BFS-connected from class_start"
        )


def test_pin_and_exclude_nodes(flameblast_dna, tree_data):
    route = build_passive_route(
        flameblast_dna,
        "Sorceress",
        "Chronomancer",
        tree_data,
        target_level=95,
    )

    # Pick a node to exclude: a notable from allocated_nodes (not class_start)
    nodes_raw = tree_data.get("nodes", {})
    nodes: dict[int, dict] = {}
    for nid_str, nd in nodes_raw.items():
        nid = int(nd.get("id", nid_str))
        nodes[nid] = nd

    class_start = route["class_start"]
    allocated = route["allocated_nodes"]

    # Find a notable to exclude (not class_start)
    exc_id = None
    for nid in allocated[1:]:
        nd = nodes.get(nid, {})
        if nd.get("is_notable") or nd.get("is_keystone"):
            exc_id = nid
            break

    if exc_id is None:
        pytest.skip("No notable/keystone found in allocated nodes to exclude")

    # Find a different notable to pin (within a few hops of class_start)
    # Use heatmap keys as candidates
    heatmap_keys = list(route["heatmap"].keys())
    pin_id = None
    for key in heatmap_keys:
        nid = int(key)
        if nid == exc_id or nid == class_start:
            continue
        nd = nodes.get(nid, {})
        if nd.get("is_notable") or nd.get("is_keystone"):
            # Check it's within a few hops of class_start via main adjacency
            main_adj: dict[int, list[int]] = {}
            for n_id, n_nd in nodes.items():
                if n_nd.get("ascendancy"):
                    continue
                conns = n_nd.get("connections", [])
                main_adj[n_id] = [
                    int(c) for c in conns
                    if int(c) in nodes and not nodes[int(c)].get("ascendancy")
                ]
            # BFS from class_start to find distance
            dist: dict[int, int] = {class_start: 0}
            queue: deque[int] = deque([class_start])
            while queue:
                cur = queue.popleft()
                for nb in main_adj.get(cur, []):
                    if nb not in dist:
                        dist[nb] = dist[cur] + 1
                        queue.append(nb)
            if nid in dist and dist[nid] <= 10:
                pin_id = nid
                break

    if pin_id is None:
        pytest.skip("Could not find a suitable pin node near class_start")

    # Rebuild route with pin and exclude
    route2 = build_passive_route(
        flameblast_dna,
        "Sorceress",
        "Chronomancer",
        tree_data,
        target_level=95,
        pinned_nodes=[pin_id],
        excluded_nodes=[exc_id],
    )

    assert exc_id not in route2["allocated_nodes"]
    assert pin_id in route2["allocated_nodes"]


def test_unknown_class_raises(flameblast_dna, tree_data):
    with pytest.raises(ValueError):
        build_passive_route(
            flameblast_dna,
            "NonexistentClass",
            "Chronomancer",
            tree_data,
            target_level=95,
        )
