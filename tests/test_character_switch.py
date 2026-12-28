"""Tests for live PoE 2 character-switch auto-detection, party exclusion & config discovery."""

from __future__ import annotations

from pathlib import Path
import time

from backend.live_session import (
    LiveSessionManager,
    discover_config_characters,
    parse_client_log_lines,
)


def test_party_member_excluded_and_cannot_hijack_active_character() -> None:
    lines = [
        '2026/12/26 21:42:53 1 1 [INFO Client 1] : dibular (Sorceress) is now level 4',
        '2026/12/26 21:56:13 2 1 [INFO Client 1] : charliekirkicular has joined the area.',
        '2026/12/26 22:00:16 3 1 [INFO Client 1] : charliekirkicular (Warrior) is now level 5',
        '2026/12/26 22:18:00 4 1 [INFO Client 1] : charliekirkicular has left the area.',
    ]
    st = parse_client_log_lines(lines)
    assert "dibular" in st["seen_characters"]
    assert "charliekirkicular" not in st["seen_characters"]
    assert "charliekirkicular" in st["party_members"]
    assert st["active_character"] == "dibular"


def test_full_file_roster_scan_finds_older_character_beyond_tail(tmp_path: Path) -> None:
    log_path = tmp_path / "Client.txt"
    filler = "2026/12/20 12:00:00 1 1 [INFO Client 1] #Someone: " + ("x" * 180) + "\n"
    content = (
        '2026/12/18 22:39:36 1 1 [INFO Client 1] : kyhia (Sorceress) is now level 22\n'
        '2026/12/18 22:40:00 2 1 [DEBUG Client 1] Generating level 20 area "G2_3" with seed 1\n'
        + (filler * 2600)  # > 550KB filler pushing kyhia well past old 350KB tail
        + '2026/12/26 22:11:07 3 1 [INFO Client 1] : dibular (Sorceress) is now level 4\n'
    )
    log_path.write_text(content, encoding="utf-8")
    mgr = LiveSessionManager(session_path=tmp_path / "live_session.json")
    mgr.set_client_txt_path(str(log_path))
    st = mgr.get_status()
    names = {c["name"] for c in st["seen_characters"]}
    assert "kyhia" in names
    assert "dibular" in names


def test_discover_config_characters_parses_active_builds(tmp_path: Path) -> None:
    ini = tmp_path / "poe2_production_Config.ini"
    ini.write_text(
        '[GENERAL]\naccount_name=\n'
        'active_builds=[{"character":"Zolaen","path":"file:a.build"},{"character":"kyhia","path":"online:Xjl7lTq"}]\n',
        encoding="utf-8",
    )
    chars = discover_config_characters(config_path=ini)
    assert [c["name"] for c in chars] == ["Zolaen", "kyhia"]
    assert chars[1]["build_path"] == "online:Xjl7lTq"


def test_login_switch_to_act2_area_auto_switches_dibular_to_kyhia() -> None:
    lines = [
        '2026/12/18 22:39:36 1 1 [INFO Client 1] : kyhia (Sorceress) is now level 22',
        '2026/12/18 22:39:40 2 1 [DEBUG Client 1] Generating level 20 area "G2_3" with seed 1',
        '2026/12/26 22:11:07 3 1 [INFO Client 2] : dibular (Sorceress) is now level 4',
        '2026/12/26 22:13:51 4 1 [DEBUG Client 2] Generating level 3 area "G1_3" with seed 2',
        '2026/12/28 22:56:36 5 1 [INFO Client 3] [SCENE] Set Source [(unknown)]',
        '2026/12/28 22:56:57 6 1 [INFO Client 3] Connected to par.login.pathofexile2.com in 0ms.',
        '2026/12/28 22:58:46 7 1 [DEBUG Client 3] Generating level 20 area "G2_3" with seed 3',
        '2026/12/28 22:58:47 8 1 [INFO Client 3] [SCENE] Set Source [The Halani Gates]',
    ]
    st = parse_client_log_lines(lines)
    assert st["active_character"] == "kyhia"
    assert st["active_character_source"] == "area_match"
    assert st["character_uncertain"] is False
    assert st["act_label"] == "Act 2"
    assert st["zone_name"] == "The Halani Gates"


