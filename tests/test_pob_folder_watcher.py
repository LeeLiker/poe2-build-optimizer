"""Isolated tests for PoB2 folder watcher, per-character XML auto-binding & Ctrl+S auto-reload."""

from __future__ import annotations

import os
from pathlib import Path
import re
import time

from fastapi.testclient import TestClient

from backend.api import create_app
from backend.live_session import LiveSessionManager
from backend.pob_parser import parse_build

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_XML = REPO_ROOT / "tests" / "fixtures" / "sample_pob2.xml"


def _make_xml_with_trimmed_nodes(drop_count: int = 0) -> str:
    xml = SAMPLE_XML.read_text(encoding="utf-8")
    if drop_count <= 0:
        return xml
    m = re.search(r'nodes="([^"]+)"', xml)
    assert m is not None
    nodes = [n for n in m.group(1).split(",") if n.strip()]
    kept = nodes[:-drop_count]
    return xml[: m.start(1)] + ",".join(kept) + xml[m.end(1) :]


def _make_manager(tmp_path: Path, client_lines: list[str]) -> tuple[LiveSessionManager, Path, Path]:
    builds_dir = tmp_path / "pob_builds"
    builds_dir.mkdir(parents=True, exist_ok=True)
    client_txt = tmp_path / "Client.txt"
    client_txt.write_text("\n".join(client_lines) + "\n", encoding="utf-8")
    cfg_ini = tmp_path / "poe2_production_Config.ini"
    cfg_ini.write_text("", encoding="utf-8")
    mgr = LiveSessionManager(
        session_path=tmp_path / "live_session.json",
        pob_builds_dirs=[builds_dir],
        config_ini_path=cfg_ini,
    )
    mgr.set_client_txt_path(str(client_txt))
    return mgr, builds_dir, client_txt


def test_new_character_auto_discovers_saved_pob_xml(tmp_path: Path) -> None:
    mgr, builds_dir, _ = _make_manager(
        tmp_path,
        [
            "2026/12/29 01:00:00 12345 abc [INFO Client 1] : NovaStarter (Sorceress) is now level 5",
        ],
    )
    # Unrelated XML must NOT be falsely auto-bound to NovaStarter
    (builds_dir / "Imported build.xml").write_text(_make_xml_with_trimmed_nodes(0), encoding="utf-8")

    st0 = mgr.get_status()
    assert st0["character_name"] == "NovaStarter"
    assert st0["character_pob_linked"] is False
    assert "NovaStarter.xml" in st0["character_pob_hint"]

    # Now user imports & saves NovaStarter.xml in PoB2
    p_xml = builds_dir / "NovaStarter.xml"
    p_xml.write_text(_make_xml_with_trimmed_nodes(0), encoding="utf-8")

    st1 = mgr.get_status()
    assert st1["character_pob_linked"] is True
    assert st1["character_pob_name"] == "NovaStarter"
    assert Path(st1["character_pob_path"]) == p_xml
    assert st1["character_build_revision"] != ""
    assert "<PathOfBuilding" in (mgr.get_active_build_input() or "")


def test_pob_ctrl_s_auto_reload_bumps_revision_and_updates_nodes(tmp_path: Path) -> None:
    mgr, builds_dir, _ = _make_manager(
        tmp_path,
        [
            "2026/12/29 01:00:00 12345 abc [INFO Client 1] : NovaStarter (Sorceress) is now level 20",
        ],
    )
    p_xml = builds_dir / "NovaStarter.xml"
    p_xml.write_text(_make_xml_with_trimmed_nodes(0), encoding="utf-8")
    st1 = mgr.get_status()
    nodes_1 = len(parse_build(mgr.get_active_build_input() or "")["tree"]["allocated_nodes"])
    rev_1 = st1["character_build_revision"]

    # Simulate PoB2 Ctrl+S with 3 removed passive nodes and newer mtime
    p_xml.write_text(_make_xml_with_trimmed_nodes(3), encoding="utf-8")
    future = time.time() + 10.0
    os.utime(p_xml, (future, future))

    st2 = mgr.get_status()
    nodes_2 = len(parse_build(mgr.get_active_build_input() or "")["tree"]["allocated_nodes"])
    assert st2["character_build_revision"] != rev_1
    assert nodes_2 == nodes_1 - 3


