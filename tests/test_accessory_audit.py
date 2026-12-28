"""Tests for backend.optimizer.accessory_audit."""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
SAMPLE_POB2 = FIXTURES / "sample_pob2.xml"
TREE_JSON = ROOT / "data" / "compiled" / "tree_1_0.json"

sys.path.insert(0, str(ROOT))

from backend.optimizer.accessory_audit import audit_jewels_flasks_charms


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_tree_data() -> dict:
    """Load compiled tree JSON or skip."""
    if not TREE_JSON.exists():
        pytest.skip(f"Tree data not found: {TREE_JSON}")
    with open(TREE_JSON, encoding="utf-8") as f:
        return json.load(f)


def _parse_pob_xml(xml_path: Path) -> dict:
    """Parse a PoB XML file into a parsed_build dict."""
    try:
        from backend.parser.pob_parser import parse_pob_xml
    except ImportError:
        pytest.skip("parse_pob_xml not available")
    if not xml_path.exists():
        pytest.skip(f"Fixture not found: {xml_path}")
    return parse_pob_xml(str(xml_path))


# ===================================================================
# 1. test_sample_pob2_accessories
# ===================================================================

@pytest.mark.skipif(not SAMPLE_POB2.exists(), reason="sample_pob2.xml missing")
@pytest.mark.skipif(not TREE_JSON.exists(), reason="tree_1_0.json missing")
def test_sample_pob2_accessories():
    parsed_build = _parse_pob_xml(SAMPLE_POB2)
    tree_data = _load_tree_data()

    result = audit_jewels_flasks_charms(parsed_build, tree_data)

    # --- Jewels ---
    jewel_names = [j.get("name", "") for j in result["jewels"]]
    assert "Prism of Belief" in jewel_names, f"Expected 'Prism of Belief' in {jewel_names}"
    assert "Heart of the Well" in jewel_names, f"Expected 'Heart of the Well' in {jewel_names}"

    # --- Charm protections include freeze ---
    covered = result["summary"]["covered_charm_protections"]
    assert "freeze" in covered, f"Expected 'freeze' in covered protections: {covered}"

    # --- Flask 1 is empty / missing ---
    flask1 = None
    for fl in result["flasks"]:
        if fl["slot"] == "Flask 1":
            flask1 = fl
            break
    assert flask1 is not None, "Flask 1 not found in result"
    assert flask1["equipped"] is False
    assert flask1["status"] == "missing"

    # --- Warnings ---
    assert len(result["summary"]["warnings"]) >= 1


# ===================================================================
# 2. test_synthetic_radius_and_empty_socket
# ===================================================================

def test_synthetic_radius_and_empty_socket():
    """
    Build a tiny synthetic parsed_build + tree_data:
      - Socket at (0,0) with a Time-Lost Jewel (Large Radius = 1500)
      - Notable 'Near Notable' at (500,500) → distance ~707, within 1500
      - Notable 'Far Notable' at (2500,0) → distance 2500, outside 1500
      - Socket at 9999 is empty
    """
    tree_data: dict = {
        "nodes": {
            "100": {
                "name": "Jewel Socket A",
                "is_jewel_socket": True,
                "x": 0,
                "y": 0,
            },
            "200": {
                "name": "Jewel Socket B",
                "is_jewel_socket": True,
                "x": 5000,
                "y": 5000,
            },
            "300": {
                "name": "Near Notable",
                "is_notable": True,
                "x": 500,
                "y": 500,
            },
            "400": {
                "name": "Far Notable",
                "is_notable": True,
                "x": 2500,
                "y": 0,
            },
        }
    }

    parsed_build: dict = {
        "player_stats": {"Life": 5000, "EnergyShield": 0},
        "tree": {
            "allocated_nodes": [100, 200, 300, 400],
            "socketed_jewels": {
                "100": 1,  # node 100 has jewel with id=1
            },
        },
        "all_items": [
            {
                "id": 1,
                "name": "Time-Lost Jewel",
                "base_type": "Time-Lost Jewel",
                "rarity": "Normal",
                "implicits": ["Large Radius: 1500"],
                "explicits": [],
                "corrupted": False,
            }
        ],
        "equipped_items": {},
    }

    result = audit_jewels_flasks_charms(parsed_build, tree_data)

    # --- Radius jewel ---
    assert len(result["jewels"]) >= 1
    radius_jewel = None
    for j in result["jewels"]:
        if j.get("name") == "Time-Lost Jewel":
            radius_jewel = j
            break
    assert radius_jewel is not None, "Time-Lost Jewel not found"
    assert radius_jewel["radius"] == 1500
    assert radius_jewel["affected_notables"] == ["Near Notable"]

    # --- Empty socket ---
    assert result["summary"]["empty_socket_count"] == 1
    assert len(result["empty_sockets"]) == 1


