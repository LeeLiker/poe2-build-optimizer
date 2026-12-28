"""Stdlib-only parser for Path of Building 2 codes, pobb.in URLs, and XML."""

from __future__ import annotations

import base64
import re
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from typing import Any, Callable

DEFAULT_TIMEOUT = 15.0
USER_AGENT = "poe2-build-optimizer/0.1 (stdlib)"

_POBBIN_RE = re.compile(r"^https?://(?:www\.)?pobb\.in/([A-Za-z0-9_-]+)(?:/raw)?/?(?:\?.*)?$", re.I)
_POE2DB_POB_RE = re.compile(r"^https?://(?:www\.)?poe2db\.tw/pob/([A-Za-z0-9_-]+)(?:/raw)?/?(?:\?.*)?$", re.I)
_MOD_TAG_RE = re.compile(r"\{(?:enchant|rune|desecrated|crafted|fractured|scourge|tags|range|variant):?[^}]*\}")
_IMPLICITS_RE = re.compile(r"^Implicits:\s*(\d+)$")
_ALLOCATES_RE = re.compile(r"^Allocates\s+(.+)$", re.I)
_RUNE_RE = re.compile(r"^Rune:\s*(.+)$")
_SOCKETS_RE = re.compile(r"^Sockets:\s*(.+)$")
_INT_LINE_RE = re.compile(r"^(Item Level|Quality|LevelReq):\s*(\d+)$")

_SKIP_ITEM_PREFIXES = (
    "Unique ID:",
    "Item Level:",
    "Quality:",
    "LevelReq:",
    "Sockets:",
    "Rune:",
    "Limited to:",
    "Radius:",
    "Charm Slots:",
    "Energy Shield:",
    "Armour:",
    "Evasion Rating:",
    "Evasion:",
    "Ward:",
    "Block:",
    "Spirit:",
    "Physical Damage:",
    "Elemental Damage:",
    "Chaos Damage:",
    "Critical Hit Chance:",
    "Attacks per Second:",
    "Weapon Range:",
    "Reload Time:",
    "Chance to Block:",
    "Requirement",
    "Note:",
)


