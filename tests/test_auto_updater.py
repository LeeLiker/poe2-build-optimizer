"""Comprehensive tests for automatic PoB2 patch detection, dynamic tree discovery,
active-league economy switching, and dynamic asset serving.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.auto_updater import (
    AutoPatchManager,
    fetch_upstream_pob2_version,
    parse_semver,
)
from backend.live_economy import EconomyIndex
from backend.planner.pob_exporter import build_pob2_xml
from backend.pob_data.compiler import (
    REQUIRED_COMPILED_FILES,
    check_compiled_staleness,
    compute_pob_fingerprint,
    detect_latest_tree_dir,
    detect_latest_tree_source,
    get_pob_version_string,
    parse_tree_version_tuple,
    save_pob_meta,
)


def _create_fake_pob_dir(
    root: Path,
    pob_version: str = "0.28.1",
    tree_version: str = "1_0",
    with_webp: bool = True,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "manifest.xml").write_text(
        f'<?xml version="1.0"?><PoBVersion><Version branch="master" number="{pob_version}"/></PoBVersion>',
        encoding="utf-8",
    )
    (root / "GameVersions.lua").write_text(
        f'treeVersionList = {{ "{tree_version}" }}\n',
        encoding="utf-8",
    )
    tree_dir = root / "TreeData" / tree_version
    tree_dir.mkdir(parents=True, exist_ok=True)
    (tree_dir / "tree.lua").write_text("return { nodes = {}, groups = {}, constants = {} }\n", encoding="utf-8")
    if with_webp:
        (tree_dir / "skills.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
        (tree_dir / "frame.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
    data_dir = root / "Data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "Gems.lua").write_text("return {}\n", encoding="utf-8")
    (data_dir / "ModRunes.lua").write_text("return {}\n", encoding="utf-8")
    (data_dir / "ModItem.lua").write_text("return {}\n", encoding="utf-8")
    (data_dir / "TradeSiteStats.lua").write_text("return {}\n", encoding="utf-8")
    for sub in ("Uniques", "Bases", "Skills"):
        (data_dir / sub).mkdir(parents=True, exist_ok=True)
        (data_dir / sub / "sample.lua").write_text("return {}\n", encoding="utf-8")
    return root


def _seed_compiled_files(compiled_dir: Path, tree_version: str = "1_0") -> None:
    compiled_dir.mkdir(parents=True, exist_ok=True)
    for fname in REQUIRED_COMPILED_FILES:
        payload: Any = {}
        if fname == "tree_1_0.json":
            payload = {"version": tree_version, "tree_version": tree_version, "nodes": {}, "classes": [], "class_starts": {}}
        elif fname == "tree_visuals_1_0.json":
            payload = {"version": tree_version, "nodes": [], "edges": [], "groups": {}, "classes": [], "sprite_coords": {}}
        elif fname in ("runes.json", "liquid_emotions.json", "uniques.json", "bases.json"):
            payload = []
        (compiled_dir / fname).write_text(json.dumps(payload), encoding="utf-8")


def test_parse_tree_version_tuple_and_detect_latest_source(tmp_path: Path) -> None:
    assert parse_tree_version_tuple("1_0") == (1, 0)
    assert parse_tree_version_tuple("1_12") == (1, 12)
    assert parse_tree_version_tuple("2_0_1") == (2, 0, 1)
    assert parse_tree_version_tuple("legion") == ()
    assert parse_tree_version_tuple("bad") == ()

    pob = tmp_path / "PoB2"
    for ver in ("0_5", "1_0", "1_1", "2_0"):
        d = pob / "TreeData" / ver
        d.mkdir(parents=True, exist_ok=True)
        if ver == "0_5":
            (d / "tree.json").write_text("{}", encoding="utf-8")
        else:
            (d / "tree.lua").write_text("return {}", encoding="utf-8")
    (pob / "TreeData" / "legion").mkdir(parents=True, exist_ok=True)
    (pob / "TreeData" / "legion" / "tree.lua").write_text("return {}", encoding="utf-8")

    latest = detect_latest_tree_source(pob)
    assert latest is not None
    assert latest[0] == "2_0"
    assert latest[1] == pob / "TreeData" / "2_0" / "tree.lua"
    assert detect_latest_tree_dir(pob) == pob / "TreeData" / "2_0"


def test_pob_exporter_uses_dynamic_tree_version_field() -> None:
    tree_data = {
        "version": "1_1",
        "classes": [
            {
                "name": "Witch",
                "integerId": 0,
                "ascendancies": [{"name": "Infernalist", "internalId": "Witch1"}],
            }
        ],
    }
    xml = build_pob2_xml(
        class_name="Witch",
        ascendancy="Infernalist",
        level=90,
        main_skill_entry={"name": "Fireball", "gem_id": "Fireball", "variant_id": "Fireball"},
        support_entries=[],
        secondary_entries=[],
        route={"allocated_nodes": [1, 2], "ascendancy_nodes": []},
        tree_data=tree_data,
    )
    assert 'treeVersion="1_1"' in xml


def test_fingerprint_and_staleness_detection(tmp_path: Path) -> None:
    pob = _create_fake_pob_dir(tmp_path / "PoB2", pob_version="0.28.1", tree_version="1_0")
    compiled = tmp_path / "compiled"
    _seed_compiled_files(compiled, tree_version="1_0")

    assert get_pob_version_string(pob) == "0.28.1"
    fp1 = compute_pob_fingerprint(pob)

    # Compiled files are newer than sources and tree version matches -> seed_meta_needed
    stale, reason, _ = check_compiled_staleness(pob, compiled)
    assert stale is False
    assert reason == "seed_meta_needed"

    # Save meta -> up_to_date
    save_pob_meta(compiled, fp1)
    stale, reason, _ = check_compiled_staleness(pob, compiled)
    assert stale is False
    assert reason == "up_to_date"

    # Bump manifest.xml version -> pob_version_changed
    (pob / "manifest.xml").write_text(
        '<?xml version="1.0"?><PoBVersion><Version branch="master" number="0.29.0"/></PoBVersion>',
        encoding="utf-8",
    )
    stale, reason, _ = check_compiled_staleness(pob, compiled)
    assert stale is True
    assert "pob_version_changed" in reason

    # Restore manifest, add new TreeData/1_1/tree.lua -> tree_version_changed
    (pob / "manifest.xml").write_text(
        '<?xml version="1.0"?><PoBVersion><Version branch="master" number="0.28.1"/></PoBVersion>',
        encoding="utf-8",
    )
    t11 = pob / "TreeData" / "1_1"
    t11.mkdir(parents=True, exist_ok=True)
    (t11 / "tree.lua").write_text("return { nodes = {} }\n", encoding="utf-8")
    stale, reason, _ = check_compiled_staleness(pob, compiled)
    assert stale is True
    assert "tree_version_changed" in reason

    # Remove new tree, modify Gems.lua size/mtime -> pob_files_modified
    (t11 / "tree.lua").unlink()
    t11.rmdir()
    gems_path = pob / "Data" / "Gems.lua"
    gems_path.write_text("return { updated = true }\n", encoding="utf-8")
    os.utime(gems_path, (time.time() + 10, time.time() + 10))
    stale, reason, _ = check_compiled_staleness(pob, compiled)
    assert stale is True
    assert reason == "pob_files_modified"

    # Delete a required compiled file -> missing_compiled_files
    (compiled / "runes.json").unlink()
    stale, reason, _ = check_compiled_staleness(pob, compiled)
    assert stale is True
    assert "missing_compiled_files" in reason


def test_auto_patch_manager_recompiles_on_patch_and_switches_league(tmp_path: Path) -> None:
    pob = _create_fake_pob_dir(tmp_path / "PoB2", pob_version="0.28.1", tree_version="1_0")
    compiled = tmp_path / "compiled"
    _seed_compiled_files(compiled, tree_version="1_0")
    save_pob_meta(compiled, compute_pob_fingerprint(pob))

    class _FakeState:
        def __init__(self) -> None:
            self.pob_dir = pob
            self.compiled_dir = compiled
            self.economy_cache_path = tmp_path / "economy_cache.json"
            self.compiled = {"tree": {"version": "1_0", "nodes": {}}}
            self.tree_visuals = None
            self.skill_icons = {}
            self.item_affixes = None
            self.trade_stats = None
            self.skill_catalog = None
            self.data_revision = 1
            now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            self.economy_snap = {
                "league": "Conquerors of Wraeclast",
                "fetched_at": now_iso,
                "currency_prices": {"Divine Orb": {"price_ex": 100.0}},
            }
            self.economy_index = EconomyIndex(self.economy_snap)
            self.assets_refreshed = 0
            self.engine_restarted = 0

        def refresh_asset_dirs(self) -> None:
            self.assets_refreshed += 1

        def restart_pob_engine(self) -> None:
            self.engine_restarted += 1

    state = _FakeState()
    mgr = AutoPatchManager(state)

    # Simulate PoB2 updating to 0.29.0 with Tree 1_1
    (pob / "manifest.xml").write_text(
        '<?xml version="1.0"?><PoBVersion><Version branch="master" number="0.29.0"/></PoBVersion>',
        encoding="utf-8",
    )
    t11 = pob / "TreeData" / "1_1"
    t11.mkdir(parents=True, exist_ok=True)
    (t11 / "tree.lua").write_text("return { nodes = {} }\n", encoding="utf-8")

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with (
        patch("backend.auto_updater.compile_pob2_data", return_value={"tree_1_0.json": 123}) as m_pob,
        patch("backend.auto_updater.compile_tree_visuals", return_value={"version": "1_1", "nodes": []}),
        patch("backend.auto_updater.compile_skill_icons", return_value={}),
        patch("backend.auto_updater.compile_item_affixes", return_value={}),
        patch("backend.auto_updater.compile_trade_stats", return_value={}),
        patch("backend.auto_updater.compile_skill_catalog", return_value={}),
        patch("backend.auto_updater.get_leagues", return_value=[{"id": "dawn", "name": "Dawn of the Vaal"}]),
        patch(
            "backend.auto_updater.sync_economy",
            return_value={"league": "Dawn of the Vaal", "fetched_at": now_iso, "currency_prices": {}},
        ) as m_sync,
        patch("backend.auto_updater.fetch_upstream_pob2_version", return_value="0.29.1"),
    ):
        res = mgr.sync_all(force_pob=False, force_economy=False, check_upstream=True)

    assert m_pob.called
    assert m_sync.called
    assert res["recompiled"] is True
    assert res["economy_synced"] is True
    assert res["league_changed"] is True
    assert state.data_revision == 2
    assert state.assets_refreshed == 1
    assert state.engine_restarted == 1
    assert state.economy_index.league == "Dawn of the Vaal"
    assert res["status"]["pob_version"] == "0.29.0"
    assert res["status"]["upstream_pob_version"] == "0.29.1"
    assert res["status"]["pob_update_available"] is True
    assert res["status"]["tree_version"] == "1_1"
    assert res["status"]["compiled_stale"] is False


def test_parse_semver_and_upstream_fetch_fallback() -> None:
    assert parse_semver("0.29.0") > parse_semver("0.28.1")
    assert parse_semver("v1.0.0") == (1, 0, 0)
    assert parse_semver("unknown") == ()

    class _FakeResp:
        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> bool:
            return False

        def read(self, _n: int = -1) -> bytes:
            return b'<?xml version="1.0"?><PoBVersion><Version number="0.30.2"/></PoBVersion>'

    with patch("backend.auto_updater.urllib.request.urlopen", return_value=_FakeResp()):
        assert fetch_upstream_pob2_version() == "0.30.2"

    with patch("backend.auto_updater.urllib.request.urlopen", side_effect=OSError("offline")):
        assert fetch_upstream_pob2_version() is None

    # Numeric Unix timestamp age calculation
    from backend.auto_updater import _iso_age_seconds
    age_num = _iso_age_seconds(time.time() - 120.0)
    assert age_num is not None and 115.0 <= age_num <= 130.0
    assert _iso_age_seconds(datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")) is not None
    assert _iso_age_seconds(None) is None


def test_api_patch_status_sync_and_dynamic_tree_assets(tmp_path: Path) -> None:
    pob = _create_fake_pob_dir(tmp_path / "PoB2", pob_version="0.28.1", tree_version="1_0", with_webp=True)
    compiled = tmp_path / "compiled"
    _seed_compiled_files(compiled, tree_version="1_0")
    save_pob_meta(compiled, compute_pob_fingerprint(pob))
    econ_path = tmp_path / "economy_cache.json"
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    econ_path.write_text(
        json.dumps({"league": "Conquerors of Wraeclast", "fetched_at": now_iso, "currency_prices": {}, "rates": {}}),
        encoding="utf-8",
    )

    app = create_app(
        compiled_dir=compiled,
        economy_cache_path=econ_path,
        pob_dir=pob,
        enable_pob_engine=False,
        enable_auto_sync=False,
    )
    client = TestClient(app)

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    h = r_health.json()
    assert h["pob_version"] == "0.28.1"
    assert h["tree_version"] == "1_0"
    assert "data_revision" in h
    assert "pob_update_available" in h

    r_status = client.get("/api/system/patch-status")
    assert r_status.status_code == 200
    st = r_status.json()
    assert st["pob_version"] == "0.28.1"
    assert st["tree_version"] == "1_0"
    assert st["auto_watch_enabled"] is False

    # Dynamic asset route serves .webp with image/webp MIME type
    r_asset = client.get("/api/tree-assets/skills.webp")
    assert r_asset.status_code == 200
    assert r_asset.headers["content-type"].startswith("image/webp")

    # Path traversal blocked (both raw encoded and backslash)
    r_trav = client.get("/api/tree-assets/..%2F..%2Fmanifest.xml")
    assert r_trav.status_code in (403, 404)

    r_trav2 = client.get("/api/tree-assets/..\\..\\manifest.xml")
    assert r_trav2.status_code in (403, 404)

    with (
        patch("backend.auto_updater.get_leagues", return_value=[{"id": "c", "name": "Conquerors of Wraeclast"}]),
        patch(
            "backend.auto_updater.sync_economy",
            return_value={"league": "Conquerors of Wraeclast", "fetched_at": now_iso, "currency_prices": {}, "rates": {}},
        ),
        patch("backend.auto_updater.fetch_upstream_pob2_version", return_value="0.28.1"),
    ):
        r_sync = client.post("/api/system/sync", json={"force_pob": False, "force_economy": True, "check_upstream": True})
    assert r_sync.status_code == 200
    body = r_sync.json()
    assert body["economy_synced"] is True
    assert body["status"]["pob_update_available"] is False
    assert body["economy"]["league"] == "Conquerors of Wraeclast"
