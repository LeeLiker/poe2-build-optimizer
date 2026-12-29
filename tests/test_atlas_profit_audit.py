"""
Audit test suite for compute_atlas_profit engine.

Verifies the calibrated, itemized compute_atlas_profit engine in
backend/economy_studio/market_service.py against live data/economy_cache.json.
"""

import math
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
cache_path = ROOT / "data" / "economy_cache.json"

EXPECTED_STRATEGY_IDS = {
    "breach_juicing",
    "delirium_emotions",
    "ritual_omens",
    "trial_of_chaos",
    "trial_of_sekhemas",
    "expedition_essence",
    "citadel_boss_rush",
    "conquerors_castle_rush",
    "city_expedition_grand",
}

VALID_UNIT_LABELS = {"map", "run"}
VALID_VARIANCE_LEVELS = {"Low", "Medium", "High"}


@pytest.fixture(scope="module")
def idx():
    """Load economy index from cache, skip module if cache missing."""
    if not cache_path.exists():
        pytest.skip(f"economy_cache.json not found at {cache_path}")
    from backend.live_economy import EconomyIndex, load_economy_cache

    data = load_economy_cache(str(cache_path))
    return EconomyIndex(data)


@pytest.fixture(scope="module")
def res(idx):
    """Compute atlas profit at default settings."""
    from backend.economy_studio.market_service import compute_atlas_profit

    return compute_atlas_profit(idx, maps_per_hour=12.0, tablet_tier="mid")


class TestAtlasProfitAllStrategiesAndMetadata:
    """Test 1: Verify all 9 strategies (incl. 1.0 Conquerors & Expedition) exist with correct metadata."""

    def test_atlas_profit_all_7_strategies_and_metadata(self, res):
        strategies = res["strategies"]
        assert len(strategies) == 9, f"Expected 9 strategies, got {len(strategies)}"

        ids = {s["id"] for s in strategies}
        assert ids == EXPECTED_STRATEGY_IDS, (
            f"Strategy IDs mismatch.\nExpected: {EXPECTED_STRATEGY_IDS}\nGot: {ids}"
        )

        for s in strategies:
            sid = s["id"]

            # Non-empty string fields
            assert isinstance(s["icon"], str) and len(s["icon"]) > 0, (
                f"{sid}: icon is empty or not a string"
            )
            assert isinstance(s["name"], str) and len(s["name"]) > 0, (
                f"{sid}: name is empty or not a string"
            )
            assert isinstance(s["sample_note"], str) and len(s["sample_note"]) > 0, (
                f"{sid}: sample_note is empty or not a string"
            )
            assert isinstance(s["data_source"], str) and len(s["data_source"]) > 0, (
                f"{sid}: data_source is empty or not a string"
            )

            # unit_label validation
            assert s["unit_label"] in VALID_UNIT_LABELS, (
                f"{sid}: unit_label '{s['unit_label']}' not in {VALID_UNIT_LABELS}"
            )

            # variance_level validation
            assert s["variance_level"] in VALID_VARIANCE_LEVELS, (
                f"{sid}: variance_level '{s['variance_level']}' not in {VALID_VARIANCE_LEVELS}"
            )

            # runs_per_hour > 0
            assert s["runs_per_hour"] > 0, (
                f"{sid}: runs_per_hour must be > 0, got {s['runs_per_hour']}"
            )

        # Top-level methodology is non-empty string
        methodology = res["methodology"]
        assert isinstance(methodology, str) and len(methodology) > 0, (
            "Top-level methodology must be a non-empty string"
        )

        # Trials have unit_label == "run" and runs_per_hour < 12.0
        trial_ids = {"trial_of_chaos", "trial_of_sekhemas"}
        for s in strategies:
            if s["id"] in trial_ids:
                assert s["unit_label"] == "run", (
                    f"{s['id']}: trial strategies must have unit_label='run', "
                    f"got '{s['unit_label']}'"
                )
                assert s["runs_per_hour"] < 12.0, (
                    f"{s['id']}: trial runs_per_hour must be < 12.0, "
                    f"got {s['runs_per_hour']}"
                )


