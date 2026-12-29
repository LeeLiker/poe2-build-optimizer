"""
Comprehensive test suite for the Item Craft Coach system.

Tests cover:
1. backend/economy_studio/item_craft_coach.py core functions
2. companion_hud.py overlay helpers and backward compatibility
3. FastAPI endpoints for craft coach and overlay analysis
"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Shared fixtures / data loading
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def affix_data():
    """Load compiled item affixes JSON."""
    path = ROOT / "data" / "compiled" / "item_affixes.json"
    if not path.exists():
        pytest.skip(f"Affix data not found at {path}")
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def economy_index():
    """Load economy index from cache."""
    try:
        from backend.live_economy import EconomyIndex, load_economy_cache
        cache_path = ROOT / "data" / "economy_cache.json"
        if not cache_path.exists():
            pytest.skip(f"Economy cache not found at {cache_path}")
        return EconomyIndex(load_economy_cache(str(cache_path)))
    except ImportError:
        pytest.skip("backend.live_economy not available")


@pytest.fixture(scope="session")
def craft_coach_samples():
    """Load craft coach samples keyed by ID."""
    try:
        from backend.economy_studio.item_craft_coach import get_craft_coach_samples
        samples_list = get_craft_coach_samples()
        return {s["id"]: s for s in samples_list}
    except ImportError:
        pytest.skip("backend.economy_studio.item_craft_coach not available")


@pytest.fixture(scope="session")
def parse_clipboard(affix_data):
    """Import parse_clipboard_item bound to compiled affix_data."""
    try:
        from backend.economy_studio.item_craft_coach import parse_clipboard_item
        return lambda text: parse_clipboard_item(text, affix_data)
    except ImportError:
        pytest.skip("backend.economy_studio.item_craft_coach not available")


@pytest.fixture(scope="session")
def recommend_affixes():
    """Import recommend_target_affixes."""
    try:
        from backend.economy_studio.item_craft_coach import recommend_target_affixes
        return recommend_target_affixes
    except ImportError:
        pytest.skip("backend.economy_studio.item_craft_coach not available")


@pytest.fixture(scope="session")
def analyze_item(economy_index, affix_data):
    """Import analyze_item_craft bound to live economy_index and affix_data."""
    try:
        from backend.economy_studio.item_craft_coach import analyze_item_craft
        return lambda text, **kw: analyze_item_craft(text, economy_index, affix_data, **kw)
    except ImportError:
        pytest.skip("backend.economy_studio.item_craft_coach not available")


# ---------------------------------------------------------------------------
# Test 1: All 5 samples parse cleanly
# ---------------------------------------------------------------------------

class TestSamplesParseCleanly:
    """Verify all 5 built-in samples parse with valid structure."""

    EXPECTED_IDS = [
        "white_ilvl82_wand",
        "magic_ms_boots",
        "rare_4mod_es_chest",
        "rare_5mod_whittling_ring",
        "corrupted_brick",
    ]

    def test_all_samples_present(self, craft_coach_samples):
        for sid in self.EXPECTED_IDS:
            assert sid in craft_coach_samples, f"Missing sample: {sid}"

    def test_samples_parse_cleanly(self, craft_coach_samples, parse_clipboard):
        for sid in self.EXPECTED_IDS:
            sample = craft_coach_samples[sid]
            raw_text = sample.get("item_text") or sample.get("raw_text") or sample.get("clipboard") or sample.get("text", "")
            parsed = parse_clipboard(raw_text)

            # Must have valid slot
            assert "slot" in parsed, f"{sid}: missing 'slot'"
            assert parsed["slot"], f"{sid}: empty slot"

            # Must have valid rarity
            assert "rarity" in parsed, f"{sid}: missing 'rarity'"
            assert parsed["rarity"], f"{sid}: empty rarity"

            # item_level > 0
            assert "item_level" in parsed, f"{sid}: missing 'item_level'"
            assert parsed["item_level"] > 0, f"{sid}: item_level must be > 0"

            # prefix_count in [0, 3]
            assert "prefix_count" in parsed, f"{sid}: missing 'prefix_count'"
            assert 0 <= parsed["prefix_count"] <= 3, f"{sid}: prefix_count out of range"

            # suffix_count in [0, 3]
            assert "suffix_count" in parsed, f"{sid}: missing 'suffix_count'"
            assert 0 <= parsed["suffix_count"] <= 3, f"{sid}: suffix_count out of range"


# ---------------------------------------------------------------------------
# Test 2: Corrupted item verdict
# ---------------------------------------------------------------------------

class TestCorruptedItemVerdict:
    """corrupted_brick sample should yield CORRUPTED verdict."""

    def test_corrupted_item_verdict(self, craft_coach_samples, analyze_item):
        sample = craft_coach_samples["corrupted_brick"]
        raw_text = sample.get("item_text") or sample.get("raw_text") or sample.get("clipboard") or sample.get("text", "")
        result = analyze_item(raw_text)

        assert result["verdict"] == "CORRUPTED — CANNOT CRAFT"
        assert result["verdict_tone"] == "coral"
        assert result["estimated_craft_cost_ex"] == 0.0

        # No slot should have whittling_target == True
        all_slots = result.get("prefix_slots", []) + result.get("suffix_slots", [])
        for slot in all_slots:
            assert slot.get("whittling_target") is not True, (
                f"Corrupted item should not have whittling_target=True on any slot"
            )


# ---------------------------------------------------------------------------
# Test 3: Low ilvl item verdict
# ---------------------------------------------------------------------------

class TestLowIlvlItemVerdict:
    """Synthetic low-ilvl rare should yield DO NOT CRAFT verdict."""

    LOW_ILVL_ITEM = """Item Class: Wands
