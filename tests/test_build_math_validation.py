"""
Deep mathematical & progression validation tests for the calibrated PoE 2 stat scoring,
stage-aware offense-first Skill Planner, and Ready-Build Optimizer.
"""

import json
from pathlib import Path

import pytest

from backend.live_economy import EconomyIndex, load_economy_cache
from backend.optimizer.profile import score_stat_lines
from backend.planner.pob_exporter import generate_full_plan
from backend.planner.skill_dna import analyze_skill_kit
from backend.pob_data.compiler import load_compiled_data
from backend.pob_engine import PoB2Engine

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
COMPILED_TREE_PATH = PROJECT_ROOT / "data" / "compiled" / "tree_1_0.json"
ECONOMY_CACHE_PATH = PROJECT_ROOT / "data" / "economy_cache.json"

# ---------------------------------------------------------------------------
# Skip helpers
# ---------------------------------------------------------------------------
requires_compiled_data = pytest.mark.skipif(
    not COMPILED_TREE_PATH.exists(),
    reason=f"Compiled tree data missing: {COMPILED_TREE_PATH}",
)
requires_economy_cache = pytest.mark.skipif(
    not ECONOMY_CACHE_PATH.exists(),
    reason=f"Economy cache missing: {ECONOMY_CACHE_PATH}",
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def compiled_data():
    """Load compiled tree/passive data; skip if file missing."""
    if not COMPILED_TREE_PATH.exists():
        pytest.skip(f"Compiled tree data not available: {COMPILED_TREE_PATH}")
    return load_compiled_data(COMPILED_TREE_PATH.parent)


@pytest.fixture(scope="module")
def economy_index():
    """Load live economy index; skip if cache missing."""
    if not ECONOMY_CACHE_PATH.exists():
        pytest.skip(f"Economy cache not available: {ECONOMY_CACHE_PATH}")
    return EconomyIndex(load_economy_cache(ECONOMY_CACHE_PATH))


@pytest.fixture(scope="module")
def skill_catalog():
    """Load compiled skill catalog JSON."""
    catalog_path = COMPILED_TREE_PATH.parent / "skill_catalog.json"
    if not catalog_path.exists():
        pytest.skip(f"skill_catalog.json not found: {catalog_path}")
    return json.loads(catalog_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def engine():
    """Instantiate PoB2Engine; yield and close."""
    eng = PoB2Engine()
    yield eng
    try:
        eng.close()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Test 1: Profile scores for previously missed PoE2 meta notables
# ---------------------------------------------------------------------------
@requires_compiled_data
def test_profile_scores_previously_missed_poe2_meta_notables(
    compiled_data, skill_catalog
):
    """
    Validate that the stat scoring engine correctly evaluates real PoE2 notables:
    - Meta notables (Ruin, Roil, Master of Hexes, Hindered Capabilities) score > 0
    - Ruin (pure offense) scores STRICTLY HIGHER than Pure Energy and Melding
    - Conditional junk notables score == 0
    - Fire-only notable (Firestarter) scores == 0 on pure Cold Ice Nova
    """
    # Derive Ice Nova stat weights
    skill_analysis = analyze_skill_kit("Ice Nova", [], skill_catalog, compiled_data["tree"])
    stat_weights = skill_analysis["dna"]["stat_weights"]

    # Build a lookup of notable nodes by name from the tree
    tree_nodes = compiled_data["tree"]["nodes"]
    notable_lookup = {}
    if isinstance(tree_nodes, dict):
        for node_id, node_data in tree_nodes.items():
            name = node_data.get("name", "")
            if name:
                notable_lookup[name] = node_data
    elif isinstance(tree_nodes, list):
        for node_data in tree_nodes:
            name = node_data.get("name", "")
            if name:
                notable_lookup[name] = node_data

    # Helper to score a notable by name
    def score_notable(notable_name):
        node = notable_lookup.get(notable_name)
        if node is None:
            # If the notable doesn't exist in the tree, skip this check
            return None
        # Extract stat lines from the node
        stat_lines = node.get("stats", node.get("stat_lines", node.get("mods", [])))
        if isinstance(stat_lines, str):
            stat_lines = [stat_lines]
        return float(score_stat_lines(stat_lines, stat_weights)["total"])

    # --- Meta notables must ALL score > 0 ---
    meta_notables = ["Ruin", "Roil", "Master of Hexes", "Hindered Capabilities"]
    for notable_name in meta_notables:
        score = score_notable(notable_name)
        if score is not None:
            assert score > 0, (
                f"Meta notable '{notable_name}' should score > 0 for Ice Nova, got {score}"
            )

    # --- Ruin (pure offense) must score STRICTLY HIGHER than Pure Energy and Melding ---
    ruin_score = score_notable("Ruin")
    pure_energy_score = score_notable("Pure Energy")
    melding_score = score_notable("Melding")

    if ruin_score is not None and pure_energy_score is not None:
        assert ruin_score > pure_energy_score, (
            f"Ruin ({ruin_score}) must score STRICTLY HIGHER than Pure Energy ({pure_energy_score})"
        )
    if ruin_score is not None and melding_score is not None:
        assert ruin_score > melding_score, (
            f"Ruin ({ruin_score}) must score STRICTLY HIGHER than Melding ({melding_score})"
        )

    # --- Conditional junk notables must score == 0 ---
    junk_notables = ["Sacrificial Blood", "Scales of the Wyvern", "Empowering Remains"]
    for notable_name in junk_notables:
        score = score_notable(notable_name)
        if score is not None:
            assert score == 0, (
                f"Conditional junk notable '{notable_name}' should score == 0 for Ice Nova, got {score}"
            )

    # --- Fire-only notable Firestarter (Flammability Magnitude) must score == 0 on pure Cold Ice Nova ---
    firestarter_score = score_notable("Firestarter")
    if firestarter_score is not None:
        assert firestarter_score == 0, (
            f"Fire-only notable 'Firestarter' should score == 0 on pure Cold Ice Nova, got {firestarter_score}"
        )


# ---------------------------------------------------------------------------
# Test 2: Meta builds Lv25 offense-first and Lv95 balanced
# ---------------------------------------------------------------------------
@requires_compiled_data
@requires_economy_cache
@pytest.mark.parametrize(
    "skill,cls_name,asc_name,min_dps",
    [
        ("Ice Nova", "Sorceress", "Stormweaver", 1500.0),
        ("Spark", "Sorceress", "Stormweaver", 1500.0),
        ("Flameblast", "Sorceress", "Chronomancer", 1500.0),
        ("Lightning Arrow", "Ranger", "Deadeye", 3000.0),
        ("Ice Strike", "Monk", "Invoker", 5000.0),
        ("Rolling Slam", "Warrior", "Titan", 3000.0),
    ],
)
def test_meta_builds_lv25_offense_first_and_lv95_balanced(
    compiled_data,
    economy_index,
    skill_catalog,
    engine,
    skill,
    cls_name,
    asc_name,
    min_dps,
):
    """
    Validate that generated plans exhibit:
    - Lv25: offense-first allocation (>= 60% offense, >= 2 offense notables)
    - Lv95: genuinely balanced (45-85% offense, >= 2 defense notables)
    - DPS meets minimum threshold
    - Ice Nova specifically excludes conditional junk notables
    """
    if not engine.available:
        pytest.skip("PoB2Engine not available (PoE2 Path of Building not installed)")

    plan = generate_full_plan(
        skill,
        [],
        skill_catalog,
        compiled_data,
        economy_index,
        engine=engine,
        class_name=cls_name,
        ascendancy=asc_name,
        target_level=95,
        use_pob_engine=True,
    )

    # --- Stage balance assertions ---
    sb = plan["route"]["stage_balance"]

    # Lv25 must be offense-first
    assert sb["lv25"]["offense_pct"] >= 60, (
        f"{skill}: Lv25 offense_pct should be >= 60, got {sb['lv25']['offense_pct']}"
    )
    assert sb["lv25"]["offense_notables"] >= 2, (
        f"{skill}: Lv25 should have >= 2 offense notables, got {sb['lv25']['offense_notables']}"
    )

    # Lv95 must be genuinely balanced
    assert 45 <= sb["lv95"]["offense_pct"] <= 85, (
        f"{skill}: Lv95 offense_pct should be between 45-85, got {sb['lv95']['offense_pct']}"
    )
    assert sb["lv95"]["defense_notables"] >= 2, (
        f"{skill}: Lv95 should have >= 2 defense notables, got {sb['lv95']['defense_notables']}"
    )

    # --- DPS assertion ---
    actual_dps = float(plan["pob_baseline"]["dps"])
    assert actual_dps >= min_dps, (
        f"{skill}: DPS {actual_dps} is below minimum threshold {min_dps}"
    )

    # --- Ice Nova specific: no conditional junk notables allocated ---
    if skill == "Ice Nova":
        forbidden_notables = {
            "Sacrificial Blood",
            "Scales of the Wyvern",
            "Warding Fetish",
            "Empowering Remains",
            "Firestarter",
        }
        # Extract allocated notable names from the plan
        allocated_notables = set()
        route_nodes = plan.get("route", {}).get("nodes", plan.get("route", {}).get("allocated", []))
        if isinstance(route_nodes, list):
            for node in route_nodes:
                if isinstance(node, dict):
                    name = node.get("name", node.get("notable", ""))
                    if name:
                        allocated_notables.add(name)
                elif isinstance(node, str):
                    allocated_notables.add(node)
        elif isinstance(route_nodes, dict):
            for node_id, node_data in route_nodes.items():
                if isinstance(node_data, dict):
                    name = node_data.get("name", node_data.get("notable", ""))
                    if name:
                        allocated_notables.add(name)

        found_forbidden = allocated_notables & forbidden_notables
        assert not found_forbidden, (
            f"Ice Nova plan should NOT allocate junk notables {found_forbidden}, "
            f"but found: {found_forbidden}"
        )