# ===================================================================
# 3. test_ci_life_flask_warning
# ===================================================================

def test_ci_life_flask_warning():
    """
    Synthetic CI build (Life=1, ES=5000) with a Life Flask equipped.
    Expect status == 'warn' and warning mentioning 'Chaos Inoculation'.
    """
    parsed_build: dict = {
        "player_stats": {"Life": 1, "EnergyShield": 5000},
        "tree": {"allocated_nodes": []},
        "all_items": [],
        "equipped_items": {
            "Flask 1": {
                "name": "Colossal Life Flask",
                "base_type": "Colossal Life Flask",
                "rarity": "Normal",
                "quality": 20,
                "implicits": [],
                "explicits": [],
            },
            "Flask 2": None,
        },
    }
    tree_data: dict = {"nodes": {}}

    result = audit_jewels_flasks_charms(parsed_build, tree_data)

    # Find Flask 1 in result
    flask1 = None
    for fl in result["flasks"]:
        if fl["slot"] == "Flask 1":
            flask1 = fl
            break
    assert flask1 is not None
    assert flask1["status"] == "warn"

    # Check that warnings mention Chaos Inoculation
    warnings_text = " ".join(result["summary"]["warnings"])
    assert "Chaos Inoculation" in warnings_text, (
        f"Expected 'Chaos Inoculation' in warnings: {warnings_text}"
    )


# ===================================================================
# 4. test_api_accessories_endpoints
# ===================================================================

@pytest.mark.skipif(not TREE_JSON.exists(), reason="tree_1_0.json missing")
@pytest.mark.skipif(not SAMPLE_POB2.exists(), reason="sample_pob2.xml missing")
def test_api_accessories_endpoints():
    """
    Use FastAPI TestClient to hit /api/analyze and /api/gear/accessories.
    """
    try:
        from fastapi.testclient import TestClient
    except ImportError:
        pytest.skip("fastapi not installed")

    try:
        from backend.api.app import create_app
    except ImportError:
        try:
            from backend.app import create_app
        except ImportError:
            pytest.skip("create_app not available")

    app = create_app(enable_pob_engine=False)
    client = TestClient(app)

    # --- POST /api/analyze ---
    xml_content = SAMPLE_POB2.read_text(encoding="utf-8")
    resp = client.post(
        "/api/analyze",
        files={"file": ("sample_pob2.xml", xml_content, "application/xml")},
    )
    assert resp.status_code == 200, f"POST /api/analyze returned {resp.status_code}: {resp.text}"
    data = resp.json()
    assert "accessories" in data, f"Expected 'accessories' key in response: {list(data.keys())}"
    accessories = data["accessories"]
    assert isinstance(accessories, dict)

    # --- POST /api/gear/accessories ---
    resp2 = client.post(
        "/api/gear/accessories",
        files={"file": ("sample_pob2.xml", xml_content, "application/xml")},
    )
    assert resp2.status_code == 200, (
        f"POST /api/gear/accessories returned {resp2.status_code}: {resp2.text}"
    )
    data2 = resp2.json()
    assert "jewels" in data2, f"Expected 'jewels' in response: {list(data2.keys())}"
    assert "flasks" in data2, f"Expected 'flasks' in response: {list(data2.keys())}"
    assert "charms" in data2, f"Expected 'charms' in response: {list(data2.keys())}"