class TestAtlasProfitExactBreakdownMath:
    """Test 2: Verify exact breakdown math for all strategies across tiers."""

    @pytest.mark.parametrize("tier", ["alch_go", "mid", "juiced"])
    def test_atlas_profit_exact_breakdown_math(self, idx, tier):
        from backend.economy_studio.market_service import compute_atlas_profit

        result = compute_atlas_profit(idx, maps_per_hour=12.0, tablet_tier=tier)
        strategies = result["strategies"]
        ex_per_div = result["rates"]["ex_per_div"]

        assert ex_per_div > 0, f"ex_per_div must be > 0, got {ex_per_div}"

        for s in strategies:
            sid = s["id"]

            # Validate each row in cost_breakdown and drop_breakdown
            for row in s["cost_breakdown"]:
                assert row["unit_ex"] > 0, (
                    f"{sid} cost_breakdown row '{row['name']}': unit_ex must be > 0"
                )
                assert row["qty_per_run"] > 0, (
                    f"{sid} cost_breakdown row '{row['name']}': qty_per_run must be > 0"
                )
                assert isinstance(row["icon"], str) and len(row["icon"]) > 0, (
                    f"{sid} cost_breakdown row '{row['name']}': icon must be non-empty"
                )
                assert abs(row["total_ex"] - row["qty_per_run"] * row["unit_ex"]) < 0.05, (
                    f"{sid} cost_breakdown row '{row['name']}': "
                    f"total_ex ({row['total_ex']}) != qty_per_run * unit_ex "
                    f"({row['qty_per_run'] * row['unit_ex']})"
                )

            for row in s["drop_breakdown"]:
                assert row["unit_ex"] > 0, (
                    f"{sid} drop_breakdown row '{row['name']}': unit_ex must be > 0"
                )
                assert row["qty_per_run"] > 0, (
                    f"{sid} drop_breakdown row '{row['name']}': qty_per_run must be > 0"
                )
                assert isinstance(row["icon"], str) and len(row["icon"]) > 0, (
                    f"{sid} drop_breakdown row '{row['name']}': icon must be non-empty"
                )
                assert abs(row["total_ex"] - row["qty_per_run"] * row["unit_ex"]) < 0.05, (
                    f"{sid} drop_breakdown row '{row['name']}': "
                    f"total_ex ({row['total_ex']}) != qty_per_run * unit_ex "
                    f"({row['qty_per_run'] * row['unit_ex']})"
                )

            # Sum of cost_breakdown totals == cost_per_map_ex
            cost_sum = sum(r["total_ex"] for r in s["cost_breakdown"])
            assert abs(cost_sum - s["cost_per_map_ex"]) < 0.05, (
                f"{sid}: sum(cost_breakdown total_ex)={cost_sum} != "
                f"cost_per_map_ex={s['cost_per_map_ex']}"
            )

            # Sum of drop_breakdown totals == gross_per_map_ex
            drop_sum = sum(r["total_ex"] for r in s["drop_breakdown"])
            assert abs(drop_sum - s["gross_per_map_ex"]) < 0.05, (
                f"{sid}: sum(drop_breakdown total_ex)={drop_sum} != "
                f"gross_per_map_ex={s['gross_per_map_ex']}"
            )

            # net_per_map_ex == gross_per_map_ex - cost_per_map_ex
            expected_net = s["gross_per_map_ex"] - s["cost_per_map_ex"]
            assert abs(expected_net - s["net_per_map_ex"]) < 0.05, (
                f"{sid}: gross - cost = {expected_net} != "
                f"net_per_map_ex = {s['net_per_map_ex']}"
            )

            # div_per_hour == (net_per_map_ex * runs_per_hour) / ex_per_div
            expected_div_hr = (s["net_per_map_ex"] * s["runs_per_hour"]) / ex_per_div
            assert abs(s["div_per_hour"] - expected_div_hr) < 0.05, (
                f"{sid}: div_per_hour={s['div_per_hour']} != "
                f"expected={expected_div_hr}"
            )

            # key_drops has exactly 3 entries
            assert len(s["key_drops"]) == 3, (
                f"{sid}: key_drops must have exactly 3 entries, got {len(s['key_drops'])}"
            )


