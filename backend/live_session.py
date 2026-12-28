"""Live Steam Client.txt tracker & shared active-session store for PoE 2 Command Center.

Zero memory reading, 100% GGG ToS safe:
- Reads Steam's libraryfolders.vdf to auto-locate Path of Exile 2's Client.txt
- Tails Client.txt incrementally to track active character, class, level, deaths,
  account name, current zone, Act/Town/Map/Trial context, and real Maps/hr
- Auto-discovers local PoB2 XML builds in Documents/Path of Building (PoE2)/Builds
- Shares active build / Skill Plan / equipped overrides between Web App & Overlay
"""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import unquote

DEFAULT_SESSION_PATH = "data/live_session.json"
_TAIL_BYTES = 350_000

_TS_RE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})")
_GEN_AREA_RE = re.compile(r'Generating level (\d+) area "([^"]+)"')
_SCENE_RE = re.compile(r"\[SCENE\] Set Source \[([^\]]+)\]")
_LOADING_RE = re.compile(r"\[LOADING SCREEN\] \(([^)]+)\)")
_LEVEL_UP_RE = re.compile(r"\] : ([^:\r\n]+?) \(([^)\r\n]+)\) is now level (\d+)")
_SLAIN_RE = re.compile(r"\] : ([^:\r\n]+?) has been slain\.")
_ACCOUNT_RE = re.compile(r"accountName=([^&'\s]+)")
_JOINED_AREA_RE = re.compile(r"\] : ([^:\r\n]+?) has joined the area\.")
_LEFT_AREA_RE = re.compile(r"\] : ([^:\r\n]+?) has left the area\.")
_LOGIN_SWITCH_RE = re.compile(
    r"Connected to [^\s]+\.login\.pathofexile2\.com|\[SCENE\] Set Source \[\(unknown\)\]|\*\*\*\*\* LOG FILE OPENING \*\*\*\*\*"
)
_WHOIS_RE = re.compile(
    r"\] : ([^:\r\n]+?) is a level (\d+) ([^(\r\n]+?) in the (.+?) league\.",
    re.I,
)
_FULL_PARSE_LIMIT_BYTES = 8_000_000
_ROSTER_SCAN_MAX_BYTES = 25_000_000
_RECENT_TAIL_BYTES = 2_000_000
_ROSTER_KEYWORDS = (
    "is now level",
    "has joined the area.",
    "has left the area.",
    "has been slain.",
    "is a level ",
    "accountName=",
    "Generating level ",
    ".login.pathofexile2.com",
    "Set Source [(unknown)]",
    "LOG FILE OPENING",
)

_TOWN_KEYWORDS = ("town", "hideout", "refuge", "encampment", "ziggurat refuge", "kingsmarch")
_TRIAL_KEYWORDS = ("trial", "sanctum", "ultimatum", "sekhema", "chaos")


def _parse_ts(line: str) -> float:
    m = _TS_RE.match(line)
    if not m:
        return 0.0
    try:
        return datetime.strptime(m.group(1), "%Y/%m/%d %H:%M:%S").timestamp()
    except ValueError:
        return 0.0


def _classify_area(area_code: str, zone_name: str, area_level: int) -> tuple[str, str]:
    """Return (context_mode, act_label) for a PoE 2 area code/name."""
    code_l = (area_code or "").lower()
    zone_l = (zone_name or "").lower()
    combined = f"{code_l} {zone_l}"

    # Act label
    if code_l.startswith("g1_") or "clearfell" in zone_l:
        act_label = "Act 1"
    elif code_l.startswith("g2_"):
        act_label = "Act 2"
    elif code_l.startswith("g3_"):
        act_label = "Act 3"
    elif code_l.startswith("c1_"):
        act_label = "Cruel Act 1"
    elif code_l.startswith("c2_"):
        act_label = "Cruel Act 2"
    elif code_l.startswith("c3_"):
        act_label = "Cruel Act 3"
    elif area_level >= 65:
        act_label = "Endgame"
    else:
        act_label = "Campaign"

    if any(k in combined for k in _TOWN_KEYWORDS):
        return ("town_hideout", act_label)
    if any(k in combined for k in _TRIAL_KEYWORDS):
        return ("trial", "Trial" if area_level < 65 else "Endgame Trial")
    if area_level >= 65 or code_l.startswith(("map", "endgame", "citadel", "breach", "simulacrum")):
        return ("endgame_map", "Endgame")
    return ("leveling", act_label)


def discover_steam_client_txt() -> Path | None:
    """Auto-locate PoE 2 Client.txt across all Steam library folders + Standalone fallback."""
    candidates: list[Path] = []
    vdf = Path(r"C:\Program Files (x86)\Steam\steamapps\libraryfolders.vdf")
    if vdf.is_file():
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(r'"path"\s+"([^"]+)"', text):
                lib = Path(m.group(1).replace("\\\\", "\\"))
                candidates.append(lib / "steamapps" / "common" / "Path of Exile 2" / "logs" / "Client.txt")
        except OSError:
            pass

    for fallback in (
        r"E:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"D:\SteamLibrary\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"D:\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"E:\Steam\steamapps\common\Path of Exile 2\logs\Client.txt",
        r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
    ):
        candidates.append(Path(fallback))

    seen: set[str] = set()
    for p in candidates:
        key = str(p).lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def discover_local_pob_builds(extra_dirs: list[Path] | None = None) -> list[dict[str, Any]]:
    """Find saved PoB2 XML builds in standard Windows Documents & Desktop folders."""
    if extra_dirs is not None:
        dirs = [Path(d) for d in extra_dirs]
    else:
        user_prof = Path(os.environ.get("USERPROFILE", r"C:\Users\karad"))
        dirs = [
            user_prof / "Documents" / "Path of Building (PoE2)" / "Builds",
            user_prof / "OneDrive" / "Documents" / "Path of Building (PoE2)" / "Builds",
            user_prof / "Desktop" / "PoB2" / "Builds",
        ]
    found: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    for d in dirs:
        if not d.is_dir():
            continue
        try:
            for xml_path in d.rglob("*.xml"):
                norm = str(xml_path.resolve()).lower()
                if norm in seen_paths:
                    continue
                seen_paths.add(norm)
                st = xml_path.stat()
                found.append({
                    "name": xml_path.stem,
                    "path": str(xml_path),
                    "mtime": st.st_mtime,
                })
        except OSError:
            continue
    found.sort(key=lambda x: x["mtime"], reverse=True)
    return found


