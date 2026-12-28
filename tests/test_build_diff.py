"""Tests for build diff functionality."""

import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.optimizer.build_diff import compare_builds
from backend.api import create_app


FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "sample_pob2.xml"


def _load_fixture() -> str:
    """Load the sample PoB2 XML fixture."""
    return FIXTURE_PATH.read_text(encoding="utf-8")


def _modify_xml_for_diff(xml_a: str) -> str:
    """Create a modified version of xml_a for testing diffs.

    Modifications:
    - Increase DPS stat value
    - Remove one node ID from Spec nodes and add fake node 99999
    - Modify a gem name or item name
    """
    xml_b = xml_a

    # 1. Modify DPS stat to increase value
    # Try multiple possible stat names
    dps_patterns = [
        r'(<PlayerStat[^>]*stat="FullDPS"[^>]*value=")([\d.]+)(")',
        r'(<PlayerStat[^>]*stat="CombinedDPS"[^>]*value=")([\d.]+)(")',
        r'(<PlayerStat[^>]*stat="TotalDPS"[^>]*value=")([\d.]+)(")',
    ]
    for pattern in dps_patterns:
        match = re.search(pattern, xml_b)
        if match:
            old_val = float(match.group(2))
            new_val = old_val * 2 if old_val > 0 else 1000.0
            xml_b = re.sub(pattern, rf'\g<1>{new_val}\g<3>', xml_b, count=1)
            break

    # 2. Modify EnergyShield stat
    es_pattern = r'(<PlayerStat[^>]*stat="EnergyShield"[^>]*value=")([\d.]+)(")'
    match = re.search(es_pattern, xml_b)
    if match:
        old_val = float(match.group(2))
        new_val = old_val + 500.0
        xml_b = re.sub(es_pattern, rf'\g<1>{new_val}\g<3>', xml_b, count=1)

    # 3. Remove one node ID from Spec nodes and add 99999
    # Find the nodes attribute in Spec element
    nodes_pattern = r'(nodes=")([\d\s,]+)(")'
    match = re.search(nodes_pattern, xml_b)
    if match:
        node_list = [n.strip() for n in re.split(r"[,\s]+", match.group(2).strip()) if n.strip()]
        if len(node_list) > 1:
            removed_id = node_list[0]
            node_list = node_list[1:]  # Remove first node
            node_list.append("99999")  # Add fake node
            new_nodes = ",".join(node_list)
            xml_b = re.sub(nodes_pattern, rf'\g<1>{new_nodes}\g<3>', xml_b, count=1)
        else:
            removed_id = node_list[0] if node_list else "0"
            xml_b = re.sub(nodes_pattern, r'\g<1>99999\g<3>', xml_b, count=1)
    else:
        removed_id = "0"

    # 4. Modify a gem name (replace first occurrence of a gem name)
    # Try to find and modify a support gem or skill gem name
    gem_pattern = r'(<Gem[^>]*gemId="[^"]*"[^>]*gemName=")([^"]+)(")'
    match = re.search(gem_pattern, xml_b)
    if match:
        xml_b = re.sub(gem_pattern, r'\g<1>ModifiedGemName\g<3>', xml_b, count=1)
    else:
        # Try alternate gem pattern
        gem_pattern2 = r'(<Gem[^>]*name=")([^"]+)(")'
        match = re.search(gem_pattern2, xml_b)
        if match:
            xml_b = re.sub(gem_pattern2, r'\g<1>ModifiedGemName\g<3>', xml_b, count=1)

    return xml_b, removed_id


class FakeEngine:
    """Fake PoB engine for testing."""

    def __init__(self):
        self.available = True
        self._call_count = 0

    def evaluate(self, raw_xml: str, candidates=None):
        self._call_count += 1
        if self._call_count == 1:
            return {
                "ok": True,
                "baseline": {
                    "dps": 1000.0,
                    "ehp": 5000.0,
                    "es": 2000.0,
                    "life": 1.0,
                    "fire_res": 75.0,
                    "cold_res": 75.0,
                    "lightning_res": 75.0,
                    "chaos_res": 0.0,
                    "str": 50.0,
                    "dex": 50.0,
                    "int": 200.0,
                    "spirit": 100.0,
                    "max_hit_phys": 6000.0,
                    "max_hit_ele": 9000.0,
                },
            }
        else:
            return {
                "ok": True,
                "baseline": {
                    "dps": 1500.0,
                    "ehp": 5000.0,
                    "es": 2500.0,
                    "life": 1.0,
                    "fire_res": 75.0,
                    "cold_res": 75.0,
                    "lightning_res": 75.0,
                    "chaos_res": 0.0,
                    "str": 50.0,
                    "dex": 50.0,
                    "int": 200.0,
                    "spirit": 100.0,
                    "max_hit_phys": 6000.0,
                    "max_hit_ele": 9000.0,
                },
            }