class TestAtlasProfitRealisticBoundsAndSorting:
    """Test 3: Verify realistic bounds and sorting at default settings."""

    def test_atlas_profit_realistic_bounds_and_sorting(self, res):
        strategies = res["strategies"]

        # Strategies sorted descending by div_per_hour
        div_values = [s["div_per_hour"] for s in strategies]
        for i in range(len(div_values) - 1):
            assert div_values[i] >= div_values[i + 1], (
                f"Strategies not sorted descending by div_per_hour: "
                f"index {i} has {div_values[i]}, index {i+1} has {div_values[i+1]}"
            )

        # Every strategy has 0.5 <= div_per_hour <= 35.0
        for s in strategies:
            assert 0.5 <= s["div_per_hour"] <= 35.0, (
                f"{s['id']}: div_per_hour={s['div_per_hour']} outside [0.5, 35.0]"
            )

        # trial_of_chaos has no placeholder "Soul Core" with missing icon
        trial_chaos = next(s for s in strategies if s["id"] == "trial_of_chaos")
        for row in trial_chaos["cost_breakdown"] + trial_chaos["drop_breakdown"]:
            if "Soul Core" in row.get("name", ""):
                assert isinstance(row["icon"], str) and len(row["icon"]) > 0, (
                    f"trial_of_chaos: 'Soul Core' row has missing/empty icon"
                )

        # trial_of_sekhemas does NOT reference "Raven-Touched Shard"
        trial_sekhemas = next(s for s in strategies if s["id"] == "trial_of_sekhemas")
        all_rows = trial_sekhemas["cost_breakdown"] + trial_sekhemas["drop_breakdown"]
        for row in all_rows:
            assert "Raven-Touched Shard" not in row.get("name", ""), (
                f"trial_of_sekhemas: should NOT reference 'Raven-Touched Shard', "
                f"found in row '{row['name']}'"
            )


class TestAtlasProfitSpeedAndTierScaling:
    """Test 4: Verify speed scaling and tier cost/gross ordering."""

    def test_atlas_profit_speed_and_tier_scaling(self, idx):
        from backend.economy_studio.market_service import compute_atlas_profit

        # Speed scaling: maps_per_hour=24.0 yields ~2.0x div_per_hour vs 12.0
        res_12 = compute_atlas_profit(idx, maps_per_hour=12.0, tablet_tier="mid")
        res_24 = compute_atlas_profit(idx, maps_per_hour=24.0, tablet_tier="mid")

        strategies_12 = {s["id"]: s for s in res_12["strategies"]}
        strategies_24 = {s["id"]: s for s in res_24["strategies"]}

        for sid in EXPECTED_STRATEGY_IDS:
            div_12 = strategies_12[sid]["div_per_hour"]
            div_24 = strategies_24[sid]["div_per_hour"]

            if div_12 > 0:
                ratio = div_24 / div_12
                assert 1.9 <= ratio <= 2.1, (
                    f"{sid}: speed scaling ratio is {ratio:.4f}, expected 1.9-2.1. "
                    f"div/hr at 12 mph={div_12}, at 24 mph={div_24}"
                )

        # Tier scaling for breach_juicing:
        # juiced cost > mid cost > alch_go cost
        # juiced gross > mid gross > alch_go gross
        res_alch = compute_atlas_profit(idx, maps_per_hour=12.0, tablet_tier="alch_go")
        res_mid = compute_atlas_profit(idx, maps_per_hour=12.0, tablet_tier="mid")
        res_juiced = compute_atlas_profit(idx, maps_per_hour=12.0, tablet_tier="juiced")

        breach_alch = next(s for s in res_alch["strategies"] if s["id"] == "breach_juicing")
        breach_mid = next(s for s in res_mid["strategies"] if s["id"] == "breach_juicing")
        breach_juiced = next(s for s in res_juiced["strategies"] if s["id"] == "breach_juicing")

        # Cost ordering: juiced > mid > alch_go
        assert breach_juiced["cost_per_map_ex"] > breach_mid["cost_per_map_ex"], (
            f"breach_juicing: juiced cost ({breach_juiced['cost_per_map_ex']}) should be > "
            f"mid cost ({breach_mid['cost_per_map_ex']})"
        )
        assert breach_mid["cost_per_map_ex"] > breach_alch["cost_per_map_ex"], (
            f"breach_juicing: mid cost ({breach_mid['cost_per_map_ex']}) should be > "
            f"alch_go cost ({breach_alch['cost_per_map_ex']})"
        )

        # Gross ordering: juiced > mid > alch_go
        assert breach_juiced["gross_per_map_ex"] > breach_mid["gross_per_map_ex"], (
            f"breach_juicing: juiced gross ({breach_juiced['gross_per_map_ex']}) should be > "
            f"mid gross ({breach_mid['gross_per_map_ex']})"
        )
        assert breach_mid["gross_per_map_ex"] > breach_alch["gross_per_map_ex"], (
            f"breach_juicing: mid gross ({breach_mid['gross_per_map_ex']}) should be > "
            f"alch_go gross ({breach_alch['gross_per_map_ex']})"
        )