def _default_get(url: str, timeout: float = DEFAULT_TIMEOUT) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/plain, */*"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def decode_pob_code(
    code_or_url: str,
    http_get: Callable[[str], str] | None = None,
) -> str:
    """Decode a PoB2 export code, ``pobb.in`` URL, or raw XML into XML text."""
    if not isinstance(code_or_url, str) or not code_or_url.strip():
        raise ValueError("build input must be a non-empty PoB2 code, pobb.in URL, or XML")

    raw = code_or_url.strip()
    if raw.startswith("<"):
        if "<PathOfBuilding" not in raw:
            raise ValueError("XML input does not look like a Path of Building export")
        return raw

    m_url = _POBBIN_RE.match(raw)
    m_poe2db = _POE2DB_POB_RE.match(raw)
    if m_url or m_poe2db:
        if m_url:
            build_id = m_url.group(1)
            raw_url = f"https://pobb.in/{build_id}/raw"
        else:
            assert m_poe2db is not None
            build_id = m_poe2db.group(1)
            raw_url = f"https://poe2db.tw/pob/{build_id}/raw"
        getter = http_get or _default_get
        try:
            raw = str(getter(raw_url)).strip()
        except Exception as exc:
            raise ValueError(f"failed to fetch {raw_url}: {exc}") from exc
        if raw.startswith("<") and "<PathOfBuilding" in raw:
            return raw

    compact = "".join(raw.split())
    if not compact:
        raise ValueError("empty PoB2 code after fetching")
    normalized = compact.replace("-", "+").replace("_", "/")
    padded = normalized + ("=" * (-len(normalized) % 4))
    try:
        compressed = base64.b64decode(padded, validate=False)
        xml_bytes = zlib.decompress(compressed)
        xml_text = xml_bytes.decode("utf-8")
    except Exception as exc:
        raise ValueError(f"invalid PoB2 base64/zlib code: {exc}") from exc

    if "<PathOfBuilding" not in xml_text:
        raise ValueError("decoded payload is not a valid Path of Building XML document")
    return xml_text


def _strip_tags(line: str) -> str:
    return re.sub(r"\s{2,}", " ", _MOD_TAG_RE.sub("", line)).strip()


def _parse_int_list(raw: str | None) -> list[int]:
    if not raw:
        return []
    out: list[int] = []
    for part in raw.split(","):
        token = part.strip()
        if not token:
            continue
        try:
            out.append(int(token))
        except ValueError:
            continue
    return out


def _parse_item_text(item_id: int, raw_text: str) -> dict[str, Any]:
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]
    rarity = "NORMAL"
    idx = 0
    if lines and lines[0].upper().startswith("RARITY:"):
        rarity = lines[0].split(":", 1)[1].strip().upper()
        idx = 1

    name = lines[idx] if idx < len(lines) else ""
    idx += 1
    base_type = ""
    if rarity in ("RARE", "UNIQUE", "RELIC") and idx < len(lines) and ":" not in lines[idx]:
        base_type = lines[idx]
        idx += 1
    else:
        base_type = name

    item_level: int | None = None
    quality = 0
    level_req = 0
    sockets = ""
    socketed_runes: list[str] = []
    anoint: str | None = None
    implicits: list[str] = []
    explicits: list[str] = []
    corrupted = False
    implicits_expected = 0

    while idx < len(lines):
        ln = lines[idx]
        idx += 1
        m_int = _INT_LINE_RE.match(ln)
        if m_int:
            label, num = m_int.group(1), int(m_int.group(2))
            if label == "Item Level":
                item_level = num
            elif label == "Quality":
                quality = num
            elif label == "LevelReq":
                level_req = num
            continue
        m_sock = _SOCKETS_RE.match(ln)
        if m_sock:
            sockets = m_sock.group(1).strip()
            continue
        m_rune = _RUNE_RE.match(ln)
        if m_rune:
            socketed_runes.append(m_rune.group(1).strip())
            continue
        m_imp = _IMPLICITS_RE.match(ln)
        if m_imp:
            implicits_expected = int(m_imp.group(1))
            break
        if ln == "Corrupted":
            corrupted = True
            continue
        if ln.startswith(_SKIP_ITEM_PREFIXES):
            continue

    imp_count = 0
    while idx < len(lines) and imp_count < implicits_expected:
        ln = lines[idx]
        idx += 1
        imp_count += 1
        cleaned = _strip_tags(ln)
        m_an = _ALLOCATES_RE.match(cleaned)
        if m_an:
            anoint = m_an.group(1).strip()
        if cleaned:
            implicits.append(cleaned)

    while idx < len(lines):
        ln = lines[idx]
        idx += 1
        if ln == "Corrupted":
            corrupted = True
            continue
        if ln in ("Mirrored", "Unmodifiable", "Synthesised Item"):
            continue
        if ln.startswith(_SKIP_ITEM_PREFIXES):
            continue
        cleaned = _strip_tags(ln)
        m_an = _ALLOCATES_RE.match(cleaned)
        if m_an:
            anoint = m_an.group(1).strip()
        if cleaned:
            explicits.append(cleaned)

    socket_count = sum(1 for tok in sockets.split() if "S" in tok.upper())
    return {
        "id": item_id,
        "rarity": rarity,
        "name": name,
        "base_type": base_type,
        "item_level": item_level,
        "quality": quality,
        "level_req": level_req,
        "sockets": sockets,
        "socket_count": socket_count,
        "socketed_runes": socketed_runes,
        "anoint": anoint,
        "implicits": implicits,
        "explicits": explicits,
        "corrupted": corrupted,
        "raw_text": (raw_text or "").strip(),
    }


def parse_pob_xml(xml_text: str) -> dict[str, Any]:
    """Parse decoded PoB2 XML into a structured Python dictionary."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"malformed Path of Building XML: {exc}") from exc

    if root.tag not in ("PathOfBuilding2", "PathOfBuilding"):
        raise ValueError(f"unexpected root XML tag {root.tag!r}")

    build_el = root.find("Build")
    class_name = build_el.attrib.get("className", "") if build_el is not None else ""
    ascendancy = build_el.attrib.get("ascendClassName", "") if build_el is not None else ""
    if ascendancy.lower() == "none":
        ascendancy = ""
    try:
        level = int(build_el.attrib.get("level", "1")) if build_el is not None else 1
    except ValueError:
        level = 1
    try:
        main_socket_group = int(build_el.attrib.get("mainSocketGroup", "1")) if build_el is not None else 1
    except ValueError:
        main_socket_group = 1

    player_stats: dict[str, float] = {}
    if build_el is not None:
        for ps in build_el.findall("PlayerStat"):
            stat = ps.attrib.get("stat")
            val = ps.attrib.get("value")
            if not stat or val is None:
                continue
            try:
                player_stats[stat] = float(val)
            except ValueError:
                continue

    # Passive tree
    tree_version = ""
    class_id = ""
    asc_id = ""
    allocated_nodes: list[int] = []
    socketed_jewels: dict[str, int] = {}
    attr_choices: dict[str, list[int]] = {"str": [], "dex": [], "int": []}

    spec_el = root.find("Tree/Spec")
    if spec_el is not None:
        tree_version = spec_el.attrib.get("treeVersion", "")
        class_id = spec_el.attrib.get("classId", "")
        asc_id = spec_el.attrib.get("ascendClassId", "")
        allocated_nodes = _parse_int_list(spec_el.attrib.get("nodes"))
        sockets_el = spec_el.find("Sockets")
        if sockets_el is not None:
            for s in sockets_el.findall("Socket"):
                nid = s.attrib.get("nodeId")
                iid = s.attrib.get("itemId")
                if nid and iid and iid != "0":
                    try:
                        socketed_jewels[str(nid)] = int(iid)
                    except ValueError:
                        continue
        override_el = spec_el.find("Overrides/AttributeOverride")
        if override_el is not None:
            attr_choices["str"] = _parse_int_list(override_el.attrib.get("strNodes"))
            attr_choices["dex"] = _parse_int_list(override_el.attrib.get("dexNodes"))
            attr_choices["int"] = _parse_int_list(override_el.attrib.get("intNodes"))

    # Items
    all_items: dict[int, dict[str, Any]] = {}
    equipped_items: dict[str, dict[str, Any]] = {}
    items_el = root.find("Items")
    if items_el is not None:
        active_set_id = items_el.attrib.get("activeItemSet", "1")
        for it_el in items_el.findall("Item"):
            raw_id = it_el.attrib.get("id")
            if not raw_id:
                continue
            try:
                iid = int(raw_id)
            except ValueError:
                continue
            all_items[iid] = _parse_item_text(iid, it_el.text or "")

        item_set = None
        for iset in items_el.findall("ItemSet"):
            if iset.attrib.get("id") == active_set_id:
                item_set = iset
                break
        if item_set is None:
            item_set = items_el.find("ItemSet")
        if item_set is not None:
            for slot_el in item_set.findall("Slot"):
                slot_name = slot_el.attrib.get("name", "")
                raw_iid = slot_el.attrib.get("itemId", "0")
                try:
                    iid = int(raw_iid)
                except ValueError:
                    continue
                if slot_name and iid > 0 and iid in all_items:
                    equipped_items[slot_name] = all_items[iid]

    # Skills
    groups: list[dict[str, Any]] = []
    skills_el = root.find("Skills")
    if skills_el is not None:
        active_ss_id = skills_el.attrib.get("activeSkillSet", "1")
        skill_set = None
        for ss in skills_el.findall("SkillSet"):
            if ss.attrib.get("id") == active_ss_id:
                skill_set = ss
                break
        if skill_set is None:
            skill_set = skills_el.find("SkillSet")
        skill_container = skill_set if skill_set is not None else skills_el
        for sk_el in skill_container.findall("Skill"):
            gems: list[dict[str, Any]] = []
            for g in sk_el.findall("Gem"):
                gname = g.attrib.get("nameSpec", "").strip()
                gem_id = g.attrib.get("gemId", "")
                if not gname:
                    continue
                is_sup = ("SupportGem" in gem_id) or ("support" in gem_id.lower())
                try:
                    glvl = int(g.attrib.get("level", "1"))
                except ValueError:
                    glvl = 1
                try:
                    gqual = int(g.attrib.get("quality", "0"))
                except ValueError:
                    gqual = 0
                gems.append({
                    "name": gname,
                    "level": glvl,
                    "quality": gqual,
                    "enabled": g.attrib.get("enabled", "true").lower() == "true",
                    "is_support": is_sup,
                    "gem_id": gem_id,
                })
            groups.append({
                "slot": sk_el.attrib.get("slot", ""),
                "source": sk_el.attrib.get("source", ""),
                "enabled": sk_el.attrib.get("enabled", "true").lower() == "true",
                "gems": gems,
            })

    main_skill = ""
    main_supports: list[str] = []
    if 1 <= main_socket_group <= len(groups):
        mg = groups[main_socket_group - 1]
        for gem in mg["gems"]:
            if not gem["enabled"]:
                continue
            if not gem["is_support"] and not main_skill:
                main_skill = gem["name"]
            elif gem["is_support"]:
                main_supports.append(gem["name"])
    if not main_skill:
        for grp in groups:
            if not grp["enabled"]:
                continue
            for gem in grp["gems"]:
                if gem["enabled"] and not gem["is_support"]:
                    main_skill = gem["name"]
                    main_supports = [g["name"] for g in grp["gems"] if g["enabled"] and g["is_support"]]
                    break
            if main_skill:
                break

    return {
        "raw_xml": xml_text,
        "class_name": class_name,
        "ascendancy": ascendancy,
        "level": level,
        "tree_version": tree_version,
        "main_socket_group": main_socket_group,
        "player_stats": player_stats,
        "tree": {
            "tree_version": tree_version,
            "class_id": class_id,
            "ascendancy_id": asc_id,
            "allocated_nodes": allocated_nodes,
            "socketed_jewels": socketed_jewels,
            "attribute_choices": attr_choices,
        },
        "equipped_items": equipped_items,
        "all_items": all_items,
        "skills": {
            "main_skill": main_skill,
            "main_supports": main_supports,
            "groups": groups,
        },
    }


def parse_build(
    code_or_url: str,
    http_get: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Decode and parse a PoB2 export code, pobb.in URL, or raw XML."""
    return parse_pob_xml(decode_pob_code(code_or_url, http_get=http_get))
