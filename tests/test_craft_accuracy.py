"""
tests/test_craft_accuracy.py

Tests real PoE 2 Craft Planner accuracy against data/economy_cache.json.
Skips gracefully if the economy cache is missing.
"""

import os
import json
import pytest
from pathlib import Path

from backend.live_economy import EconomyIndex, load_economy_cache
from backend.economy_studio.craft_ev import calc_craft_ev, estimate_rare_craft_vs_buy
from backend.economy_studio.market_service import scan_profitable_crafts

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

ECONOMY_CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "economy_cache.json"


@pytest.fixture(scope="module")
def idx():
    """Load the economy index from cache, or skip the entire module if missing."""
    if not ECONOMY_CACHE_PATH.exists():
        pytest.skip(f"Economy cache not found at {ECONOMY_CACHE_PATH}")
    try:
        cache = load_economy_cache(str(ECONOMY_CACHE_PATH))
    except Exception as exc:
        pytest.skip(f"Failed to load economy cache: {exc}")
    if cache is None:
        pytest.skip("Economy cache loaded as None")
    index = EconomyIndex(cache)
    return index


@pytest.fixture(scope="module")
def scanned_routes(idx):
    """Scan profitable crafts once for the module."""
    routes = scan_profitable_crafts(idx, fee_rate=0.02)
    if not routes:
        pytest.skip("scan_profitable_crafts returned no routes")
    return routes


# ---------------------------------------------------------------------------
# Test 1: Probabilities and EV match
# ---------------------------------------------------------------------------

class TestCraftScannerProbabilitiesAndEVMatch:
    """Verify that craft scanner probabilities sum to 1.0 and EV calculations are consistent."""

    def test_craft_scanner_probabilities_and_ev_match(self, idx, scanned_routes):
        for route in scanned_routes:
            outcomes = route["outcomes"]

            # Probabilities must sum to ~1.0
            prob_sum = sum(o["prob"] for o in outcomes)
            assert abs(prob_sum - 1.0) < 0.005, (
                f"Route '{route.get('name', '?')}' outcomes probabilities sum to {prob_sum}, "
                f"expected ~1.0"
            )

            # Recompute EV and compare
            ev = calc_craft_ev(route["inputs"], route["outcomes"], fee_rate=0.02)

            assert route["total_cost_ex"] == pytest.approx(ev["total_cost_ex"], abs=0.01), (
                f"Route '{route.get('name', '?')}' total_cost_ex mismatch: "
                f"route={route['total_cost_ex']}, recomputed={ev['total_cost_ex']}"
            )
            assert route["expected_value_ex"] == pytest.approx(ev["expected_value_ex"], abs=0.01), (
                f"Route '{route.get('name', '?')}' expected_value_ex mismatch: "
                f"route={route['expected_value_ex']}, recomputed={ev['expected_value_ex']}"
            )
            assert route["net_profit_ex"] == pytest.approx(ev["net_profit_ex"], abs=0.01), (
                f"Route '{route.get('name', '?')}' net_profit_ex mismatch: "
                f"route={route['net_profit_ex']}, recomputed={ev['net_profit_ex']}"
            )

            # ROI sanity check — allow near -100% for real negative-EV controls (e.g. Astramentis chance orb)
            roi = route["roi_pct"]
            assert -100.0 <= roi <= 250.0, (
                f"Route '{route.get('name', '?')}' has absurd roi_pct={roi}"
            )


# ---------------------------------------------------------------------------
# Test 2: Authentic PoE 2 items and icons
# ---------------------------------------------------------------------------

class TestCraftScannerAuthenticPoe2ItemsAndIcons:
    """Verify that scanned routes use authentic PoE 2 items and have proper metadata."""

    def test_craft_scanner_authentic_poe2_items_and_icons(self, idx, scanned_routes):
        all_input_names = set()
        all_outcome_names = set()
        delirium_reforge_routes = []

        for route in scanned_routes:
            # Collect names
            for inp in route.get("inputs", []):
                all_input_names.add(inp.get("name", ""))
            for out in route.get("outcomes", []):
                all_outcome_names.add(out.get("name", ""))

            # Steps validation
            steps = route.get("steps") or []
            assert len(steps) >= 2, (
                f"Route '{route.get('name', '?')}' has fewer than 2 steps"
            )

            # math_note must be non-empty
            math_note = route.get("math_note", "")
            assert isinstance(math_note, str) and len(math_note) > 0, (
                f"Route '{route.get('name', '?')}' has empty or missing math_note"
            )

            # Every input dict must have a non-empty icon string
            for inp in route.get("inputs", []):
                icon = inp.get("icon")
                assert isinstance(icon, str) and len(icon) > 5, (
                    f"Input '{inp.get('name', '?')}' in route '{route.get('name', '?')}' "
                    f"has invalid icon: {icon!r}"
                )

            # Every outcome dict must have a non-empty icon string
            for out in route.get("outcomes", []):
                icon = out.get("icon")
                assert isinstance(icon, str) and len(icon) > 5, (
                    f"Outcome '{out.get('name', '?')}' in route '{route.get('name', '?')}' "
                    f"has invalid icon: {icon!r}"
                )

            # Identify Delirium 3:1 reforging routes
            route_name = route.get("name", "").lower()
            if "delirium" in route_name and "reforg" in route_name:
                delirium_reforge_routes.append(route)

        # Temporalis must NOT be targeted
        assert "Temporalis" not in all_input_names, (
            "Temporalis should NOT be targeted as an input"
        )
        assert "Temporalis" not in all_outcome_names, (
            "Temporalis should NOT be targeted as an outcome"
        )

        # Omen of Chaotic Rarity must NOT be used
        assert "Omen of Chaotic Rarity" not in all_input_names, (
            "Omen of Chaotic Rarity should NOT be used as an input"
        )

        # At least 8 routes returned
        assert len(scanned_routes) >= 8, (
            f"Expected at least 8 routes, got {len(scanned_routes)}"
        )

        # Delirium 3:1 reforging routes must have deterministic prob == 1.0
        for route in delirium_reforge_routes:
            for out in route["outcomes"]:
                assert out["prob"] == 1.0, (
                    f"Delirium reforging route '{route.get('name', '?')}' has "
                    f"non-deterministic outcome prob={out['prob']}"
                )


