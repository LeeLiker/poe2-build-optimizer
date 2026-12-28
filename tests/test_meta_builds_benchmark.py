"""End-to-end benchmark tests for 6 real Mobalytics / poe.ninja PoE 2 meta builds."""

from __future__ import annotations

from collections import deque
import json
from pathlib import Path

import pytest

from backend.live_economy import EconomyIndex, load_economy_cache
from backend.optimizer.recommender import recommend_upgrades
from backend.planner.pob_exporter import generate_full_plan
from backend.planner.skill_dna import analyze_skill_kit
from backend.pob_data.compiler import load_compiled_data
from backend.pob_engine import PoB2Engine, enrich_with_pob_deltas
from backend.pob_parser import decode_pob_code, parse_build
from backend.poe2db_links import poe2db_url

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
COMPILED_DIR = DATA_DIR / "compiled"
ECONOMY_CACHE = DATA_DIR / "economy_cache.json"
SKILL_CATALOG_PATH = COMPILED_DIR / "skill_catalog.json"

META_BUILDS = [
    ("Lightning Arrow", "Ranger", "Deadeye", "life"),
    ("Spark", "Sorceress", "Stormweaver", "es"),
    ("Ice Nova", "Sorceress", "Stormweaver", "es"),
    ("Ice Strike", "Monk", "Invoker", "life"),
    ("Rolling Slam", "Warrior", "Titan", "life"),
    ("Flameblast", "Sorceress", "Chronomancer", "es"),
]


@pytest.fixture(scope="module")
def compiled_data():
    if not (COMPILED_DIR / "tree_1_0.json").is_file():
        pytest.skip("Compiled PoB2 tree not found")
    return load_compiled_data(COMPILED_DIR)


@pytest.fixture(scope="module")
def economy_index():
    if not ECONOMY_CACHE.is_file():
        pytest.skip("data/economy_cache.json not found")
    return EconomyIndex(load_economy_cache(ECONOMY_CACHE))


@pytest.fixture(scope="module")
def skill_catalog():
    if not SKILL_CATALOG_PATH.is_file():
        pytest.skip("skill_catalog.json not found")
    return json.loads(SKILL_CATALOG_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def engine():
    eng = PoB2Engine()
    try:
        yield eng
    finally:
        eng.close()


def _build_adj(tree: dict) -> dict[int, set[int]]:
    adj: dict[int, set[int]] = {}
    for k, nd in (tree.get("nodes") or {}).items():
        u = int(k)
        adj.setdefault(u, set())
        for nb in nd.get("connections") or []:
            v = int(nb)
            adj[u].add(v)
            adj.setdefault(v, set()).add(u)
    return adj


def _is_connected(node_ids: set[int], adj: dict[int, set[int]]) -> bool:
    if not node_ids:
        return True
    root = next(iter(node_ids))
    vis = {root}
    q = deque([root])
    while q:
        u = q.popleft()
        for v in adj.get(u, ()):
            if v in node_ids and v not in vis:
                vis.add(v)
                q.append(v)
    return len(vis) == len(node_ids)


@pytest.mark.parametrize(
    ("skill", "expected_asc"),
    [
        ("Ice Nova", "Stormweaver"),
        ("Spark", "Stormweaver"),
        ("Lightning Arrow", "Deadeye"),
        ("Ice Strike", "Invoker"),
        ("Rolling Slam", "Titan"),
    ],
)
def test_meta_skill_default_ascendancy_affinity(skill, expected_asc, compiled_data, skill_catalog):
    kit = analyze_skill_kit(skill, [], skill_catalog, compiled_data["tree"])
    top_asc = kit["recommended_ascendancies"][0]["ascendancy"]
    assert top_asc == expected_asc, f"{skill}: expected {expected_asc}, got {kit['recommended_ascendancies']}"


@pytest.mark.parametrize(("skill", "cls_name", "asc_name", "def_kind"), META_BUILDS)
def test_meta_builds_pob2_auto_optimized_and_connected(
    skill, cls_name, asc_name, def_kind, compiled_data, economy_index, skill_catalog, engine
):
    if not engine.available:
        pytest.skip("PoB2 LuaJIT engine unavailable")

    plan = generate_full_plan(
        main_skill=skill,
        secondary_skills=[],
        catalog=skill_catalog,
        compiled_data=compiled_data,
        economy_index=economy_index,
        engine=engine,
        class_name=cls_name,
        ascendancy=asc_name,
        target_level=95,
        use_pob_engine=True,
    )
    tree = compiled_data["tree"]
    nodes = tree["nodes"]
    adj = _build_adj(tree)
    for st in ("lv25", "lv50", "lv75", "lv95"):
        m_nodes = {int(n) for n in plan["route"]["stages"][st]["main_nodes"]}
        assert _is_connected(m_nodes, adj), f"{skill} stage {st} is disconnected"

    if def_kind == "life":
        ks_names = {
            nodes[str(n)]["name"]
            for n in plan["route"]["stages"]["lv95"]["main_nodes"]
            if (nodes.get(str(n)) or {}).get("is_keystone")
        }
        assert "Chaos Inoculation" not in ks_names

    pb = plan.get("pob_baseline") or {}
    assert float(pb.get("dps") or 0.0) > 400.0
    assert (plan.get("optimization_summary") or {}).get("pob_optimized") is True

    # Re-open exported code in Optimizer and confirm auto-optimization minimized swaps!
    parsed = parse_build(plan["export_code"])
    opt = recommend_upgrades(parsed, compiled_data, economy_index, mode="balanced", max_budget_div=None, max_hops=3)
    enrich_with_pob_deltas(parsed["raw_xml"], opt, compiled_data, "balanced", engine)
    # After up to 3 rounds of auto-swap optimization, total swaps remaining should drop sharply.
    assert len(opt.get("passive_swaps") or []) <= 2


def test_poe2db_urls_and_pob_decoder():
    assert poe2db_url("Lightning Arrow") == "https://poe2db.tw/us/Lightning_Arrow"
    assert poe2db_url("Uncut Skill Gem (Level 20)") == "https://poe2db.tw/us/Uncut_Skill_Gem"
    assert poe2db_url("", kind="passive_tree") == "https://poe2db.tw/us/Passive_Skill_Tree"

    called: list[str] = []

    def fake_get(url: str) -> str:
        called.append(url)
        return "<PathOfBuilding2/>"

    xml = decode_pob_code("https://poe2db.tw/pob/abc123", http_get=fake_get)
    assert called == ["https://poe2db.tw/pob/abc123/raw"]
    assert "<PathOfBuilding2" in xml