def discover_config_characters(config_path: Path | None = None) -> list[dict[str, Any]]:
    """Read player's own characters from PoE 2's poe2_production_Config.ini active_builds."""
    user_prof = Path(os.environ.get("USERPROFILE", r"C:\Users\karad"))
    candidates = (
        [config_path]
        if config_path is not None
        else [
            user_prof / "Documents" / "My Games" / "Path of Exile 2" / "poe2_production_Config.ini",
            user_prof / "OneDrive" / "Documents" / "My Games" / "Path of Exile 2" / "poe2_production_Config.ini",
        ]
    )
    out: list[dict[str, Any]] = []
    seen_lower: set[str] = set()
    for p in candidates:
        if p is None or not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line.startswith("active_builds="):
                continue
            payload = line[len("active_builds="):].strip()
            try:
                items = json.loads(payload)
            except ValueError:
                continue
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                cname = str(item.get("character") or "").strip()
                if not cname or cname.lower() in seen_lower:
                    continue
                seen_lower.add(cname.lower())
                out.append({
                    "name": cname,
                    "build_path": str(item.get("path") or ""),
                })
        break
    return out


def _match_character_for_area(
    seen_chars: dict[str, dict[str, Any]],
    party_members: set[str],
    area_lvl: int,
    act_lbl: str,
    is_combat: bool,
    switch_pending: bool,
    active_char: str,
) -> tuple[str, str, bool, str]:
    """Return (matched_char, source, uncertain, hint) for an area transition."""
    active_info = seen_chars.get(active_char) or {}
    active_lvl = int(active_info.get("level") or 0)
    active_act = str(active_info.get("last_act") or "")

    # Check if we even need to re-evaluate the active character
    level_mismatch = (
        is_combat
        and active_lvl > 0
        and ((area_lvl - active_lvl >= 6) or (active_lvl - area_lvl >= 10))
    )
    need_eval = switch_pending or level_mismatch or not active_char
    if not need_eval:
        return ("", "", False, "")

    candidates: list[tuple[float, dict[str, Any]]] = []
    if is_combat and area_lvl > 0:
        for ch in seen_chars.values():
            cname = str(ch.get("name") or "")
            if not cname or cname.lower() in party_members:
                continue
            clvl = int(ch.get("level") or 0)
            if clvl <= 0:
                continue
            diff = abs(clvl - area_lvl)
            if area_lvl >= 65:
                if clvl < 60:
                    continue
            elif diff > 8:
                continue
            c_act = str(ch.get("last_act") or "")
            score = (
                float(diff)
                - (1.5 if clvl >= area_lvl - 2 else 0.0)
                - (2.0 if (c_act and c_act == act_lbl) else 0.0)
            )
            candidates.append((score, ch))
    elif switch_pending and act_lbl and act_lbl != "Campaign":
        act_matches = [
            ch for ch in seen_chars.values()
            if str(ch.get("name") or "").lower() not in party_members
            and str(ch.get("last_act") or "") == act_lbl
            and int(ch.get("level") or 0) > 0
        ]
        if len(act_matches) == 1 and act_matches[0].get("name") != active_char:
            best = act_matches[0]
            return (
                str(best["name"]),
                "area_match",
                False,
                f"Auto-matched to {best['name']} (Lv {best.get('level', 0)}) for {act_lbl}",
            )
        if switch_pending and active_act and active_act != act_lbl and len(act_matches) > 1:
            return (
                "",
                "",
                True,
                f"Character switch detected ({act_lbl} · Area Lv {area_lvl}) — pick active character or level up once.",
            )
        return ("", "", False, "")

    candidates.sort(key=lambda pair: (pair[0], -int(pair[1].get("level") or 0)))
    if len(candidates) == 1 or (
        len(candidates) >= 2 and (candidates[1][0] - candidates[0][0]) >= 3.0
    ):
        best = candidates[0][1]
        bname = str(best["name"])
        blvl = int(best.get("level") or 0)
        return (
            bname,
            "area_match",
            False,
            f"Auto-matched to {bname} (Lv {blvl}) for {act_lbl} Area Lv {area_lvl}",
        )

    if switch_pending or (is_combat and active_lvl > 0 and abs(area_lvl - active_lvl) >= 8):
        return (
            "",
            "",
            True,
            f"Character switch detected ({act_lbl} · Area Lv {area_lvl}) — pick active character or level up once.",
        )
    return ("", "", False, "")


