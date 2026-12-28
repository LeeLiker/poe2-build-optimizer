"""Unit tests for single-port production serving and one-click launcher."""

from __future__ import annotations

import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path

from fastapi.testclient import TestClient

from backend.api import create_app


def _make_client() -> TestClient:
    return TestClient(create_app(enable_pob_engine=False))


def test_root_serves_production_index_html() -> None:
    client = _make_client()
    res = client.get("/")
    assert res.status_code == 200
    assert '<div id="root"></div>' in res.text
    assert "PoE 2 Build Optimizer" in res.text


def test_gothic_assets_served_from_root() -> None:
    client = _make_client()
    for name in ("header_crest_banner.png", "slot_frame_gold_9slice.png", "flask_life_bottle.png"):
        res = client.get(f"/ui-gothic/{name}")
        assert res.status_code == 200
        assert res.headers.get("content-type", "").startswith("image/png")
        assert len(res.content) > 1000


def test_api_health_not_shadowed_by_static_mount() -> None:
    client = _make_client()
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"


def test_overlay_app_redirect() -> None:
    client = _make_client()
    res = client.get("/overlay-app", follow_redirects=False)
    assert res.status_code in (302, 307)
    assert res.headers.get("location") == "/?overlay=1"


def test_launcher_script_helpers() -> None:
    script = Path(__file__).resolve().parents[1] / "launch_command_center.pyw"
    assert script.is_file()
    loader = SourceFileLoader("launch_command_center", str(script))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    assert mod.is_backend_up("http://127.0.0.1:59999", timeout=0.2) is False
    ico = Path(__file__).resolve().parents[1] / "poe2_gothic.ico"
    assert ico.is_file() and ico.stat().st_size > 1000
