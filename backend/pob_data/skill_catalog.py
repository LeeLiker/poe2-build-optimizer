"""Compile a searchable skill catalog from PoB2 Lua data files."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from backend.pob_data.compiler import DEFAULT_POB_DIR

DEFAULT_SKILL_CATALOG_PATH = "data/compiled/skill_catalog.json"
POE2DB_IMAGE_BASE = "https://cdn.poe2db.tw/image/"

_GEM_BLOCK_RE = re.compile(r'^\t\["([^"]+)"\]\s*=\s*\{', re.MULTILINE)
_SKILL_BLOCK_RE = re.compile(r'skills\["([^"]+)"\]\s*=\s*\{')


def _str_field(body: str, key: str, default: str = "") -> str:
    m = re.search(rf'\b{key}\s*=\s*"([^"]*)"', body)
    return m.group(1) if m else default


def _int_field(body: str, key: str, default: int = 0) -> int:
    m = re.search(rf'\b{key}\s*=\s*(\d+)', body)
    return int(m.group(1)) if m else default


def _brace_body(text: str, start: int) -> str:
    """Return the contents of the brace-balanced block starting at `start`."""
    depth = 0
    for i in range(start, len(text)):
        c = text[i]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i]
    return text[start + 1:]


def _find_block(text: str, key: str) -> str:
    m = re.search(rf'\b{key}\s*=\s*\{{', text)
    return _brace_body(text, m.end() - 1) if m else ""


def _parse_gems_lua(gems_path: Path) -> list[dict[str, Any]]:
    """Parse Data/Gems.lua into a list of gem dicts."""
    text = gems_path.read_text(encoding="utf-8", errors="ignore")
    matches = list(_GEM_BLOCK_RE.finditer(text))
    gems: list[dict[str, Any]] = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end]
        key = m.group(1)
        wr = _str_field(body, "weaponRequirements")
        tags_body = _find_block(body, "tags")
        gems.append({
            "name": _str_field(body, "name", key),
            "base_type_name": _str_field(body, "baseTypeName"),
            "game_id": _str_field(body, "gameId", key),
            "variant_id": _str_field(body, "variantId"),
            "granted_effect_id": _str_field(body, "grantedEffectId"),
            "gem_type": _str_field(body, "gemType"),
            "tag_string": _str_field(body, "tagString"),
            "weapon_requirements": [w.strip() for w in wr.split(",") if w.strip()],
            "req_str": _int_field(body, "reqStr"),
            "req_dex": _int_field(body, "reqDex"),
            "req_int": _int_field(body, "reqInt"),
            "tier": _int_field(body, "Tier"),
            "natural_max_level": _int_field(body, "naturalMaxLevel", 20),
            "tags": sorted(set(re.findall(r'(\w+)\s*=\s*true', tags_body))),
        })
    return gems


def _parse_skills_dir(skills_dir: Path) -> tuple[dict[str, dict], dict[str, dict]]:
    """Parse Data/Skills/*.lua into (by_id, by_name_lower) metadata maps."""
    by_id: dict[str, dict] = {}
    by_name_lower: dict[str, dict] = {}
    if not skills_dir.is_dir():
        return by_id, by_name_lower
    for lua_file in sorted(skills_dir.glob("*.lua")):
        text = lua_file.read_text(encoding="utf-8", errors="ignore")
        matches = list(_SKILL_BLOCK_RE.finditer(text))
        for i, m in enumerate(matches):
            brace_pos = text.find("{", m.end() - 1)
            body = _brace_body(text, brace_pos) if brace_pos != -1 else text[m.end():min(len(text), m.end() + 20000)]
            icon = _str_field(body, "icon")
            if icon.endswith(".dds"):
                icon = icon[:-4] + ".webp"
            icon = POE2DB_IMAGE_BASE + icon.lstrip("/") if icon else ""
            skill_types = sorted(set(re.findall(r'SkillType\.(\w+)', _find_block(body, "skillTypes"))))
            require_skill_types = sorted(set(re.findall(r'SkillType\.(\w+)', _find_block(body, "requireSkillTypes"))))
            exclude_skill_types = sorted(set(re.findall(r'SkillType\.(\w+)', _find_block(body, "excludeSkillTypes"))))
            gem_family = re.findall(r'"([^"]+)"', _find_block(body, "gemFamily"))
            spirit_cost = 0
            base_crit = 0.0
            levels_block = _find_block(body, "levels")
            if levels_block:
                l1 = re.search(r'\[1\]\s*=\s*\{([^\n}]*)', levels_block)
                if l1:
                    sm = re.search(r'spiritReservationFlat\s*=\s*(\d+)', l1.group(1))
                    cm = re.search(r'critChance\s*=\s*([\d.]+)', l1.group(1))
                    spirit_cost = int(sm.group(1)) if sm else 0
                    base_crit = float(cm.group(1)) if cm else 0.0
                if spirit_cost == 0:
                    sm_any = re.search(r'spiritReservationFlat\s*=\s*(\d+)', levels_block)
                    if sm_any:
                        spirit_cost = int(sm_any.group(1))
                if base_crit == 0.0:
                    cm_any = re.search(r'\bcritChance\s*=\s*([\d.]+)', levels_block)
                    if cm_any:
                        base_crit = float(cm_any.group(1))
            if base_crit == 0.0:
                stat_sets_block = _find_block(body, "statSets")
                if stat_sets_block:
                    cm_ss = re.search(r'\bcritChance\s*=\s*([\d.]+)', stat_sets_block)
                    if cm_ss:
                        base_crit = float(cm_ss.group(1))
            if spirit_cost == 0:
                sm_body = re.search(r'spiritReservationFlat\s*=\s*(\d+)', body)
                if sm_body:
                    spirit_cost = int(sm_body.group(1))
            if base_crit == 0.0:
                cm_body = re.search(r'\bcritChance\s*=\s*([\d.]+)', body)
                if cm_body:
                    base_crit = float(cm_body.group(1))
            entry = {
                "name": _str_field(body, "name", m.group(1)),
                "icon": icon or None,
                "color": _int_field(body, "color", 4),
                "description": _str_field(body, "description"),
                "support": bool(re.search(r'\bsupport\s*=\s*true\b', body)),
                "skill_types": skill_types,
                "require_skill_types": require_skill_types,
                "exclude_skill_types": exclude_skill_types,
                "gem_family": gem_family,
                "spirit_cost": spirit_cost,
                "base_crit": base_crit,
            }
            by_id[m.group(1)] = entry
            prev = by_name_lower.get(entry["name"].lower())
            if prev is None or (prev.get("icon") is None and entry["icon"] is not None):
                by_name_lower[entry["name"].lower()] = entry
    return by_id, by_name_lower
def compile_skill_catalog(pob_dir: str | Path = DEFAULT_POB_DIR,
                          out_path: str | Path = DEFAULT_SKILL_CATALOG_PATH) -> dict[str, Any]:
    """Compile Gems.lua + Skills/*.lua into a JSON catalog and return it."""
    gems_path = Path(pob_dir) / "Data" / "Gems.lua"
    if not gems_path.exists():
        return {"skills": [], "supports": [], "by_name": {}}
    gems = _parse_gems_lua(gems_path)
    by_id, by_name_lower = _parse_skills_dir(Path(pob_dir) / "Data" / "Skills")
    entries: list[dict[str, Any]] = []
    for g in gems:
        sk = by_id.get(g["granted_effect_id"]) or by_name_lower.get(g["name"].lower()) or {}
        tags = g["tags"]
        is_support = bool("support" in tags or g["gem_type"].lower() == "support" or sk.get("support"))
        spirit_cost = sk.get("spirit_cost", 0)
        if spirit_cost == 0:
            if g["name"].lower() == "blasphemy":
                spirit_cost = 60
            elif not is_support and ("HasReservation" in sk.get("skill_types", [])
                                     or ("persistent" in tags and "buff" in tags)):
                spirit_cost = 30
        is_spirit = bool(not is_support and (spirit_cost > 0
                                             or ("persistent" in tags and "buff" in tags)
                                             or "HasReservation" in sk.get("skill_types", [])))
        entries.append({
            "name": g["name"],
            "base_type_name": g["base_type_name"],
            "game_id": g["game_id"],
            "variant_id": g["variant_id"],
            "granted_effect_id": g["granted_effect_id"],
            "tags": tags,
            "gem_type": g["gem_type"],
            "tag_string": g["tag_string"],
            "weapon_requirements": g["weapon_requirements"],
            "req_str": g["req_str"],
            "req_dex": g["req_dex"],
            "req_int": g["req_int"],
            "tier": g["tier"],
            "natural_max_level": g["natural_max_level"],
            "icon": sk.get("icon"),
            "color": sk.get("color", 4),
            "description": sk.get("description", ""),
            "skill_types": sk.get("skill_types", []),
            "require_skill_types": sk.get("require_skill_types", []),
            "exclude_skill_types": sk.get("exclude_skill_types", []),
            "gem_family": sk.get("gem_family", []),
            "spirit_cost": spirit_cost,
            "base_crit": sk.get("base_crit", 0.0),
            "is_support": is_support,
            "is_spirit": is_spirit,
        })
    deduped: dict[str, dict[str, Any]] = {}
    for e in entries:
        prev = deduped.get(e["name"].lower())
        if prev is None or (e["icon"] is not None, bool(e["skill_types"]), e["tier"],
                            e["natural_max_level"]) > (prev["icon"] is not None,
                                                        bool(prev["skill_types"]), prev["tier"],
                                                        prev["natural_max_level"]):
            deduped[e["name"].lower()] = e
    skills = sorted((e for e in deduped.values() if not e["is_support"]),
                    key=lambda e: e["name"].lower())
    supports = sorted((e for e in deduped.values() if e["is_support"]),
                      key=lambda e: e["name"].lower())
    catalog = {"skills": skills, "supports": supports, "by_name": deduped}
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, out)
    return catalog


def load_skill_catalog(path: str | Path = DEFAULT_SKILL_CATALOG_PATH,
                       pob_dir: str | Path = DEFAULT_POB_DIR) -> dict[str, Any]:
    """Load the compiled catalog, compiling it on demand if needed."""
    p = Path(path)
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "skills" in data:
                return data
        except (json.JSONDecodeError, OSError):
            pass
    if (Path(pob_dir) / "Data" / "Gems.lua").exists():
        return compile_skill_catalog(pob_dir, path)
    return {"skills": [], "supports": [], "by_name": {}}


def search_skills(catalog: dict[str, Any], query: str = "", category: str = "all",
                  limit: int = 60) -> list[dict[str, Any]]:
    """Search the catalog by name/tag with category filtering and ranking."""
    q = query.strip().lower()
    limit = max(1, min(limit, 500))
    entries: list[dict[str, Any]]
    if category == "active":
        entries = list(catalog.get("skills", []))
    elif category == "support":
        entries = list(catalog.get("supports", []))
    elif category == "spirit":
        entries = [e for e in catalog.get("by_name", {}).values() if e.get("is_spirit")]
    elif category == "curse":
        entries = [e for e in catalog.get("by_name", {}).values()
                   if "curse" in e.get("tags", []) or "AppliesCurse" in e.get("skill_types", [])]
    elif category in ("spell", "attack", "minion"):
        entries = [e for e in catalog.get("by_name", {}).values() if category in e.get("tags", [])]
    else:
        entries = list(catalog.get("by_name", {}).values())

    def rank(e: dict[str, Any]) -> tuple[int, str]:
        name = e.get("name", "").lower()
        if not q:
            return (5, name)
        if name == q:
            return (0, name)
        if name.startswith(q):
            return (1, name)
        if q in name:
            return (2, name)
        blob = " ".join([e.get("tag_string", ""), e.get("gem_type", ""),
                         e.get("description", ""), " ".join(e.get("tags", []))]).lower()
        if q in blob:
            return (3, name)
        return (4, name)

    scored = [(rank(e), e) for e in entries]
    if q:
        scored = [s for s in scored if s[0][0] < 4]
    scored.sort(key=lambda s: s[0])
    return [e for _, e in scored[:limit]]