"""Integration tests for backend.api using FastAPI TestClient."""

import sys
from pathlib import Path

from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import backend.api as api_mod

FIXTURES = _ROOT / "tests" / "fixtures"


def test_api_health_and_missing_compiled_returns_503(tmp_path: Path):
    app = api_mod.create_app(
        compiled_dir=tmp_path / "empty_compiled",
        economy_cache_path=tmp_path / "missing_cache.json",
    )
    client = TestClient(app)
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["compiled_loaded"] is False
    assert r.json()["economy_loaded"] is False

    code = (FIXTURES / "sample_pob2_code.txt").read_text(encoding="utf-8")
    r_an = client.post("/api/analyze", json={"build_input": code})
    assert r_an.status_code == 503


def test_api_analyze_real_compiled_and_modes():
    app = api_mod.create_app(
        compiled_dir=_ROOT / "data" / "compiled",
        economy_cache_path=_ROOT / "data" / "economy_cache.json",
    )
    client = TestClient(app)
    assert client.get("/api/health").json()["compiled_loaded"] is True
    assert client.get("/api/economy/status").status_code == 200

    bad = client.post("/api/analyze", json={"build_input": "invalid-garbage!!!"})
    assert bad.status_code == 400

    code = (FIXTURES / "sample_pob2_code.txt").read_text(encoding="utf-8")
    res = client.post("/api/analyze", json={"build_input": code, "mode": "balanced"})
    assert res.status_code == 200
    body = res.json()
    assert body["build"]["ascendancy"] == "Chronomancer"
    assert body["build"]["main_skill"] == "Flameblast"
    assert body["build"]["main_skill_icon"] and "Flameblast" in body["build"]["main_skill_icon"]
    assert isinstance(body["build"]["main_supports_detail"], list)
    assert body["economy"]["currency_icons"].get("Divine Orb")
    assert len(body["build"]["allocated_nodes"]) == body["build"]["allocated_count"]
    assert body["passive_additions"]
    assert body["tree_graph"]["nodes"]

    r_vis = client.get("/api/tree/visual")
    assert r_vis.status_code == 200
    vis = r_vis.json()
    assert len(vis["nodes"]) > 4000
    assert "skills.webp" in vis["sprite_coords"]
    assert "frame.webp" in vis["sprite_coords"]
    assert vis["edges"]

    res_bud = client.post("/api/analyze", json={"build_input": code, "mode": "dps", "max_budget_div": 5.0})
    assert res_bud.status_code == 200
    for uniq in res_bud.json()["item_recommendations"]["unique_upgrades"]:
        assert uniq["price_div"] is not None and uniq["price_div"] <= 5.0


def test_api_economy_sync_mocked(tmp_path: Path, monkeypatch):
    fake_snap = {
        "schema": "poe2_build_economy_v1",
        "league": "Conquerors of Wraeclast",
        "fetched_at": 1700000000.0,
        "rates": {"ex_per_div": 370.0},
        "currency_prices": {"Divine Orb": {"price_ex": 370.0, "price_div": 1.0}},
        "unique_prices": [],
        "errors": [],
    }
    monkeypatch.setattr(api_mod, "sync_economy", lambda league=None, cache_path=None: fake_snap)
    app = api_mod.create_app(
        compiled_dir=tmp_path / "empty",
        economy_cache_path=tmp_path / "cache.json",
    )
    client = TestClient(app)
    r = client.post("/api/economy/sync", json={"league": "Conquerors of Wraeclast"})
    assert r.status_code == 200
    assert r.json()["loaded"] is True
    assert r.json()["league"] == "Conquerors of Wraeclast"