Rarity: Rare
Dueling Wand
--------
Item Level: 52
--------
Adds 12 to 18 Physical Damage
+34% to Cold Damage
+18% increased Attack Speed
"""

    def test_low_ilvl_item_verdict(self, analyze_item):
        result = analyze_item(self.LOW_ILVL_ITEM)
        assert result["verdict"] == "DO NOT CRAFT — BUY INSTEAD"
        assert result["verdict_tone"] == "coral"


# ---------------------------------------------------------------------------
# Test 4: White and magic samples -> CRAFT IT
# ---------------------------------------------------------------------------

class TestWhiteAndMagicSamplesCraftIt:
    """white_ilvl82_wand and magic_ms_boots should yield CRAFT IT verdict."""

    CRAFT_IT_IDS = ["white_ilvl82_wand", "magic_ms_boots"]

    def test_white_and_magic_samples_craft_it(self, craft_coach_samples, analyze_item):
        for sid in self.CRAFT_IT_IDS:
            sample = craft_coach_samples[sid]
            raw_text = sample.get("item_text") or sample.get("raw_text") or sample.get("clipboard") or sample.get("text", "")
            result = analyze_item(raw_text)

            assert result["verdict"] == "CRAFT IT", f"{sid}: expected CRAFT IT, got {result['verdict']}"
            assert result["verdict_tone"] == "emerald", f"{sid}: expected emerald tone"

            # Steps should have currencies with unit_ex > 0 and non-empty icon
            steps = result.get("steps", [])
            assert len(steps) > 0, f"{sid}: no craft steps returned"

            for step in steps:
                currencies = step.get("currencies", [])
                for curr in currencies:
                    assert curr.get("unit_ex", 0) > 0, (
                        f"{sid}: step currency has unit_ex <= 0"
                    )
                    assert curr.get("icon", ""), (
                        f"{sid}: step currency has empty icon"
                    )


# ---------------------------------------------------------------------------
# Test 5: Rare 4-mod ES chest -> FINISH WITH OMENS
# ---------------------------------------------------------------------------

class TestRare4modEsChestOmens:
    """rare_4mod_es_chest should yield FINISH WITH OMENS verdict."""

    def test_rare_4mod_es_chest_omens(self, craft_coach_samples, analyze_item):
        sample = craft_coach_samples["rare_4mod_es_chest"]
        raw_text = sample.get("item_text") or sample.get("raw_text") or sample.get("clipboard") or sample.get("text", "")
        result = analyze_item(raw_text)

        assert result["verdict"] == "FINISH WITH OMENS"
        assert result["parsed"]["prefix_count"] == 2
        assert result["parsed"]["suffix_count"] == 2
        assert len(result.get("prefix_slots", [])) == 3
        assert len(result.get("suffix_slots", [])) == 3

        # Should recommend Omen of Sinistral Exaltation and Omen of Dextral Exaltation
        all_step_text = json.dumps(result.get("steps", []))
        assert "Omen of Sinistral Exaltation" in all_step_text, (
            "Missing Omen of Sinistral Exaltation recommendation"
        )
        assert "Omen of Dextral Exaltation" in all_step_text, (
            "Missing Omen of Dextral Exaltation recommendation"
        )


# ---------------------------------------------------------------------------
# Test 6: Rare 5-mod whittling ring target
# ---------------------------------------------------------------------------

class TestRare5modWhittlingRingTarget:
    """rare_5mod_whittling_ring should identify whittling target."""

    def test_rare_5mod_whittling_ring_target(self, craft_coach_samples, analyze_item):
        sample = craft_coach_samples["rare_5mod_whittling_ring"]
        raw_text = sample.get("item_text") or sample.get("raw_text") or sample.get("clipboard") or sample.get("text", "")
        result = analyze_item(raw_text)

        # Should identify +11 to Accuracy Rating with whittling_target == True
        all_slots = result.get("prefix_slots", []) + result.get("suffix_slots", [])
        whittling_targets = [s for s in all_slots if s.get("whittling_target") is True]
        assert len(whittling_targets) >= 1, "No whittling target identified"

        # The whittling target should be +11 to Accuracy Rating
        target_names = [s.get("current_mod", "") or s.get("name", "") or s.get("mod_text", "") for s in whittling_targets]
        assert any("Accuracy" in name for name in target_names), (
            f"Whittling target should be +11 to Accuracy Rating, got: {target_names}"
        )

        # Should include a FIX step containing Omen of Whittling and Chaos Orb
        steps = result.get("steps", [])
        fix_steps = [s for s in steps if s.get("action", "").upper() == "FIX" or "FIX" in s.get("action", "").upper()]
        if not fix_steps:
            # Try broader search
            fix_steps = [s for s in steps if "whittling" in json.dumps(s).lower()]

        all_steps_text = json.dumps(steps)
        assert "Omen of Whittling" in all_steps_text, (
            "Missing Omen of Whittling in craft steps"
        )
        assert "Chaos Orb" in all_steps_text, (
            "Missing Chaos Orb in craft steps"
        )

        # Should emit a warning about Whittling cost
        warnings = result.get("warnings", [])
        warnings_text = json.dumps(warnings).lower()
        assert "whittling" in warnings_text, (
            f"Missing warning about Whittling cost. Warnings: {warnings}"
        )


# ---------------------------------------------------------------------------
# Test 7: Unique item -> UNIQUE — FINISH ONLY
# ---------------------------------------------------------------------------

class TestUniqueItemFinishOnly:
    """Synthetic Unique item should yield UNIQUE — FINISH ONLY verdict."""

    UNIQUE_ITEM = """Rarity: Unique