def parse_client_log_lines(
    lines: list[str],
    state: dict[str, Any] | None = None,
    confirmed_characters: set[str] | None = None,
) -> dict[str, Any]:
    """Parse PoE 2 Client.txt lines incrementally into a live context dict."""
    s: dict[str, Any] = dict(state) if state else {
        "account_name": "",
        "area_code": "",
        "area_level": 0,
        "zone_name": "",
        "context_mode": "town_hideout",
        "act_label": "Act 1",
        "zone_entered_ts": 0.0,
        "last_event_ts": 0.0,
        "game_running": False,
        "seen_characters": {},
        "last_leveled_char": "",
        "active_character": "",
        "active_character_source": "",
        "char_switch_pending": False,
        "last_switch_ts": 0.0,
        "character_uncertain": False,
        "switch_hint": "",
        "party_members": [],
        "deaths_by_char": {},
        "map_durations_sec": [],
        "current_map_start_ts": 0.0,
    }
    seen_chars: dict[str, dict[str, Any]] = {
        k: dict(v) for k, v in (s.get("seen_characters") or {}).items() if isinstance(v, dict)
    }
    deaths: dict[str, int] = dict(s.get("deaths_by_char") or {})
    map_durs: list[float] = list(s.get("map_durations_sec") or [])
    party_members: set[str] = {str(x).lower() for x in (s.get("party_members") or [])}
    confirmed_lower: set[str] = {str(x).lower() for x in (confirmed_characters or set()) if x}

    # Remove previously recorded party members unless confirmed as own character
    for cname in list(seen_chars.keys()):
        if cname.lower() in party_members and cname.lower() not in confirmed_lower:
            seen_chars.pop(cname, None)

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        ts = _parse_ts(line)
        if ts > 0:
            s["last_event_ts"] = ts

        if "Closing game gracefully" in line:
            s["game_running"] = False
            s["char_switch_pending"] = True
            if ts > 0:
                s["last_switch_ts"] = ts
            continue

        if _LOGIN_SWITCH_RE.search(line):
            s["char_switch_pending"] = True
            if ts > 0:
                s["last_switch_ts"] = ts
            if "Connected to " in line:
                s["game_running"] = True
            continue

        if "Connected to " in line or "[WINDOW] Gained focus" in line:
            s["game_running"] = True

        m_acc = _ACCOUNT_RE.search(line)
        if m_acc:
            s["account_name"] = unquote(m_acc.group(1)).strip()

        # Other players joining/leaving the area are party members — never the local player!
        m_join = _JOINED_AREA_RE.search(line)
        m_left = _LEFT_AREA_RE.search(line)
        if m_join or m_left:
            pname = (m_join or m_left).group(1).strip()  # type: ignore[union-attr]
            if pname and " " not in pname and pname.lower() not in confirmed_lower:
                party_members.add(pname.lower())
                for k in list(seen_chars.keys()):
                    if k.lower() == pname.lower():
                        seen_chars.pop(k, None)
                if str(s.get("active_character") or "").lower() == pname.lower():
                    s["active_character"] = ""
                    s["active_character_source"] = ""
                if str(s.get("last_leveled_char") or "").lower() == pname.lower():
                    s["last_leveled_char"] = ""
            continue

        m_gen = _GEN_AREA_RE.search(line)
        if m_gen:
            prev_mode = s.get("context_mode")
            prev_start = float(s.get("current_map_start_ts") or 0.0)
            if prev_mode == "endgame_map" and prev_start > 0 and ts > prev_start:
                dur = ts - prev_start
                if 25.0 <= dur <= 3600.0:
                    map_durs.append(round(dur, 1))
                    map_durs = map_durs[-20:]
                s["current_map_start_ts"] = 0.0

            area_lvl = int(m_gen.group(1))
            area_code = m_gen.group(2).strip()
            s["area_level"] = area_lvl
            s["area_code"] = area_code
            s["zone_entered_ts"] = ts
            s["game_running"] = True
            mode, act_lbl = _classify_area(area_code, "", area_lvl)
            if area_code.lower().endswith("_town"):
                s["zone_name"] = "Town"
            elif area_code.lower().endswith("hideout"):
                s["zone_name"] = "Hideout"
            else:
                s["zone_name"] = area_code.replace("_", " ")
            s["context_mode"] = mode
            s["act_label"] = act_lbl
            if mode == "endgame_map":
                s["current_map_start_ts"] = ts

            is_combat = (
                mode in ("leveling", "endgame_map", "trial")
                and not area_code.lower().endswith("_town")
                and "hideout" not in area_code.lower()
            )
            active_char = str(s.get("active_character") or s.get("last_leveled_char") or "")
            if active_char and not s.get("char_switch_pending") and is_combat:
                ac_info = seen_chars.get(active_char)
                if ac_info is not None:
                    ac_lvl = int(ac_info.get("level") or 0)
                    if ac_lvl == 0 or abs(ac_lvl - area_lvl) <= 8:
                        ac_info["last_area_level"] = area_lvl
                        ac_info["last_act"] = act_lbl

            matched, m_src, uncertain, hint = _match_character_for_area(
                seen_chars=seen_chars,
                party_members=party_members,
                area_lvl=area_lvl,
                act_lbl=act_lbl,
                is_combat=is_combat,
                switch_pending=bool(s.get("char_switch_pending")),
                active_char=active_char,
            )
            if matched:
                s["active_character"] = matched
                s["active_character_source"] = m_src
                s["char_switch_pending"] = False
                s["character_uncertain"] = False
                s["switch_hint"] = hint
                m_info = seen_chars.get(matched)
                if m_info is not None and is_combat:
                    m_info["last_area_level"] = area_lvl
                    m_info["last_act"] = act_lbl
            elif uncertain:
                s["character_uncertain"] = True
                s["switch_hint"] = hint
            continue

        m_scene = _SCENE_RE.search(line)
        if m_scene:
            src = m_scene.group(1).strip()
            if src and src != "(null)" and not re.match(r"^Act\s+\d+$", src, re.I):
                s["zone_name"] = src
                mode, act_lbl = _classify_area(s.get("area_code", ""), src, int(s.get("area_level") or 0))
                s["context_mode"] = mode
                if act_lbl != "Campaign":
                    s["act_label"] = act_lbl
            continue

        m_load = _LOADING_RE.search(line)
        if m_load:
            zname = m_load.group(1).strip()
            if zname and zname != "(null)":
                s["zone_name"] = zname
                mode, act_lbl = _classify_area(s.get("area_code", ""), zname, int(s.get("area_level") or 0))
                s["context_mode"] = mode
                if act_lbl != "Campaign":
                    s["act_label"] = act_lbl
            continue

        m_whois = _WHOIS_RE.search(line)
        if m_whois:
            cname = m_whois.group(1).strip()
            clvl = int(m_whois.group(2))
            cclass = m_whois.group(3).strip()
            if cname and (cname.lower() not in party_members or cname.lower() in confirmed_lower):
                prev = seen_chars.get(cname) or {}
                seen_chars[cname] = {
                    "name": cname,
                    "class_name": cclass or str(prev.get("class_name") or ""),
                    "level": max(clvl, int(prev.get("level") or 0)),
                    "last_seen_ts": ts or float(prev.get("last_seen_ts") or 0.0),
                    "last_area_level": int(s.get("area_level") or prev.get("last_area_level") or 0),
                    "last_act": str(s.get("act_label") or prev.get("last_act") or ""),
                }
                s["active_character"] = cname
                s["active_character_source"] = "whois"
                s["char_switch_pending"] = False
                s["character_uncertain"] = False
                s["switch_hint"] = ""
            continue

        m_lvl = _LEVEL_UP_RE.search(line)
        if m_lvl:
            cname = m_lvl.group(1).strip()
            cclass = m_lvl.group(2).strip()
            clvl = int(m_lvl.group(3))
            if cname.lower() in party_members and cname.lower() not in confirmed_lower:
                continue
            prev = seen_chars.get(cname) or {}
            seen_chars[cname] = {
                "name": cname,
                "class_name": cclass or str(prev.get("class_name") or ""),
                "level": clvl,
                "last_seen_ts": ts,
                "last_area_level": int(s.get("area_level") or prev.get("last_area_level") or 0),
                "last_act": str(s.get("act_label") or prev.get("last_act") or ""),
            }
            s["last_leveled_char"] = cname
            s["active_character"] = cname
            s["active_character_source"] = "level_up"
            s["char_switch_pending"] = False
            s["character_uncertain"] = False
            s["switch_hint"] = ""
            s["game_running"] = True
            continue

        m_slain = _SLAIN_RE.search(line)
        if m_slain:
            cname = m_slain.group(1).strip()
            deaths[cname] = int(deaths.get(cname, 0)) + 1
            if cname.lower() not in party_members or cname.lower() in confirmed_lower:
                if cname in seen_chars:
                    seen_chars[cname]["last_seen_ts"] = ts
                s["active_character"] = cname
                s["active_character_source"] = "slain"
                s["char_switch_pending"] = False
                s["character_uncertain"] = False
            continue

    s["seen_characters"] = seen_chars
    s["party_members"] = sorted(party_members)
    s["deaths_by_char"] = deaths
    s["map_durations_sec"] = map_durs
    if map_durs:
        avg_sec = sum(map_durs) / len(map_durs)
        s["live_maps_per_hour"] = round(3600.0 / max(avg_sec, 10.0), 1)
    else:
        s["live_maps_per_hour"] = 0.0
    return s