# ---------------------------------------------------------------------------
# Test 3: Craft vs Buy — jewelry uses catalysts, not runes
# ---------------------------------------------------------------------------

class TestCraftVsBuyJewelryUsesCatalystsNotRunes:
    """Verify that jewelry crafting uses Catalysts and not Runes, and that
    weapon/armour crafting uses Runes."""

    JEWELRY_SLOTS = ["Ring 1", "Amulet", "Belt"]
    ARMOUR_WEAPON_SLOTS = ["Weapon 1", "Body Armour", "Gloves", "Boots", "Helmet"]
    TIERS = ("budget", "mid", "endgame")
    MODS = ["+All Elemental Res", "+Maximum ES"]

    def test_craft_vs_buy_jewelry_uses_catalysts_not_runes(self, idx):
        # --- Jewelry slots: must use Catalyst, no runes ---
        for slot in self.JEWELRY_SLOTS:
            for tier in self.TIERS:
                res = estimate_rare_craft_vs_buy(slot, self.MODS, tier, idx)

                # Socket upgrade kind must be Catalyst
                assert res["socket_upgrade"]["kind"] == "Catalyst", (
                    f"Slot '{slot}' tier '{tier}': expected Catalyst, "
                    f"got '{res['socket_upgrade']['kind']}'"
                )

                # No material name should contain "rune" (case-insensitive)
                for material in res.get("materials", []):
                    mat_name = material.get("name", "")
                    assert "rune" not in mat_name.lower(), (
                        f"Slot '{slot}' tier '{tier}': material '{mat_name}' "
                        f"contains 'rune' — jewelry should use Catalysts"
                    )

                # Every material must have a non-empty icon
                for material in res.get("materials", []):
                    icon = material.get("icon")
                    assert isinstance(icon, str) and len(icon) > 0, (
                        f"Slot '{slot}' tier '{tier}': material "
                        f"'{material.get('name', '?')}' has empty/missing icon"
                    )

        # --- Weapon/Armour slots: must use Rune ---
        for slot in self.ARMOUR_WEAPON_SLOTS:
            for tier in self.TIERS:
                res = estimate_rare_craft_vs_buy(slot, self.MODS, tier, idx)

                # Socket upgrade kind must be Rune
                assert res["socket_upgrade"]["kind"] == "Rune", (
                    f"Slot '{slot}' tier '{tier}': expected Rune, "
                    f"got '{res['socket_upgrade']['kind']}'"
                )

                # Every material must have a non-empty icon
                for material in res.get("materials", []):
                    icon = material.get("icon")
                    assert isinstance(icon, str) and len(icon) > 0, (
                        f"Slot '{slot}' tier '{tier}': material "
                        f"'{material.get('name', '?')}' has empty/missing icon"
                    )

        # --- Weapon 1 mid base cost > Gloves mid base cost ---
        weapon_mid = estimate_rare_craft_vs_buy("Weapon 1", self.MODS, "mid", idx)
        gloves_mid = estimate_rare_craft_vs_buy("Gloves", self.MODS, "mid", idx)

        weapon_base_cost = weapon_mid.get("craft_cost_ex", 0)
        gloves_base_cost = gloves_mid.get("craft_cost_ex", 0)

        assert weapon_base_cost > gloves_base_cost, (
            f"Weapon 1 mid base cost ({weapon_base_cost}) should be > "
            f"Gloves mid base cost ({gloves_base_cost})"
        )

        # --- Amulet steps mention "Anoint" ---
        amulet_res = estimate_rare_craft_vs_buy("Amulet", self.MODS, "mid", idx)
        steps_text = json.dumps(amulet_res.get("steps", [])).lower()
        assert "anoint" in steps_text, (
            f"Amulet steps should mention 'Anoint', got: {steps_text[:200]}"
        )