Headhunter
Heavy Belt
Item Level: 82
----
+30% to all Elemental Resistances
100% increased Rarity of Items found
+10% to Dexterity
----
"""

    def test_unique_item_finish_only(self, analyze_item):
        result = analyze_item(self.UNIQUE_ITEM)
        assert result["verdict"] == "UNIQUE — FINISH ONLY"
        assert result["verdict_tone"] == "sky"


# ---------------------------------------------------------------------------
# Test 8: Fractured mod not whittled
# ---------------------------------------------------------------------------

class TestFracturedModNotWhittled:
    """Synthetic 5-mod rare with fractured lowest-ilvl dead mod should not whittle it."""

    FRACTURED_ITEM = """Rarity: Rare
Vaal Regalia
Item Level: 86
----
+120 to maximum Life (fractured)
+45% to Cold Resistance
+38% to Fire Resistance
+22% to all Elemental Resistances
+180 to Accuracy Rating
----
"""

    def test_fractured_mod_not_whittled(self, analyze_item):
        result = analyze_item(self.FRACTURED_ITEM)

        all_slots = result.get("prefix_slots", []) + result.get("suffix_slots", [])

        # Find the fractured slot
        fractured_slots = [
            s for s in all_slots
            if "fractured" in (s.get("name", "") + s.get("mod_text", "")).lower()
            or s.get("fractured") is True
        ]

        # The fractured mod should NOT be marked as whittling_target
        for slot in fractured_slots:
            assert slot.get("whittling_target") is not True, (
                f"Fractured mod should not be whittling target: {slot}"
            )


# ---------------------------------------------------------------------------
# Test 9: Companion HUD overlay helper
# ---------------------------------------------------------------------------

class TestCompanionHudOverlayHelper:
    """Test companion_hud functions for empty input and slot detection."""

    def test_analyze_overlay_item_empty_input(self):
        try:
            from companion_hud import analyze_overlay_item
        except ImportError:
            pytest.skip("companion_hud not available")

        result = analyze_overlay_item("")
        assert result.get("ok") is False
        assert "error" in result or result.get("error_message") or result.get("message"), (
            "Empty input should return error information"
        )

    def test_detect_item_slot(self):
        try:
            from companion_hud import detect_item_slot
        except ImportError:
            pytest.skip("companion_hud not available")

        body_armour_text = "Item Class: Body Armours\nRarity: Rare\nSome Chest\nItem Level: 82\n----\n"
        result = detect_item_slot(body_armour_text)
        assert result == "Body Armour"

    def test_compute_hud_verdict_importable(self):
        """Verify compute_hud_verdict is importable (backward compat)."""
        try:
            from companion_hud import compute_hud_verdict
            assert callable(compute_hud_verdict)
        except ImportError:
            pytest.skip("companion_hud not available")


# ---------------------------------------------------------------------------
# Test 10: FastAPI endpoints
# ---------------------------------------------------------------------------

class TestCraftCoachApiEndpoints:
    """Test FastAPI endpoints for craft coach and overlay analysis."""

    @pytest.fixture(scope="class")
    def client(self):
        try:
            from backend.api import create_app
            from fastapi.testclient import TestClient
            app = create_app(enable_pob_engine=False)
            return TestClient(app)
        except ImportError as e:
            pytest.skip(f"FastAPI app not available: {e}")

    def test_get_samples_endpoint(self, client):
        """GET /api/studio/item-craft-coach/samples returns 8 items (incl. 1.0 bases)."""
        resp = client.get("/api/studio/item-craft-coach/samples")
        assert resp.status_code == 200
        data = resp.json()
        # Should be a list of samples or dict with samples key
        if isinstance(data, list):
            samples = data
        elif isinstance(data, dict):
            samples = data.get("samples", data.get("items", []))
        else:
            samples = []
        assert len(samples) == 8, f"Expected 8 samples, got {len(samples)}"

    def test_post_craft_coach_endpoint(self, client):
        """POST /api/studio/item-craft-coach returns valid analysis."""
        # Use a sample item for testing
        try:
            from backend.economy_studio.item_craft_coach import get_craft_coach_samples
            samples_list = get_craft_coach_samples()
            sample = samples_list[0]
            raw_text = sample.get("item_text") or sample.get("raw_text") or sample.get("clipboard") or sample.get("text", "")
        except (ImportError, IndexError):
            # Fallback to a simple test item
            raw_text = """Rarity: Normal
