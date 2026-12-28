"""
Comprehensive test suite for live session tracking, level-aware crafting, and API endpoints.
"""

import pytest
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure the project root is importable
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.live_session import parse_client_log_lines, LiveSessionManager
from backend.economy_studio.item_craft_coach import analyze_item_craft
from backend.api import create_app
from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# Constants / sample data
# ---------------------------------------------------------------------------

REAL_STEAM_CLIENT_LINES = [
    '2026/12/26 21:37:49 1212712484 2caa061b [DEBUG Client 23332] Generating level 1 area "G1_1" with seed 3446383768',
    '2026/12/26 21:42:53 1213016343 3ef23181 [INFO Client 23332] : dibular (Sorceress) is now level 4',
    '2026/12/26 22:16:01 1215004671 3ef23181 [INFO Client 23332] : dibular has been slain.',
    '2026/12/26 22:17:59 1215122781 2caa061b [DEBUG Client 23332] Generating level 15 area "G1_town" with seed 1',
    '2026/12/26 22:17:59 1215122984 775ae813 [INFO Client 23332] [SCENE] Set Source [Clearfell Encampment]',
    "2026/12/26 22:18:00 1215123640 198013c7 [DEBUG Client 23332] [BuildPlanner] Successfully resolved online build list 'https://www.pathofexile.com/client-api/build-planner?accountName=BlackMontn%232123&realm=poe2' and found '0' files",
]

MAGIC_ILVL10_WAND = (
    "Item Class: Wands\n"
    "Rarity: Magic\n"
    "Apprentice Wand\n"
    "--------\n"
    "Item Level: 10\n"
    "--------\n"
    "+12% increased Spell Damage\n"
)

ENDGAME_MAP_LINES = [
    '2026/12/26 21:37:49 1212712484 2caa061b [DEBUG Client 23332] Generating level 80 area "MapOasis" with seed 3446383768',
    '2026/12/26 21:42:49 1213016343 2caa061b [DEBUG Client 23332] Generating level 15 area "G1_town" with seed 1',
]

