"""Tests for the planner API routes."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Skip entire module when required data files are missing
# ---------------------------------------------------------------------------

_COMPILED_DIR = Path("data/compiled")
_SKILL_CATALOG_PATH = _COMPILED_DIR / "skill_catalog.json"
_TREE_PATH = _COMPILED_DIR / "tree_1_0.json"

pytestmark = pytest.mark.skipif(
    not (_SKILL_CATALOG_PATH.exists() and _TREE_PATH.exists()),
    reason="Required compiled data files are missing",
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def client():
    """Create a TestClient backed by the real application (no PoB engine)."""
    from backend.api import create_app

    app = create_app(enable_pob_engine=False)
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_planner_skills_search(client: TestClient):
    """GET /api/planner/skills returns matching skills."""
    resp = client.get(
        "/api/planner/skills",
        params={"q": "Flameblast", "category": "spell", "limit": 10},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 1
    assert body["items"][0]["name"] == "Flameblast"


def test_planner_analyze_kit(client: TestClient):
    """POST /api/planner/analyze-kit returns expected DNA / archetype info."""
    payload = {
        "main_skill": "Flameblast",
        "secondary_skills": ["Archmage"],
    }
    resp = client.post("/api/planner/analyze-kit", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert "dna" in body
    assert "spirit_budget" in body
    assert "recommended_ascendancies" in body
    assert len(body["recommended_ascendancies"]) == 3
    assert "recommended_keystones" in body


def test_planner_analyze_kit_unknown(client: TestClient):
    """POST /api/planner/analyze-kit with an unknown skill returns 404."""
    payload = {
        "main_skill": "ThisSkillDoesNotExist12345",
        "secondary_skills": [],
    }
    resp = client.post("/api/planner/analyze-kit", json=payload)
    assert resp.status_code == 404


def test_planner_plan_endpoint(client: TestClient):
    """POST /api/planner/plan returns a full build plan."""
    payload = {
        "main_skill": "Flameblast",
        "secondary_skills": ["Archmage"],
        "use_pob_engine": False,
    }
    resp = client.post("/api/planner/plan", json=payload)
    assert resp.status_code == 200
    body = resp.json()

    # Top-level keys
    assert "kit_analysis" in body
    assert "route" in body
    assert "supports" in body
    assert "gear_blueprint" in body
    assert "export_code" in body
    assert len(body["export_code"]) > 0

    # Stage ordering invariant
    stages = body["route"]["stages"]
    assert stages["lv25"]["main_points"] <= stages["lv95"]["main_points"]


def test_planner_playstyle_and_trade_filters(client):
    res_kit = client.post(
        "/api/planner/analyze-kit",
        json={"main_skill": "Flameblast", "secondary_skills": ["Archmage"], "playstyle": "mana_stack"},
    )
    assert res_kit.status_code == 200
    data_kit = res_kit.json()
    assert data_kit["dna"]["playstyle"] == "mana_stack"
    assert len(data_kit["all_classes"]) == 10

    res_plan = client.post(
        "/api/planner/plan",
        json={
            "main_skill": "Flameblast",
            "secondary_skills": ["Archmage"],
            "playstyle": "hit_crit",
            "defense_pref": "es_ci",
            "use_pob_engine": False,
        },
    )
    assert res_plan.status_code == 200
    plan = res_plan.json()
    assert plan["kit_analysis"]["dna"]["playstyle"] == "hit_crit"
    assert "secondary_links" in plan
    w1 = next(s for s in plan["gear_blueprint"]["slots"] if s["slot"] == "Weapon 1")
    assert "?q=" in w1["trade_url"]
    assert w1["matched_filter_count"] >= 1