Vaal Regalia
Item Level: 86
----
"""

        resp = client.post(
            "/api/studio/item-craft-coach",
            json={"item_text": raw_text},
        )
        assert resp.status_code == 200
        data = resp.json()

        # Verify required keys
        assert "verdict" in data, f"Missing 'verdict' in response: {data}"
        assert "prefix_slots" in data, f"Missing 'prefix_slots' in response: {data}"
        assert "suffix_slots" in data, f"Missing 'suffix_slots' in response: {data}"
        assert "steps" in data, f"Missing 'steps' in response: {data}"

    def test_post_overlay_analyze_endpoint(self, client):
        """POST /api/gear/overlay-analyze returns ok==True with craft_coach."""
        # Use a sample item
        try:
            from backend.economy_studio.item_craft_coach import get_craft_coach_samples
            samples_list = get_craft_coach_samples()
            sample = samples_list[0]
            raw_text = sample.get("item_text") or sample.get("raw_text") or sample.get("clipboard") or sample.get("text", "")
        except (ImportError, IndexError):
            raw_text = """Rarity: Rare
Vaal Regalia
Item Level: 86
----
+120 to maximum Life
+45% to Cold Resistance
+38% to Fire Resistance
+22% to all Elemental Resistances
+180 to Accuracy Rating
----
"""

        resp = client.post(
            "/api/gear/overlay-analyze",
            json={"item_text": raw_text},
        )
        assert resp.status_code == 200
        data = resp.json()

        assert data.get("ok") is True, f"Expected ok==True, got: {data}"
        assert "craft_coach" in data, f"Missing 'craft_coach' in response: {data}"