def test_character_switch_auto_swaps_pob_trees(tmp_path: Path) -> None:
    mgr, builds_dir, _ = _make_manager(
        tmp_path,
        [
            "2026/12/29 01:00:00 12345 abc [INFO Client 1] : kyhia (Sorceress) is now level 22",
            "2026/12/29 01:01:00 12345 abc [INFO Client 1] : dibular (Witch) is now level 50",
            "2026/12/29 01:02:00 12345 abc [INFO Client 1] : Zolaen (Ranger) is now level 12",
        ],
    )
    (builds_dir / "kyhia.xml").write_text(_make_xml_with_trimmed_nodes(0), encoding="utf-8")
    (builds_dir / "dibular_lv50.xml").write_text(_make_xml_with_trimmed_nodes(5), encoding="utf-8")

    # kyhia -> full nodes
    mgr.pin_character("kyhia", "Sorceress", 22)
    st_k = mgr.get_status()
    assert st_k["character_pob_linked"] is True
    assert st_k["character_pob_name"] == "kyhia"
    nodes_k = len(parse_build(mgr.get_active_build_input() or "")["tree"]["allocated_nodes"])

    # dibular -> token prefix match (dibular_lv50.xml), 5 fewer nodes
    mgr.pin_character("dibular", "Witch", 50)
    st_d = mgr.get_status()
    assert st_d["character_pob_linked"] is True
    assert st_d["character_pob_name"] == "dibular_lv50"
    assert st_d["character_build_revision"] != st_k["character_build_revision"]
    nodes_d = len(parse_build(mgr.get_active_build_input() or "")["tree"]["allocated_nodes"])
    assert nodes_d == nodes_k - 5

    # Zolaen -> no matching XML
    mgr.pin_character("Zolaen", "Ranger", 12)
    st_z = mgr.get_status()
    assert st_z["character_pob_linked"] is False
    assert "Zolaen.xml" in st_z["character_pob_hint"]

    # Back to kyhia -> full nodes restored
    mgr.pin_character("kyhia", "Sorceress", 22)
    st_k2 = mgr.get_status()
    assert st_k2["character_pob_linked"] is True
    assert st_k2["character_pob_name"] == "kyhia"
    nodes_k2 = len(parse_build(mgr.get_active_build_input() or "")["tree"]["allocated_nodes"])
    assert nodes_k2 == nodes_k


def test_manual_bind_and_unbind_persists_across_restart(tmp_path: Path) -> None:
    builds_dir = tmp_path / "pob_builds"
    builds_dir.mkdir(parents=True, exist_ok=True)
    custom_xml = builds_dir / "MyCustomFlameblast.xml"
    custom_xml.write_text(_make_xml_with_trimmed_nodes(0), encoding="utf-8")
    client_txt = tmp_path / "Client.txt"
    client_txt.write_text(
        "2026/12/29 01:00:00 12345 abc [INFO Client 1] : kyhia (Sorceress) is now level 22\n",
        encoding="utf-8",
    )

    app = create_app(economy_cache_path=tmp_path / "economy_cache.json", enable_pob_engine=False)
    state = app.state.optimizer_state
    state.live_session = LiveSessionManager(
        session_path=tmp_path / "live_session.json",
        pob_builds_dirs=[builds_dir],
        config_ini_path=tmp_path / "empty.ini",
    )
    client = TestClient(app)

    r_bind = client.post(
        "/api/live/select-character",
        json={
            "client_txt_path": str(client_txt),
            "character_name": "kyhia",
            "pob_file_path": str(custom_xml),
            "bind_to_character": True,
        },
    )
    assert r_bind.status_code == 200
    body = r_bind.json()
    assert body["character_pob_linked"] is True
    assert body["character_pob_name"] == "MyCustomFlameblast"

    # Restart simulation: fresh LiveSessionManager loads persisted binding
    restarted = LiveSessionManager(
        session_path=tmp_path / "live_session.json",
        pob_builds_dirs=[builds_dir],
        config_ini_path=tmp_path / "empty.ini",
    )
    st_r = restarted.get_status()
    assert st_r["character_pob_linked"] is True
    assert st_r["character_pob_name"] == "MyCustomFlameblast"

    # Unbind via API
    r_un = client.post(
        "/api/live/select-character",
        json={"character_name": "kyhia", "unbind_character_pob": True},
    )
    assert r_un.status_code == 200
    assert r_un.json()["character_pob_linked"] is False
