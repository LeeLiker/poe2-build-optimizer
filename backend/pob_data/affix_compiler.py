"""Compile PoB2 item affix pools, base tags, and official Trade stat IDs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any

from backend.pob_data.compiler import DEFAULT_POB_DIR, _as_list
from backend.pob_data.lua_parser import parse_item_bases_lua, parse_lua_table

DEFAULT_AFFIXES_PATH = "data/compiled/item_affixes.json"
DEFAULT_TRADE_STATS_PATH = "data/compiled/trade_stats.json"

_RANGE_RE = re.compile(r"\((\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\)")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_WS_RE = re.compile(r"\s+")

_SLOT_FALLBACK_TAGS: dict[str, list[str]] = {
    "Weapon 1": ["wand", "onehand", "default"],
    "Weapon 2": ["focus", "armour", "default"],
    "Helmet": ["helmet", "int_armour", "armour", "default"],
    "Body Armour": ["body_armour", "int_armour", "armour", "default"],
    "Gloves": ["gloves", "int_armour", "armour", "default"],
    "Boots": ["boots", "int_armour", "armour", "default"],
    "Amulet": ["amulet", "default"],
    "Ring 1": ["ring", "default"],
    "Ring 2": ["ring", "default"],
    "Belt": ["belt", "default"],
}

_SLOT_TO_BASE_TYPES: dict[str, set[str]] = {
    "Weapon 1": {"Wand", "Staff", "Sceptre", "Bow", "Crossbow", "Mace", "Quarterstaff", "Spear", "Flail", "Axe", "Sword", "Dagger"},
    "Weapon 2": {"Focus", "Shield", "Buckler", "Quiver", "Sceptre", "Wand"},
    "Helmet": {"Helmet"},
    "Body Armour": {"Body Armour"},
    "Gloves": {"Gloves"},
    "Boots": {"Boots"},
    "Amulet": {"Amulet"},
    "Ring 1": {"Ring"},
    "Ring 2": {"Ring"},
    "Belt": {"Belt"},
}


def normalize_stat_template(text: str) -> str:
    """Normalize a mod line or trade stat text so numbers/ranges become `#`."""
    s = _RANGE_RE.sub("#", str(text or "").strip())
    s = _NUM_RE.sub("#", s)
    s = s.lower()
    s = _WS_RE.sub(" ", s).strip()
    return s


def roll_mod_line(template: str, quality: float = 0.75) -> str:
    """Replace `(min-max)` ranges in a PoB2 mod line with a deterministic roll."""
    q = max(0.0, min(1.0, float(quality)))

    def _sub(match: re.Match[str]) -> str:
        lo = float(match.group(1))
        hi = float(match.group(2))
        val = lo + (hi - lo) * q
        if "." in match.group(1) or "." in match.group(2):
            return f"{val:.1f}"
        return str(int(round(val)))

    return _RANGE_RE.sub(_sub, template)


def compile_item_affixes(
    pob_dir: str | Path = DEFAULT_POB_DIR,
    out_path: str | Path = DEFAULT_AFFIXES_PATH,
) -> dict[str, Any]:
    """Parse PoB2 Data/ModItem.lua and Data/Bases/*.lua into a compact JSON index."""
    pob_path = Path(pob_dir)
    mod_file = pob_path / "Data" / "ModItem.lua"
    if not mod_file.is_file():
        raise FileNotFoundError(f"ModItem.lua not found at {mod_file}")

    raw_mods = parse_lua_table(mod_file.read_text(encoding="utf-8", errors="replace"))
    mods_out: list[dict[str, Any]] = []

    if isinstance(raw_mods, dict):
        for mod_id, entry in raw_mods.items():
            if not isinstance(entry, dict):
                continue
            mtype = str(entry.get("type") or "")
            if mtype not in ("Prefix", "Suffix"):
                continue

            # Positional string entries (1, 2, ...) hold the stat templates.
            lines: list[str] = []
            idx = 1
            while idx in entry:
                if isinstance(entry[idx], str) and entry[idx].strip():
                    lines.append(entry[idx].strip())
                idx += 1
            if not lines:
                continue

            wkeys = [str(k) for k in _as_list(entry.get("weightKey") or []) if isinstance(k, str)]
            wvals = [int(v) for v in _as_list(entry.get("weightVal") or []) if isinstance(v, (int, float))]
            if not wkeys or not wvals or all(v <= 0 for v in wvals):
                continue

            trade_hashes: list[str] = []
            th = entry.get("tradeHashes")
            if isinstance(th, dict):
                for hkey in th.keys():
                    trade_hashes.append(str(hkey))

            mods_out.append({
                "id": str(mod_id),
                "type": mtype,
                "affix": str(entry.get("affix") or ""),
                "group": str(entry.get("group") or mod_id),
                "level": int(entry.get("level", 1) or 1),
                "lines": lines,
                "wk": wkeys,
                "wv": wvals,
                "tags": [str(t) for t in _as_list(entry.get("modTags") or []) if isinstance(t, str)],
                "th": trade_hashes,
            })

    bases_out: dict[str, dict[str, Any]] = {}
    bases_dir = pob_path / "Data" / "Bases"
    if bases_dir.is_dir():
        for lua_file in sorted(bases_dir.glob("*.lua")):
            parsed_bases = parse_item_bases_lua(lua_file.read_text(encoding="utf-8", errors="replace"))
            for _meta_id, b in parsed_bases.items():
                if not isinstance(b, dict):
                    continue
                bname = str(b.get("name") or "").strip()
                btype = str(b.get("type") or "").strip()
                if not bname or not btype:
                    continue
                tags_tbl = b.get("tags") if isinstance(b.get("tags"), dict) else {}
                tag_list = sorted(str(k) for k, v in tags_tbl.items() if v)
                req_tbl = b.get("req") if isinstance(b.get("req"), dict) else {}
                implicit = b.get("implicit")
                entry_out: dict[str, Any] = {
                    "name": bname,
                    "type": btype,
                    "sub_type": str(b.get("subType") or ""),
                    "tags": tag_list,
                    "implicit": str(implicit) if isinstance(implicit, str) and implicit.strip() else None,
                    "req_level": int(req_tbl.get("level", 0) or 0),
                }
                if isinstance(b.get("armour"), dict):
                    entry_out["armour"] = {
                        str(k): v for k, v in b["armour"].items() if isinstance(v, (int, float))
                    }
                if isinstance(b.get("weapon"), dict):
                    entry_out["weapon"] = {
                        str(k): v for k, v in b["weapon"].items() if isinstance(v, (int, float))
                    }
                if isinstance(b.get("spirit"), (int, float)):
                    entry_out["spirit"] = float(b["spirit"])
                bases_out[bname.lower()] = entry_out

    payload = {"mods": mods_out, "bases": bases_out}
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, target)
    return payload


def compile_trade_stats(
    pob_dir: str | Path = DEFAULT_POB_DIR,
    out_path: str | Path = DEFAULT_TRADE_STATS_PATH,
) -> dict[str, str]:
    """Parse PoB2 Data/TradeSiteStats.lua into normalized stat text -> trade stat id."""
    pob_path = Path(pob_dir)
    ts_file = pob_path / "Data" / "TradeSiteStats.lua"
    if not ts_file.is_file():
        raise FileNotFoundError(f"TradeSiteStats.lua not found at {ts_file}")

    raw = parse_lua_table(ts_file.read_text(encoding="utf-8", errors="replace"))
    mapping: dict[str, str] = {}
    priority = {"explicit": 0, "pseudo": 1, "implicit": 2, "enchant": 3, "rune": 4}
    best_prio: dict[str, int] = {}

    for group in _as_list(raw):
        if not isinstance(group, dict):
            continue
        for entry in _as_list(group.get("entries") or []):
            if not isinstance(entry, dict):
                continue
            sid = entry.get("id")
            text = entry.get("text")
            etype = str(entry.get("type") or "").lower()
            if not isinstance(sid, str) or not isinstance(text, str):
                continue
            if etype not in priority:
                continue
            norm = normalize_stat_template(text)
            if not norm:
                continue
            p = priority[etype]
            if norm not in mapping or p < best_prio[norm]:
                mapping[norm] = sid
                best_prio[norm] = p

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(mapping, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, target)
    return mapping


def load_item_affixes(
    path: str | Path = DEFAULT_AFFIXES_PATH,
    pob_dir: str | Path = DEFAULT_POB_DIR,
) -> dict[str, Any]:
    p = Path(path)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return compile_item_affixes(pob_dir=pob_dir, out_path=p)


def load_trade_stats(
    path: str | Path = DEFAULT_TRADE_STATS_PATH,
    pob_dir: str | Path = DEFAULT_POB_DIR,
) -> dict[str, str]:
    p = Path(path)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    return compile_trade_stats(pob_dir=pob_dir, out_path=p)


def get_base_info(affix_data: dict[str, Any], base_name: str | None) -> dict[str, Any] | None:
    if not base_name:
        return None
    bases = affix_data.get("bases") or {}
    return bases.get(base_name.strip().lower())


def list_bases_for_slot(affix_data: dict[str, Any], slot_name: str, base_type_filter: str | None = None) -> list[dict[str, Any]]:
    allowed = _SLOT_TO_BASE_TYPES.get(slot_name, set())
    if base_type_filter:
        allowed = {base_type_filter}
    out = []
    for b in (affix_data.get("bases") or {}).values():
        if b.get("type") in allowed and "not_for_sale" not in (b.get("tags") or ()):
            out.append(b)
    out.sort(key=lambda b: (-int(b.get("req_level") or 0), str(b.get("name") or "")))
    return out


def get_legal_mods_for_base(
    affix_data: dict[str, Any],
    base_name: str | None,
    slot_name: str,
    max_ilvl: int = 82,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return `(legal_prefixes, legal_suffixes)` honoring PoE's ordered weightKey rules."""
    base = get_base_info(affix_data, base_name)
    if base and base.get("tags"):
        # Exclude special tree-only craft tags (e.g. genesis_tree_caster) so only standard legal rolls appear.
        base_tags = {t for t in base["tags"] if not t.startswith("genesis_tree_")}
        base_tags.add("default")
    else:
        base_tags = set(_SLOT_FALLBACK_TAGS.get(slot_name, ["default"]))

    prefixes: list[dict[str, Any]] = []
    suffixes: list[dict[str, Any]] = []

    for mod in affix_data.get("mods") or ():
        if int(mod.get("level") or 1) > max_ilvl:
            continue
        wkeys = mod.get("wk") or ()
        wvals = mod.get("wv") or ()
        weight = 0
        for wk, wv in zip(wkeys, wvals):
            if wk in base_tags:
                weight = int(wv)
                break
        if weight <= 0:
            continue
        if mod.get("type") == "Prefix":
            prefixes.append(mod)
        elif mod.get("type") == "Suffix":
            suffixes.append(mod)

    return prefixes, suffixes
