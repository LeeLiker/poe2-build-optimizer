"""Tests for companion_hud module."""

import pytest
from companion_hud import detect_item_slot, extract_item_name, compute_hud_verdict


# ---------------------------------------------------------------------------
# 1. detect_item_slot – weapons and armour
# ---------------------------------------------------------------------------

class TestDetectItemSlotWeaponsAndArmour:
    """Verify PoE 2 clipboard headers map to the correct slot label."""

    @pytest.mark.parametrize(
        "clipboard_text, expected_slot",
        [
            ("Item Class: Wands", "Weapon 1"),
            ("Item Class: Quarterstaves", "Weapon 1"),
            ("Item Class: Foci", "Weapon 2"),
            ("Item Class: Helmets", "Helmet"),
            ("Item Class: Body Armours", "Body Armour"),
            ("Item Class: Gloves", "Gloves"),
            ("Item Class: Boots", "Boots"),
            ("Item Class: Amulets", "Amulet"),
            ("Item Class: Rings", "Ring 1"),
            ("Item Class: Belts", "Belt"),
        ],
    )
    def test_detect_item_slot_weapons_and_armour(self, clipboard_text, expected_slot):
        assert detect_item_slot(clipboard_text) == expected_slot


# ---------------------------------------------------------------------------
# 2. detect_item_slot – empty / whitespace input
# ---------------------------------------------------------------------------

class TestDetectItemSlotEmpty:
    """Empty or whitespace-only input should return an empty string."""

    def test_empty_string(self):
        assert detect_item_slot("") == ""

    def test_whitespace_only(self):
        assert detect_item_slot("   ") == ""


# ---------------------------------------------------------------------------
# 3. extract_item_name – name and rarity extraction
# ---------------------------------------------------------------------------

class TestExtractItemNameAndRarity:
    """Verify extraction of (name, rarity) from clipboard text."""

    def test_rare_wand(self):
        clipboard = (
            "Rarity: Rare\n"
            "Vile Wand\n"
            "Item Class: Wands\n"
            "Wand\n"
            "Damage: 30-50\n"
        )
        name, rarity = extract_item_name(clipboard)
        assert name == "Vile Wand"
        assert rarity == "Rare"

    def test_unique_amulet(self):
        clipboard = (
            "Rarity: Unique\n"
            "Blood of the Karui\n"
            "Item Class: Amulets\n"
            "Amulet\n"
            "+50 to maximum Life\n"
        )
        name, rarity = extract_item_name(clipboard)
        assert name == "Blood of the Karui"
        assert rarity == "Unique"


# ---------------------------------------------------------------------------
# 4. compute_hud_verdict – EQUIP
# ---------------------------------------------------------------------------

class TestComputeHudVerdictEquip:
    """Positive deltas with requirements met should yield EQUIP."""

    def test_equip_verdict(self):
        result = compute_hud_verdict(
            dps_pct=8.5, ehp_pct=2.0, price_div=None, req_met=True
        )
        assert result["verdict"] == "EQUIP"
        assert result["score"] > 0


# ---------------------------------------------------------------------------
# 5. compute_hud_verdict – SIDEGRADE
# ---------------------------------------------------------------------------

class TestComputeHudVerdictSidegrade:
    """Near-zero deltas should yield SIDEGRADE."""

    def test_sidegrade_verdict(self):
        result = compute_hud_verdict(
            dps_pct=0.2, ehp_pct=-0.3, price_div=None, req_met=True
        )
        assert result["verdict"] == "SIDEGRADE"


# ---------------------------------------------------------------------------
# 6. compute_hud_verdict – SKIP / SELL
# ---------------------------------------------------------------------------

class TestComputeHudVerdictSkipAndSell:
    """Negative deltas or unmet requirements should yield SKIP / SELL."""

    def test_negative_delta_with_price_div(self):
        result = compute_hud_verdict(
            dps_pct=-5.0, ehp_pct=-3.0, price_div=2.5, req_met=True
        )
        assert result["verdict"] == "SKIP / SELL"
        reason_lower = result["reason"].lower()
        assert "2.5" in result["reason"] or "div" in reason_lower

    def test_req_not_met_even_with_high_dps(self):
        result = compute_hud_verdict(
            dps_pct=20.0, ehp_pct=5.0, price_div=None, req_met=False
        )
        assert result["verdict"] == "SKIP / SELL"