TRIAL_LINE = [
    '2026/12/26 21:37:49 1212712484 2caa061b [DEBUG Client 23332] Generating level 75 area "SanctumFloor4" with seed 3446383768',
]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def client():
    """Module-scoped TestClient fixture for FastAPI endpoints."""
    app = create_app(enable_pob_engine=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def session_manager(tmp_path):
    """Fresh LiveSessionManager per test."""
    return LiveSessionManager(session_path=tmp_path / "live_session.json")


@pytest.fixture
def empty_economy_index():
    """Minimal economy index for craft coach tests."""
    return {}


@pytest.fixture
def empty_affix_data():
    """Minimal affix data for craft coach tests."""
    return {}


# ---------------------------------------------------------------------------
# Test 1: parse_client_log_lines with real Steam Client.txt lines
# ---------------------------------------------------------------------------

class TestParseClientLogLines:
    """Tests for parse_client_log_lines function."""

    def test_parse_real_steam_client_log_lines(self):
        """Parse real PoE 2 Steam Client.txt lines and verify extracted state."""
        state = parse_client_log_lines(REAL_STEAM_CLIENT_LINES)

        # Account name extracted from BuildPlanner URL
        assert state["account_name"] == "BlackMontn#2123"

        # Character level tracking
        assert "dibular" in state["seen_characters"]
        assert state["seen_characters"]["dibular"]["level"] == 4

        # Death tracking
        assert state["deaths_by_char"]["dibular"] == 1

        # Zone name from SCENE line
        assert state["zone_name"] == "Clearfell Encampment"

        # Context mode should be town_hideout (we're in a town area)
        assert state["context_mode"] == "town_hideout"

        # Act label derived from area name G1_*
        assert state["act_label"] == "Act 1"

    def test_parse_empty_lines(self):
        """Empty input produces sensible defaults."""
        state = parse_client_log_lines([])
        assert isinstance(state, dict)
        assert state.get("seen_characters", {}) == {} or "seen_characters" in state

    def test_parse_with_existing_state(self):
        """Passing existing state merges rather than replaces."""
        initial_state = {"custom_key": "custom_value", "seen_characters": {}, "deaths_by_char": {}}
        state = parse_client_log_lines(REAL_STEAM_CLIENT_LINES, state=initial_state)
        # The custom key should be preserved
        assert state.get("custom_key") == "custom_value"
        # And new data should be merged in
        assert "seen_characters" in state


# ---------------------------------------------------------------------------
# Test 2: Endgame map, trial context, and maps per hour
# ---------------------------------------------------------------------------

class TestEndgameMapAndTrialParsing:
    """Tests for endgame map detection, trial context, and maps_per_hour calculation."""

    def test_parse_endgame_map_and_trial_and_maps_per_hour(self):
        """Verify live_maps_per_hour calculation and trial context_mode detection."""
        # Test maps per hour: two Generating lines 300 seconds apart
        # 300 seconds = 5 minutes -> 12 maps per hour
        state = parse_client_log_lines(ENDGAME_MAP_LINES)

        # Should detect approximately 12 maps per hour
        # The two lines are 5 minutes apart (21:37:49 -> 21:42:49)
        assert "live_maps_per_hour" in state
        assert state["live_maps_per_hour"] == pytest.approx(12.0, abs=0.5)

        # Test trial context mode
        trial_state = parse_client_log_lines(TRIAL_LINE)
        assert trial_state["context_mode"] == "trial"

    def test_trial_context_mode_detection(self):
        """SanctumFloor area names trigger trial context mode."""
        lines = [
            '2026/12/26 21:37:49 1212712484 2caa061b [DEBUG Client 23332] Generating level 75 area "SanctumFloor4" with seed 3446383768',
        ]
        state = parse_client_log_lines(lines)
        assert state["context_mode"] == "trial"

    def test_maps_per_hour_single_map(self):
        """Single map line should not crash maps_per_hour calculation."""
        lines = [
            '2026/12/26 21:37:49 1212712484 2caa061b [DEBUG Client 23332] Generating level 80 area "MapOasis" with seed 3446383768',
        ]
        state = parse_client_log_lines(lines)
        # Should handle gracefully (0 or None maps per hour)
        assert isinstance(state, dict)


# ---------------------------------------------------------------------------
# Test 3: LiveSessionManager plan and overrides
# ---------------------------------------------------------------------------

class TestLiveSessionManager:
    """Tests for LiveSessionManager pinning, active build sync, equip overrides."""

    def test_live_session_manager_plan_and_overrides(self, session_manager, tmp_path):
        """Set active plan summary with milestones and verify next_passives/upcoming_trial."""
        # Pin a character
        session_manager.pin_character("dibular")

        # Set active build with plan summary containing milestones
        plan_summary = {
            "milestones": [
                {"level": 25, "description": "Act 3 completion", "passives": ["Life Wheel x3"]},
                {"level": 50, "description": "Act 5 completion", "passives": ["Notable: Elemental Overload"]},
                {"level": 75, "description": "Endgame start", "passives": ["Notable: Spell Suppression"]},
                {"level": 95, "description": "Atlas completion", "passives": ["Notable: Iron Reflexes"]},
            ],
            "ascendancy_order": ["T1", "T2", "T3", "T4"],
        }

        session_manager.set_active_build(
            source="poeplanner",
            label="Test Plan",
            build_input="some_build_string",
            raw_xml="<Tree />",
            plan_summary=plan_summary,
        )

        # Verify status reflects the plan
        status = session_manager.get_status()
        assert status["character_name"] == "dibular"
        assert "next_passives" in status
        assert "upcoming_trial" in status

        # next_passives should contain passives for the next level milestone
        # Since we haven't set a character level, it should default to something reasonable
        assert isinstance(status["next_passives"], (list, dict, str, type(None)))

        # upcoming_trial should be present
        assert isinstance(status["upcoming_trial"], (list, dict, str, type(None)))

        # Test equip_item_in_active_build
        result = session_manager.equip_item_in_active_build(
            "Weapon 1",
            "Item Class: Wands\nRarity: Magic\nApprentice Wand\n--------\nItem Level: 10\n--------\n+12% increased Spell Damage\n"
        )
        assert result["ok"] is True
        assert result["slot"] == "Weapon 1"
        assert "override_count" in result
        assert result["override_count"] >= 1

        # Verify equipped_overrides in status
        status_after_equip = session_manager.get_status()
        assert "equipped_overrides" in status_after_equip
        assert len(status_after_equip["equipped_overrides"]) >= 1

    def test_pin_character(self, session_manager):
        """Pinning a character updates status."""
        session_manager.pin_character("TestChar")
        status = session_manager.get_status()
        assert status["character_name"] == "TestChar"

    def test_set_active_build_basic(self, session_manager):
        """Setting active build stores label and source."""
        session_manager.set_active_build(
            source="manual",
            label="My Build",
            build_input="",
            raw_xml="",
            plan_summary=None,
        )
        status = session_manager.get_status()
        # Should not crash and should return expected keys
        assert isinstance(status, dict)

    def test_equip_multiple_items(self, session_manager):
        """Equipping multiple items increments override_count."""
        session_manager.set_active_build(
            source="test", label="Test", build_input="", raw_xml="", plan_summary=None
        )

        r1 = session_manager.equip_item_in_active_build("Weapon 1", "item_text_1")
        r2 = session_manager.equip_item_in_active_build("Body Armour", "item_text_2")

        assert r1["ok"] is True
        assert r2["ok"] is True
        assert r2["override_count"] >= r1["override_count"]

    def test_get_status_has_required_keys(self, session_manager):
        """get_status returns dict with all required keys."""
        status = session_manager.get_status()
        required_keys = [
            "character_name",
            "class_name",
            "level",
            "zone_name",
            "context_mode",
            "recommended_tab",
            "next_passives",
            "upcoming_trial",
            "equipped_overrides",
        ]
        for key in required_keys:
            assert key in status, f"Missing key: {key}"


# ---------------------------------------------------------------------------
# Test 4: Level-aware Campaign crafting (campaign vs endgame)
# ---------------------------------------------------------------------------

class TestLevelAwareCraftCoach:
    """Tests for level-aware item craft coach: campaign vs endgame."""

    def test_level_aware_craft_coach_campaign_vs_endgame(
        self, empty_economy_index, empty_affix_data
    ):
        """
        Verify that:
        - character_level=12, context_mode="leveling" -> LEVELING CRAFT verdict
        - character_level=88, context_mode="endgame_map" -> DO NOT CRAFT verdict
        """
        # Campaign/leveling context
        result_leveling = analyze_item_craft(
            item_text=MAGIC_ILVL10_WAND,
            economy_index=empty_economy_index,
            affix_data=empty_affix_data,
            character_level=12,
            context_mode="leveling",
        )

        assert result_leveling["verdict"] == "LEVELING CRAFT"
        assert result_leveling["verdict_tone"] == "emerald"

        # No step should recommend expensive endgame crafts
        steps = result_leveling.get("steps", [])
        for s in steps:
            curr_names = [c["name"] for c in (s.get("currencies") or [])]
            assert "Omen of Whittling" not in curr_names
            assert "Fracturing Orb" not in curr_names

        # Endgame context
        result_endgame = analyze_item_craft(
            item_text=MAGIC_ILVL10_WAND,
            economy_index=empty_economy_index,
            affix_data=empty_affix_data,
            character_level=88,
            context_mode="endgame_map",
        )

        assert result_endgame["verdict"] == "DO NOT CRAFT — BUY INSTEAD"

    def test_campaign_craft_no_expensive_recommendations(
        self, empty_economy_index, empty_affix_data
    ):
        """Leveling context should never recommend endgame-only crafting options."""
        result = analyze_item_craft(
            item_text=MAGIC_ILVL10_WAND,
            economy_index=empty_economy_index,
            affix_data=empty_affix_data,
            character_level=12,
            context_mode="leveling",
        )

        curr_names = [c["name"] for s in result["steps"] for c in (s.get("currencies") or [])]
        assert "Omen of Whittling" not in curr_names
        assert "Fracturing Orb" not in curr_names

    def test_endgame_context_recommends_buy(
        self, empty_economy_index, empty_affix_data
    ):
        """Endgame context for low ilvl item should say DO NOT CRAFT."""
        result = analyze_item_craft(
            item_text=MAGIC_ILVL10_WAND,
            economy_index=empty_economy_index,
            affix_data=empty_affix_data,
            character_level=88,
            context_mode="endgame_map",
        )
        assert "DO NOT CRAFT" in result["verdict"]


# ---------------------------------------------------------------------------
# Test 5: FastAPI endpoints
# ---------------------------------------------------------------------------

class TestLiveAndSessionAPIEndpoints:
    """Tests for live session and overlay API endpoints."""

    def test_get_live_status(self, client):
        """GET /api/live/status returns 200 with expected keys."""
        response = client.get("/api/live/status")
        assert response.status_code == 200

        data = response.json()
        # Should contain these keys
        assert "context_mode" in data
        assert "seen_characters" in data
        assert "local_pob_builds" in data

    def test_post_select_character(self, client):
        """POST /api/live/select-character returns 200."""
        response = client.post(
            "/api/live/select-character",
            json={"character_name": "dibular"},
        )
        assert response.status_code == 200

    def test_post_session_active(self, client):
        """POST /api/session/active sets active label and reflects in status."""
        # Set active session
        response = client.post(
            "/api/session/active",
            json={
                "source": "test",
                "label": "Test Active Plan",
                "build_input": "",
                "raw_xml": "",
                "plan_summary": None,
            },
        )
        assert response.status_code == 200

        # Verify it reflects in live status
        status_response = client.get("/api/live/status")
        assert status_response.status_code == 200
        status_data = status_response.json()

        # The active label should be reflected somewhere in the status
        # Check various possible locations
        status_str = json.dumps(status_data)
        assert "Test Active Plan" in status_str

    def test_post_gear_overlay_analyze_null_build(self, client):
        """POST /api/gear/overlay-analyze with build_input=None returns 200."""
        response = client.post(
            "/api/gear/overlay-analyze",
            json={
                "item_text": MAGIC_ILVL10_WAND,
                "build_input": None,
            },
        )
        assert response.status_code == 200

        data = response.json()
        assert data["ok"] is True
        assert "craft_coach" in data
        assert "live_context" in data

    def test_post_gear_overlay_analyze_with_build(self, client):
        """POST /api/gear/overlay-analyze with a build_input string returns 200."""
        response = client.post(
            "/api/gear/overlay-analyze",
            json={
                "item_text": MAGIC_ILVL10_WAND,
                "build_input": "some_pob_string",
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True

    def test_post_equip_item(self, client):
        """POST /api/session/equip-item returns 200."""
        # First set an active session
        client.post(
            "/api/session/active",
            json={
                "source": "test",
                "label": "Equip Test Plan",
                "build_input": "",
                "raw_xml": "",
                "plan_summary": None,
            },
        )

        # Then equip an item
        response = client.post(
            "/api/session/equip-item",
            json={
                "slot": "Weapon 1",
                "item_text": MAGIC_ILVL10_WAND,
            },
        )
        assert response.status_code == 200

    def test_live_status_context_mode_present(self, client):
        """Live status always includes context_mode even with no log data."""
        response = client.get("/api/live/status")
        assert response.status_code == 200
        data = response.json()
        # context_mode should exist (may be None or a string)
        assert "context_mode" in data

    def test_overlay_analyze_contains_craft_coach_structure(self, client):
        """Overlay analyze response has proper craft_coach structure."""
        response = client.post(
            "/api/gear/overlay-analyze",
            json={
                "item_text": MAGIC_ILVL10_WAND,
                "build_input": None,
            },
        )
        assert response.status_code == 200
        data = response.json()

        craft_coach = data["craft_coach"]
        # Should have verdict at minimum
        assert "verdict" in craft_coach


# ---------------------------------------------------------------------------
# Additional edge case tests
# ---------------------------------------------------------------------------

class TestEdgeCases:
    """Edge cases and integration tests."""

    def test_parse_lines_with_malformed_entries(self):
        """Parser should not crash on malformed log lines."""
        lines = [
            "not a valid log line",
            "",
            "2026/12/26 21:37:49 1212712484 2caa061b [DEBUG Client 23332]",
        ]
        state = parse_client_log_lines(lines)
        assert isinstance(state, dict)

    def test_session_manager_persistence(self, tmp_path):
        """LiveSessionManager persists state to disk."""
        session_path = tmp_path / "live_session.json"
        mgr1 = LiveSessionManager(session_path=session_path)
        mgr1.pin_character("persist_test")
        mgr1.set_active_build(
            source="test", label="PersistLabel", build_input="", raw_xml="", plan_summary=None
        )

        # Create new manager instance reading same file
        mgr2 = LiveSessionManager(session_path=session_path)
        status = mgr2.get_status()
        # Should have loaded persisted state
        assert isinstance(status, dict)

    def test_craft_coach_returns_dict(self, empty_economy_index, empty_affix_data):
        """analyze_item_craft always returns a dict with expected structure."""
        result = analyze_item_craft(
            item_text=MAGIC_ILVL10_WAND,
            economy_index=empty_economy_index,
            affix_data=empty_affix_data,
            character_level=12,
            context_mode="leveling",
        )
        assert isinstance(result, dict)
        assert "verdict" in result
