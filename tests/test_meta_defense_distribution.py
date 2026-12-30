"""TASK-MD02: Verify the passive defense-node classifier and meta15 benchmark integrity.

Tests `classify_tree_nodes` (loaded from run_meta15_planner_vs_optimizer.py) on
synthetic edge cases and real tree_1_0.json nodes, plus schema/parity checks on
the latest meta15_* benchmark JSONs.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = REPO_ROOT / "data" / "isolated_benchmarks"
TREE_PATH = REPO_ROOT / "data" / "compiled" / "tree_1_0.json"

RATIO_KEYS = (
    "mana_regen", "mana_total", "energy_shield", "armour",
    "evasion", "life", "offense", "attribute_travel",
)
CATEGORY_KEYS = RATIO_KEYS + ("resistances_mitigation", "other_utility")
EXCL_PCT_KEYS = (
    "defense_only_pct", "offense_only_pct", "hybrid_off_def_pct",
    "mana_utility_pct", "attribute_travel_pct", "other_pct",
)


def _load_classifier_module() -> Any:
    """Load run_meta15_planner_vs_optimizer.py by file path and return it."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    script = BENCH_DIR / "run_meta15_planner_vs_optimizer.py"
    spec = importlib.util.spec_from_file_location("run_meta15_planner_vs_optimizer", script)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_mod = _load_classifier_module()
classify_tree_nodes = _mod.classify_tree_nodes


def _latest_run_dir() -> Path | None:
    """Return the latest run folder containing meta15_pob_comparison_*.json."""
    folders = sorted(
        (p for p in BENCH_DIR.iterdir() if p.is_dir() and any(p.glob("meta15_pob_comparison_*.json"))),
        key=lambda p: p.name,
        reverse=True,
    )
    return folders[0] if folders else None


def _load_latest(pattern: str) -> dict[str, Any]:
    """Load the newest JSON matching `pattern` from the latest run folder."""
    run_dir = _latest_run_dir()
    if run_dir is None:
        pytest.skip("No meta15 run folder found under data/isolated_benchmarks")
    matches = sorted(run_dir.glob(pattern))
    if not matches:
        pytest.skip(f"Missing {pattern} in latest run folder {run_dir.name}")
    return json.loads(matches[0].read_text(encoding="utf-8"))


def _synth(nid: int, stats: list[str], **extra: Any) -> dict[str, Any]:
    node: dict[str, Any] = {"id": nid, "name": f"Synthetic {nid}", "stats": stats,
                            "is_notable": False, "is_attribute": False}
    node.update(extra)
    return node


def test_classify_armour_break_is_offense_not_armour() -> None:
    res = classify_tree_nodes([1], {"1": _synth(1, ["20% increased Armour Break"])})
    assert res["categories"]["offense"]["count"] == 1
    assert res["categories"]["armour"]["count"] == 0
    res2 = classify_tree_nodes([2], {"2": _synth(2, ["15% increased Armour"])})
    assert res2["categories"]["armour"]["count"] == 1
    assert res2["categories"]["offense"]["count"] == 0


def test_classify_mana_regen_and_total() -> None:
    res = classify_tree_nodes([1], {"1": _synth(1, ["25% increased Mana Regeneration Rate"])})
    assert res["categories"]["mana_regen"]["count"] == 1
    assert res["categories"]["mana_total"]["count"] == 1
    res2 = classify_tree_nodes([2], {"2": _synth(2, ["12% increased maximum Mana"])})
    assert res2["categories"]["mana_regen"]["count"] == 0
    assert res2["categories"]["mana_total"]["count"] == 1


