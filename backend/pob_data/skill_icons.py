"""Compile PoE 2 skill & support gem icon URLs and attribute colors from PoB2."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from backend.pob_data.compiler import DEFAULT_POB_DIR

DEFAULT_SKILL_ICONS_PATH = "data/compiled/skill_icons.json"
POE2DB_IMAGE_BASE = "https://cdn.poe2db.tw/image/"

_BLOCK_SPLIT_RE = re.compile(r'skills\["([^"]+)"\]\s*=\s*\{')
_NAME_RE = re.compile(r'\bname\s*=\s*"([^"]+)"')
_ICON_RE = re.compile(r'\bicon\s*=\s*"([^"]+)"')
_COLOR_RE = re.compile(r'\bcolor\s*=\s*(\d+)')
_SUPPORT_RE = re.compile(r'\bsupport\s*=\s*true\b')


def _icon_to_url(raw_icon: str) -> str:
    cleaned = raw_icon.strip().lstrip("/")
    if cleaned.lower().endswith(".dds"):
        cleaned = cleaned[:-4] + ".webp"
    return f"{POE2DB_IMAGE_BASE}{cleaned}"


def compile_skill_icons(
    pob_dir: str | Path = DEFAULT_POB_DIR,
    out_path: str | Path = DEFAULT_SKILL_ICONS_PATH,
) -> dict[str, dict[str, Any]]:
    """Scan PoB2 Data/Skills/*.lua for skill/support names, icon URLs, and gem colors."""
    skills_dir = Path(pob_dir) / "Data" / "Skills"
    if not skills_dir.is_dir():
        return {}

    index: dict[str, dict[str, Any]] = {}
    for lua_file in sorted(skills_dir.glob("*.lua")):
        text = lua_file.read_text(encoding="utf-8", errors="ignore")
        parts = _BLOCK_SPLIT_RE.split(text)
        for i in range(1, len(parts) - 1, 2):
            body = parts[i + 1][:1600]
            m_name = _NAME_RE.search(body)
            if not m_name:
                continue
            name = m_name.group(1).strip()
            if not name:
                continue
            key = name.lower()
            m_icon = _ICON_RE.search(body)
            icon_url = _icon_to_url(m_icon.group(1)) if m_icon else None
            m_color = _COLOR_RE.search(body)
            color = int(m_color.group(1)) if m_color else 4
            is_support = bool(_SUPPORT_RE.search(body))

            existing = index.get(key)
            if existing is None:
                index[key] = {
                    "name": name,
                    "icon": icon_url,
                    "color": color,
                    "support": is_support,
                }
            elif not existing.get("icon") and icon_url:
                existing["icon"] = icon_url
            elif existing.get("color") == 4 and color != 4:
                existing["color"] = color

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(index, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp_path, target)
    return index


def load_skill_icons(
    path: str | Path = DEFAULT_SKILL_ICONS_PATH,
    pob_dir: str | Path = DEFAULT_POB_DIR,
) -> dict[str, dict[str, Any]]:
    """Load precompiled skill_icons.json, compiling on demand if PoB2 Skills exist."""
    p = Path(path)
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    if (Path(pob_dir) / "Data" / "Skills").is_dir():
        return compile_skill_icons(pob_dir=pob_dir, out_path=p)
    return {}