def test_compare_identical_builds():
    """Comparing identical builds should show no differences."""
    xml_a = _load_fixture()
    result = compare_builds(xml_a, xml_a, tree_data=None, engine=None)

    tree_diff = result["tree_diff"]
    stats_diff = result["stats_diff"]
    gear_diff = result["gear_diff"]
    skill_diff = result["skill_diff"]
    pob_verified = result["pob_verified"]

    # No tree differences
    assert tree_diff["only_a_nodes"] == []
    assert tree_diff["only_b_nodes"] == []
    assert len(tree_diff["shared_nodes"]) > 0

    # No stat differences
    assert stats_diff["dps"]["delta"] == 0

    # PoB not verified (no engine)
    assert pob_verified is False

    # All gear items unchanged
    for item in gear_diff:
        assert item["status"] == "unchanged"

    # No skill changes
    assert skill_diff["main_skill_changed"] is False


def test_compare_modified_nodes_gear_and_stats():
    """Comparing modified builds should detect differences."""
    xml_a = _load_fixture()
    xml_b, removed_id = _modify_xml_for_diff(xml_a)

    # Create synthetic tree data
    tree_data = {
        "nodes": {
            "99999": {
                "name": "Arcane Surge Test",
                "isNotable": True,
                "stats": ["+10% Cast Speed"],
            },
            str(removed_id): {
                "name": "Old Node",
                "isNotable": True,
                "stats": [],
            },
        }
    }

    diff = compare_builds(xml_a, xml_b, tree_data=tree_data, engine=None)

    # Check tree diff
    assert 99999 in diff["tree_diff"]["only_b_nodes"]
    assert int(removed_id) in diff["tree_diff"]["only_a_nodes"]

    # Check notables
    only_b_notables = diff["tree_diff"]["only_b_notables"]
    assert any(n["id"] == 99999 for n in only_b_notables)

    # Check stats diff - either ES or DPS should have changed
    es_delta = diff["stats_diff"]["es"]["delta"]
    dps_delta = diff["stats_diff"]["dps"]["delta"]
    assert es_delta != 0 or dps_delta != 0


def test_compare_builds_with_mock_engine():
    """Test with a mock PoB engine that provides baseline stats."""
    xml_a = _load_fixture()

    # Create a modified version for the second build
    xml_b = xml_a  # Use same XML for simplicity in engine test

    engine = FakeEngine()

    diff = compare_builds(xml_a, xml_b, tree_data=None, engine=engine)

    # PoB should be verified
    assert diff["pob_verified"] is True

    # Check DPS delta
    assert diff["stats_diff"]["dps"]["delta"] == 500.0
    assert diff["stats_diff"]["dps"]["pct"] == 50.0

    # Check ES delta
    assert diff["stats_diff"]["es"]["delta"] == 500.0


def test_compare_invalid_input_raises():
    """Invalid input should raise ValueError."""
    with pytest.raises(ValueError):
        compare_builds("", "", tree_data=None, engine=None)

    with pytest.raises(ValueError):
        compare_builds("not a valid pob", "not a valid pob", tree_data=None, engine=None)


def test_build_diff_api_endpoint():
    """Test the /api/build/diff endpoint."""
    from fastapi.testclient import TestClient

    app = create_app(enable_pob_engine=False)
    client = TestClient(app)

    xml_a = _load_fixture()

    # Valid request
    response = client.post(
        "/api/build/diff",
        json={
            "build_a_input": xml_a,
            "build_b_input": xml_a,
            "use_pob_engine": False,
        },
    )
    assert response.status_code == 200

    data = response.json()
    expected_keys = [
        "build_a_meta",
        "build_b_meta",
        "stats_diff",
        "tree_diff",
        "gear_diff",
        "skill_diff",
        "pob_verified",
    ]
    for key in expected_keys:
        assert key in data

    # Invalid request should return 400 (bad PoB payload) or 422 (empty string validation)
    response_invalid = client.post(
        "/api/build/diff",
        json={
            "build_a_input": "not a valid pob",
            "build_b_input": "not a valid pob",
            "use_pob_engine": False,
        },
    )
    assert response_invalid.status_code == 400