def test_classify_es_evasion_life_and_buckets_sum_100() -> None:
    nodes = {
        "1": _synth(1, ["+30 to maximum Energy Shield"]),
        "2": _synth(2, ["+25% increased Evasion Rating"]),
        "3": _synth(3, ["+15 to maximum Life"]),
        "4": _synth(4, ["+20 to maximum Energy Shield", "20% increased Spell Damage"]),
        "5": _synth(5, ["+10 to all Attributes"], is_attribute=True),
        "6": _synth(6, ["+10 to Intelligence"], classes_start=["Witch"]),
    }
    res = classify_tree_nodes([1, 2, 3, 4, 5, 6], nodes)
    assert res["total_main_nodes"] == 5  # classes_start node excluded
    cats = res["categories"]
    assert cats["energy_shield"]["count"] == 2
    assert cats["evasion"]["count"] == 1
    assert cats["life"]["count"] == 1
    assert cats["offense"]["count"] == 1
    assert cats["attribute_travel"]["count"] == 1
    excl = res["exclusive_buckets"]
    assert excl["counts"]["defense_only"] == 3
    assert excl["counts"]["hybrid_off_def"] == 1
    assert excl["counts"]["attribute_travel"] == 1
    assert sum(excl[k] for k in EXCL_PCT_KEYS) == pytest.approx(100.0, abs=0.05)


def test_classify_real_tree_nodes() -> None:
    tree = json.loads(TREE_PATH.read_text(encoding="utf-8"))
    nodes_map: dict[str, Any] = tree["nodes"]
    picked: list[int] = []
    for nid in nodes_map:
        nd = nodes_map[nid]
        if nd.get("classes_start") or nd.get("ascendancy"):
            continue
        picked.append(int(nid))
        if len(picked) == 40:
            break
    res = classify_tree_nodes(picked, nodes_map)
    assert res["total_main_nodes"] == 40
    for key in CATEGORY_KEYS:
        assert key in res["categories"]
        pct = res["categories"][key]["pct"]
        assert 0.0 <= pct <= 100.0
    excl = res["exclusive_buckets"]
    assert sum(excl[k] for k in EXCL_PCT_KEYS) == pytest.approx(100.0, abs=0.05)


def test_meta15_input_metadata_and_sources() -> None:
    meta = _load_latest("meta15_poeninja_mobalytics_*.json")
    assert meta["builds_count"] == 15
    assert len(meta["builds"]) == 15
    assert meta.get("generated_at_utc")
    assert meta.get("generated_at_local")
    sources = {b.get("source") for b in meta["builds"]}
    assert "poe.ninja" in sources
    assert "mobalytics.gg" in sources
    skills = {b.get("skill") for b in meta["builds"]}
    assert len(skills) == 15


def test_meta15_pob_validity_and_connectivity() -> None:
    for pattern in ("meta15_skill_planner_*.json", "meta15_optimizer_*.json"):
        data = _load_latest(pattern)
        results = data["results"]
        assert len(results) == 15, pattern
        for build in results:
            assert build["pob"]["dps"] > 0, (pattern, build["id"])
            assert build["pob"]["ehp"] > 0, (pattern, build["id"])
            assert build["main_connected"] is True, (pattern, build["id"])


def test_meta15_optimizer_no_regression_and_budget() -> None:
    comp = _load_latest("meta15_pob_comparison_*.json")
    per_build = comp["per_build"]
    assert len(per_build) == 15
    for build in per_build:
        assert build["optimizer_pts"] <= build["planner_pts"], build["id"]
        composite = build["dps_delta_pct"] + 0.8 * build["ehp_delta_pct"]
        assert composite >= -0.1, build["id"]


def test_meta15_ratio_schema_and_archetypes() -> None:
    comp = _load_latest("meta15_pob_comparison_*.json")
    by_arch = comp["by_archetype"]
    for arch in ("es_ci", "life_evasion", "life_armour", "overall"):
        assert arch in by_arch
        assert by_arch[arch]["count"] > 0
        for variant in ("skill_planner", "optimizer"):
            ratios = by_arch[arch][variant]
            for key in RATIO_KEYS:
                for suffix in ("_pct", "_notable_pct"):
                    val = ratios[f"{key}{suffix}"]
                    assert 0.0 <= val <= 100.0, (arch, variant, key, suffix)