def _compute_next_passives(
    plan_summary: dict[str, Any] | None,
    char_level: int,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Return (next_passives[:4], upcoming_trial) for the player's current level."""
    if not isinstance(plan_summary, dict):
        return ([], None)

    stage_order = ["lv25", "lv50", "lv75", "lv95"]
    if char_level < 25:
        target_idx = 0
    elif char_level < 50:
        target_idx = 1
    elif char_level < 75:
        target_idx = 2
    else:
        target_idx = 3

    milestones = plan_summary.get("milestones") or []
    upcoming: list[dict[str, Any]] = []
    for m in milestones:
        if not isinstance(m, dict):
            continue
        st = str(m.get("stage") or "lv95")
        st_idx = stage_order.index(st) if st in stage_order else 3
        if st_idx >= target_idx:
            upcoming.append({
                "node_id": m.get("node_id"),
                "name": m.get("name", ""),
                "kind": m.get("kind", "notable"),
                "stage": st,
                "stats": list(m.get("stats") or [])[:2],
            })
        if len(upcoming) >= 4:
            break

    asc_order = plan_summary.get("ascendancy_order") or []
    upcoming_trial: dict[str, Any] | None = None
    for t in asc_order:
        if not isinstance(t, dict):
            continue
        st = str(t.get("stage") or "lv95")
        st_idx = stage_order.index(st) if st in stage_order else 3
        if st_idx >= target_idx:
            upcoming_trial = t
            break
    if upcoming_trial is None and asc_order:
        upcoming_trial = asc_order[-1]

    return (upcoming, upcoming_trial)


# ---------------------------------------------------------------------------
# LiveSessionManager
# ---------------------------------------------------------------------------

class LiveSessionManager:
    """Thread-safe persistent manager for Steam Client.txt + active build/plan sync."""

    def __init__(
        self,
        session_path: str | Path = DEFAULT_SESSION_PATH,
        pob_builds_dirs: list[Path] | None = None,
        config_ini_path: Path | None = None,
    ) -> None:
        self.session_path = Path(session_path)
        self._pob_builds_dirs: list[Path] | None = (
            [Path(d) for d in pob_builds_dirs] if pob_builds_dirs is not None else None
        )
        self._config_ini_path: Path | None = Path(config_ini_path) if config_ini_path is not None else None
        self._client_txt_path: Path | None = None
        self._file_offset: int = 0
        self._file_size: int = 0
        self._log_state: dict[str, Any] | None = None
        self._pinned_character: str = ""
        self._pinned_at_ts: float = 0.0
        self._known_characters: dict[str, dict[str, Any]] = {}
        self._character_pob_map: dict[str, str] = {}
        self._last_synced_char: str = ""
        self._active_build_source: str = ""
        self._active_build_label: str = ""
        self._active_build_input: str = ""
        self._active_build_xml: str = ""
        self._active_plan_summary: dict[str, Any] | None = None
        self._equipped_overrides: dict[str, str] = {}
        self._character_gear: dict[str, dict[str, str]] = {}
        self._manual_pob_path: str = ""
        self._pob_file_mtime: float = 0.0
        self._loot_tray: list[dict[str, Any]] = []
        self._load_persisted()

        if self._client_txt_path is None:
            self._client_txt_path = discover_steam_client_txt()

    def _load_persisted(self) -> None:
        if not self.session_path.is_file():
            return
        try:
            data = json.loads(self.session_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        ctxt = str(data.get("client_txt_path") or "").strip()
        if ctxt and Path(ctxt).is_file():
            self._client_txt_path = Path(ctxt)
        self._pinned_character = str(data.get("pinned_character") or "")
        self._pinned_at_ts = float(data.get("pinned_at_ts") or 0.0)
        kc = data.get("known_characters")
        self._known_characters = (
            {str(k): dict(v) for k, v in kc.items() if isinstance(v, dict)}
            if isinstance(kc, dict)
            else {}
        )
        cpm = data.get("character_pob_map")
        self._character_pob_map = (
            {str(k).strip().lower(): str(v).strip() for k, v in cpm.items() if k and v}
            if isinstance(cpm, dict)
            else {}
        )
        self._last_synced_char = str(data.get("last_synced_char") or "")
        self._active_build_source = str(data.get("active_build_source") or "")
        self._active_build_label = str(data.get("active_build_label") or "")
        self._active_build_input = str(data.get("active_build_input") or "")
        self._active_build_xml = str(data.get("active_build_xml") or "")
        ps = data.get("active_plan_summary")
        self._active_plan_summary = ps if isinstance(ps, dict) else None
        eo = data.get("equipped_overrides")
        self._equipped_overrides = eo if isinstance(eo, dict) else {}
        cg = data.get("character_gear")
        self._character_gear = (
            {str(k): dict(v) for k, v in cg.items() if isinstance(v, dict)}
            if isinstance(cg, dict)
            else {}
        )
        self._manual_pob_path = str(data.get("manual_pob_path") or "")
        self._pob_file_mtime = float(data.get("pob_file_mtime") or 0.0)
        lt = data.get("loot_tray")
        self._loot_tray = [x for x in lt if isinstance(x, dict)][:12] if isinstance(lt, list) else []

    def _save_persisted(self) -> None:
        try:
            self.session_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "client_txt_path": str(self._client_txt_path) if self._client_txt_path else "",
                "pinned_character": self._pinned_character,
                "pinned_at_ts": self._pinned_at_ts,
                "known_characters": self._known_characters,
                "character_pob_map": self._character_pob_map,
                "last_synced_char": self._last_synced_char,
                "active_build_source": self._active_build_source,
                "active_build_label": self._active_build_label,
                "active_build_input": self._active_build_input,
                "active_build_xml": self._active_build_xml,
                "active_plan_summary": self._active_plan_summary,
                "equipped_overrides": self._equipped_overrides,
                "character_gear": self._character_gear,
                "manual_pob_path": self._manual_pob_path,
                "pob_file_mtime": self._pob_file_mtime,
                "loot_tray": self._loot_tray[:12],
            }
            self.session_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _confirmed_character_names(self) -> set[str]:
        names = {k.lower() for k in self._known_characters.keys() if k}
        if self._pinned_character:
            names.add(self._pinned_character.lower())
        for ch in discover_config_characters(self._config_ini_path):
            nm = str(ch.get("name") or "").strip().lower()
            if nm:
                names.add(nm)
        return names

    def poll_client_log(self) -> dict[str, Any]:
        """Tail Client.txt incrementally with full-file roster scan on first load."""
        if self._client_txt_path is None or not self._client_txt_path.is_file():
            self._client_txt_path = discover_steam_client_txt()
        if self._client_txt_path is None or not self._client_txt_path.is_file():
            return self._log_state or parse_client_log_lines([])

        confirmed = self._confirmed_character_names()
        try:
            size = self._client_txt_path.stat().st_size
            with open(self._client_txt_path, "rb") as fh:
                if self._log_state is None or size < self._file_size:
                    if size <= _FULL_PARSE_LIMIT_BYTES:
                        lines = fh.read().decode("utf-8", errors="ignore").splitlines()
                        self._log_state = parse_client_log_lines(
                            lines, confirmed_characters=confirmed
                        )
                    else:
                        scan_start = max(0, size - _ROSTER_SCAN_MAX_BYTES)
                        tail_start = max(0, size - _RECENT_TAIL_BYTES)
                        fh.seek(scan_start)
                        roster_lines: list[str] = []
                        while fh.tell() < tail_start:
                            raw_line = fh.readline()
                            if not raw_line:
                                break
                            decoded = raw_line.decode("utf-8", errors="ignore")
                            if any(kw in decoded for kw in _ROSTER_KEYWORDS):
                                roster_lines.append(decoded)
                        fh.seek(tail_start)
                        tail_chunk = fh.read()
                        nl = tail_chunk.find(b"\n")
                        if nl != -1 and tail_start > 0:
                            tail_chunk = tail_chunk[nl + 1:]
                        tail_lines = tail_chunk.decode("utf-8", errors="ignore").splitlines()
                        self._log_state = parse_client_log_lines(
                            roster_lines + tail_lines, confirmed_characters=confirmed
                        )
                elif size > self._file_offset:
                    fh.seek(self._file_offset)
                    chunk = fh.read(size - self._file_offset)
                    lines = chunk.decode("utf-8", errors="ignore").splitlines()
                    self._log_state = parse_client_log_lines(
                        lines, self._log_state, confirmed_characters=confirmed
                    )
                self._file_offset = size
                self._file_size = size
        except OSError:
            pass

        return self._log_state or parse_client_log_lines([])

    def set_client_txt_path(self, path: str) -> None:
        p = Path(path)
        if p.is_file():
            self._client_txt_path = p
            self._file_offset = 0
            self._file_size = 0
            self._log_state = None
            self._save_persisted()

    def pin_character(self, name: str, class_name: str = "", level: int = 0) -> None:
        clean = (name or "").strip()
        if not clean:
            self._pinned_character = ""
            self._pinned_at_ts = 0.0
        else:
            self._pinned_character = clean
            self._pinned_at_ts = time.time()
            prev = dict(self._known_characters.get(clean) or {})
            self._known_characters[clean] = {
                "name": clean,
                "class_name": class_name.strip() or str(prev.get("class_name") or ""),
                "level": int(level) if level and level > 0 else int(prev.get("level") or 0),
                "last_seen_ts": float(prev.get("last_seen_ts") or self._pinned_at_ts),
            }
        self._save_persisted()

    def _merged_characters(self, ls: dict[str, Any]) -> dict[str, dict[str, Any]]:
        party = {str(x).lower() for x in (ls.get("party_members") or [])}
        cfg = discover_config_characters(self._config_ini_path)
        confirmed = {str(x.get("name") or "").lower() for x in cfg} | {
            k.lower() for k in self._known_characters.keys()
        }
        if self._pinned_character:
            confirmed.add(self._pinned_character.lower())

        merged: dict[str, dict[str, Any]] = {}

        def _upsert(entry: dict[str, Any]) -> None:
            nm = str(entry.get("name") or "").strip()
            if not nm:
                return
            if nm.lower() in party and nm.lower() not in confirmed:
                return
            prev = merged.get(nm) or {}
            merged[nm] = {
                "name": nm,
                "class_name": str(entry.get("class_name") or prev.get("class_name") or ""),
                "level": max(int(entry.get("level") or 0), int(prev.get("level") or 0)),
                "last_seen_ts": max(float(entry.get("last_seen_ts") or 0.0), float(prev.get("last_seen_ts") or 0.0)),
                "last_area_level": int(entry.get("last_area_level") or prev.get("last_area_level") or 0),
                "last_act": str(entry.get("last_act") or prev.get("last_act") or ""),
            }

        for ch in cfg:
            _upsert({"name": ch["name"], "class_name": "", "level": 0, "last_seen_ts": 0.0})
        for ch in self._known_characters.values():
            _upsert(ch)
        for ch in (ls.get("seen_characters") or {}).values():
            if isinstance(ch, dict):
                _upsert(ch)
        return merged

    def _effective_pinned_character(self, ls: dict[str, Any], merged: dict[str, dict[str, Any]]) -> str:
        """Auto-release stale pin after a newer login/switch or another character leveling up."""
        if not self._pinned_character:
            return ""
        # Legacy pin saved before pinned_at_ts existed: release if area-match strongly points to another char
        if self._pinned_at_ts <= 0:
            auto_ch = str(ls.get("active_character") or "")
            if (
                auto_ch
                and auto_ch != self._pinned_character
                and ls.get("active_character_source") == "area_match"
            ):
                self._pinned_character = ""
                self._pinned_at_ts = 0.0
                self._save_persisted()
                return ""
            return self._pinned_character
        last_sw = float(ls.get("last_switch_ts") or 0.0)
        if last_sw > self._pinned_at_ts:
            self._pinned_character = ""
            self._pinned_at_ts = 0.0
            self._save_persisted()
            return ""
        for nm, info in merged.items():
            if nm != self._pinned_character and float(info.get("last_seen_ts") or 0.0) > self._pinned_at_ts:
                if str(ls.get("last_leveled_char") or "") == nm:
                    self._pinned_character = ""
                    self._pinned_at_ts = 0.0
                    self._save_persisted()
                    return ""
        return self._pinned_character

    def set_active_build(
        self,
        source: str,
        label: str,
        build_input: str = "",
        raw_xml: str = "",
        plan_summary: dict[str, Any] | None = None,
    ) -> None:
        self._active_build_source = source
        self._active_build_label = label
        if build_input:
            self._active_build_input = build_input
        if raw_xml:
            self._active_build_xml = raw_xml
        if plan_summary is not None:
            self._active_plan_summary = plan_summary
        self._save_persisted()

    def _maybe_reload_pob_file(self) -> None:
        """Auto-reload active PoB2 XML file when modified on disk."""
        if self._active_build_source not in ("", "pob_file"):
            return
        candidate = Path(self._manual_pob_path) if self._manual_pob_path else None
        if candidate is None or not candidate.is_file():
            if not self._active_build_source:
                locals_list = discover_local_pob_builds(self._pob_builds_dirs)
                if locals_list:
                    candidate = Path(locals_list[0]["path"])
        if candidate is None or not candidate.is_file():
            return
        try:
            mtime = candidate.stat().st_mtime
            if not self._active_build_xml or mtime > self._pob_file_mtime or str(candidate) != self._manual_pob_path:
                xml = candidate.read_text(encoding="utf-8", errors="ignore")
                if "<PathOfBuilding" in xml:
                    self._manual_pob_path = str(candidate)
                    self._pob_file_mtime = mtime
                    self._active_build_source = "pob_file"
                    self._active_build_label = candidate.stem
                    self._active_build_input = str(candidate)
                    self._active_build_xml = xml
                    self._save_persisted()
        except OSError:
            pass

    def load_local_pob_file(self, path: str) -> dict[str, Any]:
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"PoB2 build file not found: {path}")
        xml = p.read_text(encoding="utf-8", errors="ignore")
        self._manual_pob_path = str(p)
        try:
            self._pob_file_mtime = p.stat().st_mtime
        except OSError:
            self._pob_file_mtime = 0.0
        self.set_active_build(
            source="pob_file",
            label=p.stem,
            build_input=str(p),
            raw_xml=xml,
        )
        return {"name": p.stem, "path": str(p), "bytes": len(xml)}

    def _match_pob_for_character(
        self,
        character_name: str,
        local_builds: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        clean = (character_name or "").strip()
        if not clean or clean.lower() == "unknown":
            return None
        ckey = clean.lower()

        # Priority 1: explicit per-character binding
        bound_path = self._character_pob_map.get(ckey)
        if bound_path:
            bp = Path(bound_path)
            if bp.is_file():
                try:
                    mtime = bp.stat().st_mtime
                except OSError:
                    mtime = 0.0
                return {"name": bp.stem, "path": str(bp), "mtime": mtime}

        # Priority 2: exact stem match (e.g. kyhia.xml)
        for b in local_builds:
            if str(b.get("name") or "").strip().lower() == ckey:
                return b

        # Priority 3: token prefix match (e.g. kyhia_lv22.xml, kyhia - act2.xml)
        pat = re.compile(rf"^{re.escape(ckey)}(?:[\s_\-\.]+|$)", re.I)
        for b in local_builds:
            if pat.match(str(b.get("name") or "").strip()):
                return b

        return None

    def bind_character_pob(self, character_name: str, pob_file_path: str) -> dict[str, Any]:
        clean = (character_name or "").strip()
        if not clean or clean.lower() == "unknown":
            raise ValueError("Cannot bind a PoB2 file without a valid character name.")
        p = Path(pob_file_path)
        if not p.is_file():
            raise FileNotFoundError(f"PoB2 build file not found: {pob_file_path}")
        self._character_pob_map[clean.lower()] = str(p)
        self._last_synced_char = clean
        res = self.load_local_pob_file(str(p))
        self._save_persisted()
        return {"character": clean, **res}

    def unbind_character_pob(self, character_name: str) -> bool:
        clean = (character_name or "").strip().lower()
        if clean in self._character_pob_map:
            del self._character_pob_map[clean]
            if self._last_synced_char.lower() == clean:
                self._last_synced_char = ""
            self._save_persisted()
            return True
        return False

    def _sync_character_pob_build(
        self,
        active_name: str,
        local_builds: list[dict[str, Any]],
    ) -> dict[str, Any]:
        matched = self._match_pob_for_character(active_name, local_builds)
        if matched is not None:
            mpath = str(matched["path"])
            mname = str(matched["name"])
            mtime = float(matched.get("mtime") or 0.0)
            if (
                mpath != self._manual_pob_path
                or mtime > self._pob_file_mtime + 1e-6
                or not self._active_build_xml
                or self._last_synced_char.lower() != active_name.lower()
            ):
                try:
                    xml = Path(mpath).read_text(encoding="utf-8", errors="ignore")
                    if "<PathOfBuilding" in xml:
                        self._manual_pob_path = mpath
                        self._pob_file_mtime = mtime
                        self._active_build_source = "pob_file"
                        self._active_build_label = mname
                        self._active_build_input = mpath
                        self._active_build_xml = xml
                        self._last_synced_char = active_name
                        self._save_persisted()
                except OSError:
                    pass
            return {
                "character_pob_linked": True,
                "character_pob_path": mpath,
                "character_pob_name": mname,
                "character_pob_mtime": mtime,
                "character_build_revision": f"{active_name.lower()}|{mpath}|{int(mtime * 1000)}",
                "character_pob_hint": f"Auto-synced with {mname}.xml (updates automatically on PoB2 Ctrl+S).",
            }
        return {
            "character_pob_linked": False,
            "character_pob_path": "",
            "character_pob_name": "",
            "character_pob_mtime": 0.0,
            "character_build_revision": "",
            "character_pob_hint": (
                f"No PoB2 build linked for {active_name} — save {active_name}.xml in PoB2 "
                f"(Documents\\Path of Building (PoE2)\\Builds) or link a file below."
                if active_name and active_name != "Unknown"
                else ""
            ),
        }

    def get_active_build_input(self) -> str | None:
        """Return best available active build XML/code/URL without manual pasting."""
        self._maybe_reload_pob_file()
        if self._active_build_xml:
            return self._active_build_xml
        if self._active_build_input:
            return self._active_build_input
        locals_list = discover_local_pob_builds(self._pob_builds_dirs)
        if locals_list:
            try:
                self.load_local_pob_file(locals_list[0]["path"])
                return self._active_build_xml
            except OSError:
                pass
        return None

    def _resolve_active_character_key(self) -> str:
        ls = self.poll_client_log()
        merged = self._merged_characters(ls)
        pinned = self._effective_pinned_character(ls, merged)
        if pinned:
            return pinned
        active = str(ls.get("active_character") or "").strip()
        if active:
            return active
        cname = str(ls.get("last_leveled_char") or "").strip()
        if cname:
            return cname
        if merged:
            return str(max(merged.values(), key=lambda c: float(c.get("last_seen_ts") or 0.0)).get("name") or "default")
        return "default"

    def get_character_gear(self, character_name: str | None = None) -> dict[str, str]:
        key = (character_name or "").strip() or self._resolve_active_character_key()
        return dict(self._character_gear.get(key) or {})

    def set_character_gear_slot(
        self,
        slot: str,
        item_text: str,
        character_name: str | None = None,
    ) -> dict[str, Any]:
        clean_slot = (slot or "").strip()
        if not clean_slot or not item_text.strip():
            raise ValueError("slot and item_text are required.")
        key = (character_name or "").strip() or self._resolve_active_character_key()
        gear = self._character_gear.setdefault(key, {})
        gear[clean_slot] = item_text.strip()
        self._equipped_overrides[clean_slot] = item_text.strip()
        self._save_persisted()
        return {
            "ok": True,
            "character": key,
            "slot": clean_slot,
            "override_count": len(gear),
        }

    def clear_character_gear_slot(
        self,
        slot: str,
        character_name: str | None = None,
    ) -> bool:
        clean_slot = (slot or "").strip()
        key = (character_name or "").strip() or self._resolve_active_character_key()
        removed = False
        if key in self._character_gear and clean_slot in self._character_gear[key]:
            del self._character_gear[key][clean_slot]
            removed = True
        if clean_slot in self._equipped_overrides:
            del self._equipped_overrides[clean_slot]
            removed = True
        if removed:
            self._save_persisted()
        return removed

    def clear_character_gear(self, character_name: str | None = None) -> None:
        key = (character_name or "").strip() or self._resolve_active_character_key()
        self._character_gear.pop(key, None)
        self._equipped_overrides = {}
        self._save_persisted()

    def get_equipped_overrides(self) -> dict[str, str]:
        key = self._resolve_active_character_key()
        if key in self._character_gear:
            return dict(self._character_gear[key])
        return dict(self._equipped_overrides)

    def clear_equipped_override(self, slot: str) -> bool:
        return self.clear_character_gear_slot(slot)

    def add_to_loot_tray(self, entry: dict[str, Any]) -> dict[str, Any]:
        import hashlib

        raw = str(entry.get("item_text") or "").strip()
        item_id = str(entry.get("id") or "")
        if not item_id:
            seed = raw or f"{entry.get('name','')}-{time.time()}"
            item_id = hashlib.sha1(seed.encode("utf-8", errors="ignore")).hexdigest()[:12]
        item = {
            **entry,
            "id": item_id,
            "ts": float(entry.get("ts") or time.time()),
        }
        # Dedupe identical item text or id
        self._loot_tray = [
            x for x in self._loot_tray
            if x.get("id") != item_id and (not raw or str(x.get("item_text") or "").strip() != raw)
        ]
        self._loot_tray.insert(0, item)
        self._loot_tray = self._loot_tray[:12]
        self._save_persisted()
        return item

    def remove_from_loot_tray(self, item_id: str) -> bool:
        before = len(self._loot_tray)
        self._loot_tray = [x for x in self._loot_tray if str(x.get("id") or "") != str(item_id)]
        if len(self._loot_tray) < before:
            self._save_persisted()
            return True
        return False

    def clear_loot_tray(self) -> None:
        self._loot_tray = []
        self._save_persisted()

    def get_loot_tray(self) -> list[dict[str, Any]]:
        return [dict(x) for x in self._loot_tray]

    def equip_item_in_active_build(self, slot: str, item_text: str) -> dict[str, Any]:
        return self.set_character_gear_slot(slot, item_text)

    def get_status(self) -> dict[str, Any]:
        self._maybe_reload_pob_file()
        ls = self.poll_client_log()
        seen_chars = self._merged_characters(ls)
        deaths: dict[str, int] = ls.get("deaths_by_char") or {}

        # Resolve active character: valid pin -> smart log active_character -> last leveled -> most recent
        pinned = self._effective_pinned_character(ls, seen_chars)
        active_name = pinned
        char_source = "pinned" if pinned else ""
        char_uncertain = False
        switch_hint = ""
        if not active_name:
            active_name = str(ls.get("active_character") or "")
            if active_name:
                char_source = str(ls.get("active_character_source") or "log")
            char_uncertain = bool(ls.get("character_uncertain"))
            switch_hint = str(ls.get("switch_hint") or "")
        if not active_name:
            active_name = str(ls.get("last_leveled_char") or "")
            if active_name:
                char_source = "level_up"
        if not active_name and seen_chars:
            active_name = max(seen_chars.values(), key=lambda c: float(c.get("last_seen_ts") or 0.0))["name"]
            char_source = "recent"

        active_info = seen_chars.get(active_name) or {}
        char_class = str(active_info.get("class_name") or (self._active_plan_summary or {}).get("class_name") or "")
        char_level = int(active_info.get("level") or 0)
        if char_level == 0 and self._active_plan_summary:
            char_level = int(self._active_plan_summary.get("target_level") or 0)

        context_mode = str(ls.get("context_mode") or "town_hideout")
        recommended_tab = "coach" if context_mode == "town_hideout" else "eval"
        zone_entered_ts = float(ls.get("zone_entered_ts") or 0.0)
        zone_elapsed = max(0.0, time.time() - zone_entered_ts) if (zone_entered_ts > 0 and ls.get("game_running")) else 0.0

        next_passives, upcoming_trial = _compute_next_passives(self._active_plan_summary, char_level)
        local_builds = discover_local_pob_builds(self._pob_builds_dirs)
        sync_info = self._sync_character_pob_build(active_name, local_builds)

        # Sort characters by level desc, then recency
        char_list = sorted(
            seen_chars.values(),
            key=lambda c: (int(c.get("level") or 0), float(c.get("last_seen_ts") or 0.0)),
            reverse=True,
        )

        # Auto-label active build if empty and local PoB2 XML exists
        build_label = self._active_build_label or (local_builds[0]["name"] if local_builds else "No active build")
        build_source = self._active_build_source or ("pob_file" if local_builds else "")

        return {
            "client_txt_found": self._client_txt_path is not None and self._client_txt_path.is_file(),
            "client_txt_path": str(self._client_txt_path) if self._client_txt_path else "",
            "game_running": bool(ls.get("game_running")),
            "account_name": str(ls.get("account_name") or ""),
            "character_name": active_name or "Unknown",
            "class_name": char_class,
            "level": char_level,
            "character_source": char_source,
            "character_uncertain": char_uncertain,
            "switch_hint": switch_hint,
            "deaths": int(deaths.get(active_name, 0)),
            "zone_name": str(ls.get("zone_name") or ""),
            "area_code": str(ls.get("area_code") or ""),
            "area_level": int(ls.get("area_level") or 0),
            "act_label": str(ls.get("act_label") or ""),
            "context_mode": context_mode,
            "recommended_tab": recommended_tab,
            "zone_elapsed_sec": round(zone_elapsed, 1),
            "live_maps_per_hour": float(ls.get("live_maps_per_hour") or 0.0),
            "maps_completed": len(ls.get("map_durations_sec") or []),
            "seen_characters": char_list,
            "pinned_character": pinned,
            "has_active_build": bool(self._active_build_xml or self._active_build_input or local_builds),
            "active_build_source": build_source,
            "active_build_label": build_label,
            "local_pob_builds": local_builds,
            "character_pob_map": dict(self._character_pob_map),
            **sync_info,
            "equipped_overrides": list(self._equipped_overrides.keys()),
            "next_passives": next_passives,
            "upcoming_trial": upcoming_trial,
            "plan_main_skill": str((self._active_plan_summary or {}).get("main_skill") or ""),
            "plan_ascendancy": str((self._active_plan_summary or {}).get("ascendancy") or ""),
        }