def test_reverse_switch_back_to_act1_auto_switches_kyhia_to_dibular() -> None:
    lines = [
        '2026/12/18 22:39:36 1 1 [INFO Client 1] : kyhia (Sorceress) is now level 22',
        '2026/12/18 22:39:40 2 1 [DEBUG Client 1] Generating level 20 area "G2_3" with seed 1',
        '2026/12/26 22:11:07 3 1 [INFO Client 2] : dibular (Sorceress) is now level 4',
        '2026/12/26 22:13:51 4 1 [DEBUG Client 2] Generating level 3 area "G1_3" with seed 2',
        '2026/12/28 22:56:36 5 1 [INFO Client 3] [SCENE] Set Source [(unknown)]',
        '2026/12/28 22:58:46 6 1 [DEBUG Client 3] Generating level 20 area "G2_3" with seed 3',
        '2026/12/28 23:10:00 7 1 [INFO Client 3] [SCENE] Set Source [(unknown)]',
        '2026/12/28 23:10:25 8 1 [DEBUG Client 3] Generating level 3 area "G1_3" with seed 4',
    ]
    st = parse_client_log_lines(lines)
    assert st["active_character"] == "dibular"
    assert st["active_character_source"] == "area_match"
    assert st["character_uncertain"] is False


def test_whois_updates_level_class_and_active_character() -> None:
    lines = [
        '2026/12/26 22:11:07 1 1 [INFO Client 1] : dibular (Sorceress) is now level 4',
        '2026/12/28 23:15:00 2 1 [INFO Client 1] : Zolaen is a level 67 Invoker in the Conquerors of Wraeclast league.',
    ]
    st = parse_client_log_lines(lines)
    assert st["active_character"] == "Zolaen"
    assert st["active_character_source"] == "whois"
    assert st["seen_characters"]["Zolaen"]["level"] == 67
    assert st["seen_characters"]["Zolaen"]["class_name"] == "Invoker"


def test_stale_pin_auto_releases_on_newer_login_switch(tmp_path: Path) -> None:
    log_path = tmp_path / "Client.txt"
    log_path.write_text(
        '2026/12/18 22:39:36 1 1 [INFO Client 1] : kyhia (Sorceress) is now level 22\n'
        '2026/12/18 22:39:40 2 1 [DEBUG Client 1] Generating level 20 area "G2_3" with seed 1\n'
        '2026/12/26 22:11:07 3 1 [INFO Client 2] : dibular (Sorceress) is now level 4\n',
        encoding="utf-8",
    )
    mgr = LiveSessionManager(session_path=tmp_path / "live_session.json")
    mgr.set_client_txt_path(str(log_path))
    mgr.pin_character("dibular")
    mgr._pinned_at_ts = time.time() - 60.0  # Simulate pin made 60s before switch
    assert mgr.get_status()["character_name"] == "dibular"

    # Append a newer login/switch event into Act 2 Lv 20
    future_ts = time.strftime("%Y/%m/%d %H:%M:%S", time.localtime(time.time() + 10))
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f'{future_ts} 4 1 [INFO Client 3] [SCENE] Set Source [(unknown)]\n')
        fh.write(f'{future_ts} 5 1 [DEBUG Client 3] Generating level 20 area "G2_3" with seed 9\n')

    st = mgr.get_status()
    assert st["pinned_character"] == ""
    assert st["character_name"] == "kyhia"


def test_ambiguous_same_level_switch_flags_uncertain() -> None:
    lines = [
        '2026/12/20 12:00:00 1 1 [INFO Client 1] : AlphaMage (Sorceress) is now level 50',
        '2026/12/20 12:00:10 2 1 [DEBUG Client 1] Generating level 50 area "G3_1" with seed 1',
        '2026/12/21 12:00:00 3 1 [INFO Client 2] : BetaBow (Ranger) is now level 50',
        '2026/12/21 12:00:10 4 1 [DEBUG Client 2] Generating level 50 area "G3_1" with seed 2',
        '2026/12/22 12:00:00 5 1 [INFO Client 3] [SCENE] Set Source [(unknown)]',
        '2026/12/22 12:00:20 6 1 [DEBUG Client 3] Generating level 50 area "G3_1" with seed 3',
    ]
    st = parse_client_log_lines(lines)
    assert st["character_uncertain"] is True
    assert "pick active character" in st["switch_hint"].lower()
