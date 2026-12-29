"""Compile PoB2 Lua/JSON data files into fast JSON indexes for the optimizer."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any

from backend.pob_data.lua_parser import parse_item_bases_lua, parse_lua_table

_VERSION_RE = re.compile(r'<Version[^>]*\bnumber="([0-9]+(?:\.[0-9]+)*)"')
_TREE_VER_RE = re.compile(r"^(\d+(?:_\d+)+)$")

REQUIRED_COMPILED_FILES: tuple[str, ...] = (
    "tree_1_0.json",
    "runes.json",
    "liquid_emotions.json",
    "uniques.json",
    "bases.json",
    "tree_visuals_1_0.json",
    "skill_icons.json",
    "item_affixes.json",
    "trade_stats.json",
    "skill_catalog.json",
)
POB_META_FILENAME = "pob_meta.json"


def _pob_candidate_dirs() -> list[Path]:
    """Return candidate local PoB2 installation directories in preference order."""
    cands: list[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        cands.append(Path(appdata) / "Path of Building Community (PoE2)")
    cands.append(Path(r"C:\Users\karad\Desktop\PoB2"))
    return cands


def parse_tree_version_tuple(version_str: str) -> tuple[int, ...]:
    """Parse a TreeData version folder name like '1_0' or '2_1' into an int tuple."""
    if not version_str or not _TREE_VER_RE.match(version_str.strip()):
        return ()
    try:
        return tuple(int(part) for part in version_str.strip().split("_"))
    except ValueError:
        return ()


def _parse_pob_manifest_version(pob_dir: Path) -> tuple[int, ...]:
    """Parse semver tuple from PoB2 manifest.xml, returning () when unavailable."""
    ver_str = get_pob_version_string(pob_dir)
    if not ver_str or ver_str == "unknown":
        return ()
    try:
        return tuple(int(part) for part in ver_str.split("."))
    except ValueError:
        return ()


def get_pob_version_string(pob_dir: str | Path) -> str:
    """Read the PoB2 version number string from manifest.xml, or 'unknown'."""
    manifest = Path(pob_dir) / "manifest.xml"
    if not manifest.is_file():
        return "unknown"
    try:
        head = manifest.read_text(encoding="utf-8", errors="ignore")[:1024]
    except OSError:
        return "unknown"
    m = _VERSION_RE.search(head)
    return m.group(1) if m else "unknown"


def detect_latest_tree_source(pob_dir: str | Path) -> tuple[str, Path] | None:
    """Find the newest TreeData/<ver>/tree.lua (or tree.json fallback) in *pob_dir*."""
    tree_root = Path(pob_dir) / "TreeData"
    if not tree_root.is_dir():
        return None
    lua_cands: list[tuple[tuple[int, ...], str, Path]] = []
    json_cands: list[tuple[tuple[int, ...], str, Path]] = []
    for child in tree_root.iterdir():
        if not child.is_dir():
            continue
        ver_tuple = parse_tree_version_tuple(child.name)
        if not ver_tuple:
            continue
        lua_path = child / "tree.lua"
        json_path = child / "tree.json"
        if lua_path.is_file():
            lua_cands.append((ver_tuple, child.name, lua_path))
        elif json_path.is_file():
            json_cands.append((ver_tuple, child.name, json_path))
    if lua_cands:
        _, ver_str, path = max(lua_cands, key=lambda item: item[0])
        return (ver_str, path)
    if json_cands:
        _, ver_str, path = max(json_cands, key=lambda item: item[0])
        return (ver_str, path)
    return None


def detect_latest_tree_dir(pob_dir: str | Path) -> Path | None:
    """Return the directory containing the newest passive tree file in *pob_dir*."""
    src = detect_latest_tree_source(pob_dir)
    return src[1].parent if src is not None else None


def detect_default_pob_dir() -> str:
    """Auto-detect the newest valid local PoB2 installation directory."""
    env_dir = (os.environ.get("POB2_DIR") or "").strip()
    if env_dir:
        ep = Path(env_dir)
        if detect_latest_tree_source(ep) is not None or (ep / "Launch.lua").is_file():
            return str(ep)

    valid: list[Path] = [
        p for p in _pob_candidate_dirs()
        if detect_latest_tree_source(p) is not None
    ]
    if not valid:
        return r"C:\Users\karad\Desktop\PoB2"

    def _sort_key(p: Path) -> tuple[tuple[int, ...], tuple[int, ...], float]:
        ver = _parse_pob_manifest_version(p)
        latest = detect_latest_tree_source(p)
        tree_ver = parse_tree_version_tuple(latest[0]) if latest is not None else ()
        try:
            mtime = latest[1].stat().st_mtime if latest is not None else 0.0
        except OSError:
            mtime = 0.0
        return (ver, tree_ver, mtime)

    return str(max(valid, key=_sort_key))


def detect_webp_tree_assets_dir(pob_dir: str | Path | None = None) -> Path | None:
    """Find the newest TreeData/<ver> directory containing browser-ready .webp sprite sheets."""
    search_roots: list[Path] = []
    if pob_dir is not None:
        search_roots.append(Path(pob_dir))
    search_roots.extend(_pob_candidate_dirs())
    seen: set[str] = set()
    for root in search_roots:
        tree_root = root / "TreeData"
        if not tree_root.is_dir():
            continue
        ver_dirs: list[tuple[tuple[int, ...], Path]] = []
        for child in tree_root.iterdir():
            if not child.is_dir():
                continue
            vt = parse_tree_version_tuple(child.name)
            if vt:
                ver_dirs.append((vt, child))
        for _, tree_dir in sorted(ver_dirs, key=lambda item: item[0], reverse=True):
            key = str(tree_dir).lower()
            if key in seen:
                continue
            seen.add(key)
            if (tree_dir / "skills.webp").is_file() and (tree_dir / "frame.webp").is_file():
                return tree_dir
    return None


DEFAULT_POB_DIR = detect_default_pob_dir()
DEFAULT_COMPILED_DIR = "data/compiled"

_BRACED_TAG_RE = re.compile(r"\{(?:variant|tags|range|enchant|rune|desecrated|crafted|fractured|scourge):?[^}]*\}")
_VARIANT_TAG_RE = re.compile(r"\{variant:([0-9,]+)\}")
_IMPLICITS_RE = re.compile(r"^Implicits:\s*(\d+)$")
_LEAGUE_RE = re.compile(r"^League:\s*(.+)$")
_VARIANT_DEF_RE = re.compile(r"^Variant:\s*(.+)$")
_SKIP_UNIQUE_PREFIXES = (
    "Variant:",
    "Selected Variant:",
    "Source:",
    "Requires Level",
    "LevelReq:",
    "Limited to:",
    "Unique ID:",
    "Item Level:",
    "Quality:",
    "Sockets:",
    "Has Alt Variant",
    "Crafted:",
    "Prefix:",
    "Suffix:",
)


def _at(seq_or_dict: Any, idx_zero_based: int, default: Any = 0.0) -> Any:
    """Index either a 0-based list or a 1-based Lua dict."""
    if isinstance(seq_or_dict, list):
        return seq_or_dict[idx_zero_based] if 0 <= idx_zero_based < len(seq_or_dict) else default
    if isinstance(seq_or_dict, dict):
        if (idx_zero_based + 1) in seq_or_dict:
            return seq_or_dict[idx_zero_based + 1]
        if idx_zero_based in seq_or_dict:
            return seq_or_dict[idx_zero_based]
        s1 = str(idx_zero_based + 1)
        if s1 in seq_or_dict:
            return seq_or_dict[s1]
    return default


def _as_list(val: Any) -> list[Any]:
    """Convert a Lua array list or integer-keyed dict to a Python list."""
    if isinstance(val, list):
        return val
    if isinstance(val, dict):
        int_keys = sorted(k for k in val if isinstance(k, int))
        if int_keys:
            return [val[k] for k in int_keys]
        return list(val.values())
    return []


def _strip_mod_tags(line: str) -> str:
    cleaned = _BRACED_TAG_RE.sub("", line).strip()
    return re.sub(r"\s{2,}", " ", cleaned)


def _compile_tree(pob_path: Path) -> dict[str, Any]:
    latest = detect_latest_tree_source(pob_path)
    if latest is None:
        raise FileNotFoundError(f"No PoB2 passive tree found under {pob_path / 'TreeData'}")
    version, tree_path = latest

    if tree_path.suffix.lower() == ".lua":
        raw_tree = parse_lua_table(tree_path.read_text(encoding="utf-8", errors="replace"))
    else:
        raw_tree = json.loads(tree_path.read_text(encoding="utf-8"))

    # Scan any legacy tree.json files (e.g. 0_5/tree.json) in ascending version order for anoint recipes & fallback classes.
    recipes_by_id: dict[str, list[str]] = {}
    recipes_by_name: dict[str, list[str]] = {}
    fallback_classes_raw: list[Any] = []
    tree_root = pob_path / "TreeData"
    json_sources: list[tuple[tuple[int, ...], Path]] = []
    if tree_root.is_dir():
        for child in tree_root.iterdir():
            if not child.is_dir():
                continue
            vt = parse_tree_version_tuple(child.name)
            jp = child / "tree.json"
            if vt and jp.is_file():
                json_sources.append((vt, jp))
    for _, jp in sorted(json_sources, key=lambda item: item[0]):
        try:
            raw_fb = json.loads(jp.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(raw_fb, dict):
            if raw_fb.get("classes"):
                fallback_classes_raw = _as_list(raw_fb["classes"])
            for nid, node in (raw_fb.get("nodes") or {}).items():
                if isinstance(node, dict) and node.get("recipe"):
                    rec = [str(x) for x in _as_list(node["recipe"]) if x]
                    if rec:
                        recipes_by_id[str(nid)] = rec
                        if isinstance(node.get("name"), str) and node["name"].strip():
                            recipes_by_name[node["name"].strip().lower()] = rec

    constants = raw_tree.get("constants") if isinstance(raw_tree.get("constants"), dict) else {}
    orbit_radii = constants.get("orbitRadii") or []
    orbit_angles = constants.get("orbitAnglesByOrbit") or []
    groups = raw_tree.get("groups") if isinstance(raw_tree.get("groups"), dict) else {}
    raw_nodes = raw_tree.get("nodes") if isinstance(raw_tree.get("nodes"), dict) else {}

    nodes_out: dict[str, dict[str, Any]] = {}
    raw_edges: list[tuple[int, int]] = []
    class_starts: dict[str, int] = {}

    for raw_key, nd in raw_nodes.items():
        if raw_key == "root" or not isinstance(nd, dict):
            continue
        try:
            nid = int(raw_key)
        except (TypeError, ValueError):
            continue

        gid = nd.get("group")
        grp = groups.get(gid) if isinstance(groups, dict) and gid is not None else None
        if grp is None and isinstance(groups, dict) and gid is not None:
            grp = groups.get(str(gid))
        gx = float(grp.get("x", 0.0)) if isinstance(grp, dict) else 0.0
        gy = float(grp.get("y", 0.0)) if isinstance(grp, dict) else 0.0

        orbit = int(nd.get("orbit", 0) or 0)
        orbit_idx = int(nd.get("orbitIndex", 0) or 0)
        radius = float(_at(orbit_radii, orbit, 0.0) or 0.0)
        angle_table = _at(orbit_angles, orbit, [])
        angle = float(_at(angle_table, orbit_idx, 0.0) or 0.0)
        x = round(gx + radius * math.sin(angle), 2)
        y = round(gy - radius * math.cos(angle), 2)

        # In 0_5/tree.json connections live under `out`/`in`; in 1_0/tree.lua under `connections`.
        conns = nd.get("connections")
        if conns:
            for c in _as_list(conns):
                cid = c.get("id") if isinstance(c, dict) else c
                try:
                    target = int(cid)
                except (TypeError, ValueError):
                    continue
                raw_edges.append((nid, target))
        else:
            for field in ("out", "in"):
                for cid in _as_list(nd.get(field)):
                    try:
                        raw_edges.append((nid, int(cid)))
                    except (TypeError, ValueError):
                        continue

        name = str(nd.get("name") or "")
        stats = [str(s) for s in _as_list(nd.get("stats")) if isinstance(s, str) and s.strip()]
        is_notable = bool(nd.get("isNotable"))
        is_keystone = bool(nd.get("isKeystone"))
        is_jewel_socket = bool(nd.get("isJewelSocket"))
        is_attribute = bool(nd.get("isAttribute"))
        asc = nd.get("ascendancyName")
        asc_str = str(asc) if isinstance(asc, str) and asc.strip() else None
        starts = [str(s) for s in _as_list(nd.get("classesStart")) if isinstance(s, str)]
        for cls_name in starts:
            class_starts[cls_name] = nid

        recipe = nd.get("recipe")
        if recipe:
            recipe_list = [str(r) for r in _as_list(recipe) if r]
        elif is_notable:
            recipe_list = recipes_by_id.get(str(nid)) or recipes_by_name.get(name.strip().lower()) or []
        else:
            recipe_list = []

        nodes_out[str(nid)] = {
            "id": nid,
            "name": name,
            "x": x,
            "y": y,
            "stats": stats,
            "connections": [],
            "is_notable": is_notable,
            "is_keystone": is_keystone,
            "is_jewel_socket": is_jewel_socket,
            "is_attribute": is_attribute,
            "is_ascendancy_start": bool(nd.get("isAscendancyStart")),
            "ascendancy": asc_str,
            "classes_start": starts,
            "recipe": recipe_list,
        }

    # Build symmetric bidirectional adjacency lists for clean BFS traversal.
    adj: dict[str, set[int]] = {k: set() for k in nodes_out}
    for u, v in raw_edges:
        su, sv = str(u), str(v)
        if su in adj and sv in adj and u != v:
            adj[su].add(v)
            adj[sv].add(u)
    for k, neighbors in adj.items():
        nodes_out[k]["connections"] = sorted(neighbors)

    raw_classes = _as_list(raw_tree.get("classes"))
    if not raw_classes and fallback_classes_raw:
        raw_classes = fallback_classes_raw
    classes: list[dict[str, Any]] = []
    for cls in raw_classes:
        if not isinstance(cls, dict):
            continue
        cls_copy = dict(cls)
        cls_copy["ascendancies"] = [
            dict(a) for a in _as_list(cls.get("ascendancies")) if isinstance(a, dict)
        ]
        classes.append(cls_copy)

    return {
        "version": version,
        "tree_version": version,
        "classes": classes,
        "class_starts": class_starts,
        "nodes": nodes_out,
    }


def _compile_runes(pob_path: Path) -> list[dict[str, Any]]:
    path = pob_path / "Data" / "ModRunes.lua"
    if not path.is_file():
        return []
    raw = parse_lua_table(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(raw, dict):
        return []
    out: list[dict[str, Any]] = []
    for name, slot_map in raw.items():
        if not isinstance(name, str) or not isinstance(slot_map, dict):
            continue
        for slot, data in slot_map.items():
            if not isinstance(slot, str) or not isinstance(data, dict):
                continue
            stats = [
                str(v)
                for k, v in sorted(
                    ((k, v) for k, v in data.items() if isinstance(k, int) and isinstance(v, str)),
                    key=lambda kv: kv[0],
                )
            ]
            out.append({
                "name": name,
                "slot": slot.strip().lower(),
                "type": str(data.get("type") or "Rune"),
                "limit": int(data.get("limit") or 0),
                "level_req": int(data.get("levelReq") or 0),
                "stats": stats,
                "local_mod": bool(data.get("localMod")),
            })
    return out


def _compile_liquid_emotions(pob_path: Path) -> list[dict[str, Any]]:
    path = pob_path / "Data" / "LiquidEmotions.lua"
    if not path.is_file():
        return []
    raw = parse_lua_table(path.read_text(encoding="utf-8", errors="replace"))
    if not isinstance(raw, dict):
        return []
    out: list[dict[str, Any]] = []
    for meta_id, entry in raw.items():
        if not isinstance(entry, dict) or not entry.get("name"):
            continue
        out.append({
            "id": str(meta_id),
            "name": str(entry["name"]),
            "tier_level": int(entry.get("tierLevel") or 1),
            "radius_jewel": bool(entry.get("radiusJewel")),
            "mods": entry.get("mods") if isinstance(entry.get("mods"), dict) else {},
        })
    return out


def _parse_unique_block(block: str, category: str) -> dict[str, Any] | None:
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    if len(lines) < 2:
        return None
    name = lines[0]
    base_type = lines[1]
    league: str | None = None
    variant_count = 0
    implicits: list[str] = []
    explicits: list[str] = []

    i = 2
    implicits_expected = 0
    while i < len(lines):
        ln = lines[i]
        m_league = _LEAGUE_RE.match(ln)
        if m_league:
            league = m_league.group(1).strip()
            i += 1
            continue
        if _VARIANT_DEF_RE.match(ln):
            variant_count += 1
            i += 1
            continue
        if ln.startswith(_SKIP_UNIQUE_PREFIXES):
            i += 1
            continue
        m_imp = _IMPLICITS_RE.match(ln)
        if m_imp:
            implicits_expected = int(m_imp.group(1))
            i += 1
            break
        i += 1

    latest_variant = str(variant_count) if variant_count > 0 else None

    def _accept_line(line: str) -> bool:
        m = _VARIANT_TAG_RE.search(line)
        if not m or not latest_variant:
            return True
        nums = [x.strip() for x in m.group(1).split(",")]
        return latest_variant in nums

    imp_seen = 0
    while i < len(lines) and imp_seen < implicits_expected:
        ln = lines[i]
        i += 1
        imp_seen += 1
        if not _accept_line(ln):
            continue
        clean = _strip_mod_tags(ln)
        if clean:
            implicits.append(clean)

    while i < len(lines):
        ln = lines[i]
        i += 1
        if ln.startswith(_SKIP_UNIQUE_PREFIXES) or ln in ("Corrupted", "Mirrored", "Unmodifiable"):
            continue
        if not _accept_line(ln):
            continue
        clean = _strip_mod_tags(ln)
        if clean:
            explicits.append(clean)

    return {
        "name": name,
        "base_type": base_type,
        "category": category,
        "league": league,
        "implicits": implicits,
        "explicits": explicits,
        "raw_text": block.strip(),
    }


def _compile_uniques(pob_path: Path) -> list[dict[str, Any]]:
    uniques_dir = pob_path / "Data" / "Uniques"
    if not uniques_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for lua_file in sorted(uniques_dir.glob("*.lua")):
        raw = parse_lua_table(lua_file.read_text(encoding="utf-8", errors="replace"))
        for block in _as_list(raw):
            if not isinstance(block, str):
                continue
            parsed = _parse_unique_block(block, lua_file.stem.lower())
            if parsed is not None:
                out.append(parsed)
    return out


def _compile_bases(pob_path: Path) -> list[dict[str, Any]]:
    bases_dir = pob_path / "Data" / "Bases"
    if not bases_dir.is_dir():
        return []
    out: list[dict[str, Any]] = []
    for lua_file in sorted(bases_dir.glob("*.lua")):
        parsed = parse_item_bases_lua(lua_file.read_text(encoding="utf-8", errors="replace"))
        for item_id, entry in parsed.items():
            if not isinstance(entry, dict):
                continue
            req = entry.get("req") if isinstance(entry.get("req"), dict) else {}
            tags_raw = entry.get("tags") if isinstance(entry.get("tags"), dict) else {}
            tags = sorted(str(k) for k, v in tags_raw.items() if v)
            out.append({
                "id": item_id,
                "name": str(entry.get("name") or ""),
                "item_type": str(entry.get("type") or ""),
                "implicit": str(entry.get("implicit") or ""),
                "req_level": int(req.get("level") or 0),
                "tags": tags,
            })
    return out


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def compile_pob2_data(
    pob_dir: str | Path = DEFAULT_POB_DIR,
    out_dir: str | Path = DEFAULT_COMPILED_DIR,
) -> dict[str, int]:
    """Compile PoB2 Lua/JSON data files into fast JSON indexes in *out_dir*."""
    pob_path = Path(pob_dir)
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)

    tree = _compile_tree(pob_path)
    runes = _compile_runes(pob_path)
    emotions = _compile_liquid_emotions(pob_path)
    uniques = _compile_uniques(pob_path)
    bases = _compile_bases(pob_path)

    _write_json(target / "tree_1_0.json", tree)
    _write_json(target / "runes.json", runes)
    _write_json(target / "liquid_emotions.json", emotions)
    _write_json(target / "uniques.json", uniques)
    _write_json(target / "bases.json", bases)

    return {
        "tree_1_0.json": len(tree["nodes"]),
        "runes.json": len(runes),
        "liquid_emotions.json": len(emotions),
        "uniques.json": len(uniques),
        "bases.json": len(bases),
    }


def load_compiled_data(compiled_dir: str | Path = DEFAULT_COMPILED_DIR) -> dict[str, Any]:
    """Load the 5 compiled PoB2 JSON indexes from *compiled_dir*."""
    src = Path(compiled_dir)
    return {
        "tree": json.loads((src / "tree_1_0.json").read_text(encoding="utf-8")),
        "runes": json.loads((src / "runes.json").read_text(encoding="utf-8")),
        "liquid_emotions": json.loads((src / "liquid_emotions.json").read_text(encoding="utf-8")),
        "uniques": json.loads((src / "uniques.json").read_text(encoding="utf-8")),
        "bases": json.loads((src / "bases.json").read_text(encoding="utf-8")),
    }


def compute_pob_fingerprint(pob_dir: str | Path) -> dict[str, Any]:
    """Compute a fast stat-based fingerprint of a local PoB2 installation."""
    root = Path(pob_dir)
    latest = detect_latest_tree_source(root)
    tree_ver = latest[0] if latest is not None else "unknown"

    rel_files: list[str] = [
        "manifest.xml",
        "GameVersions.lua",
        "Data/Gems.lua",
        "Data/ModRunes.lua",
        "Data/ModItem.lua",
        "Data/TradeSiteStats.lua",
    ]
    if latest is not None:
        try:
            rel_files.append(latest[1].relative_to(root).as_posix())
        except ValueError:
            rel_files.append(str(latest[1]))

    files_info: dict[str, dict[str, int]] = {}
    for rel in rel_files:
        fp = Path(rel) if Path(rel).is_absolute() else (root / rel)
        if fp.is_file():
            try:
                st = fp.stat()
                files_info[rel] = {"size": int(st.st_size), "mtime_ns": int(st.st_mtime_ns)}
            except OSError:
                continue

    dirs_info: dict[str, dict[str, int]] = {}
    for rel_dir in ("Data/Uniques", "Data/Bases", "Data/Skills"):
        dp = root / rel_dir
        if not dp.is_dir():
            continue
        count = 0
        max_mtime = 0
        for lua_file in dp.glob("*.lua"):
            try:
                st = lua_file.stat()
            except OSError:
                continue
            count += 1
            if st.st_mtime_ns > max_mtime:
                max_mtime = int(st.st_mtime_ns)
        dirs_info[rel_dir] = {"count": count, "max_mtime_ns": max_mtime}

    pob_version = get_pob_version_string(root)
    core_payload = {
        "pob_dir": str(root),
        "pob_version": pob_version,
        "tree_version": tree_ver,
        "files": files_info,
        "dirs": dirs_info,
    }
    digest = hashlib.sha256(
        json.dumps(core_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:24]
    return {
        **core_payload,
        "signature": digest,
    }


def load_pob_meta(compiled_dir: str | Path) -> dict[str, Any] | None:
    """Load saved PoB2 compile metadata JSON, or None when missing/invalid."""
    meta_path = Path(compiled_dir) / POB_META_FILENAME
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def save_pob_meta(compiled_dir: str | Path, meta: dict[str, Any]) -> None:
    """Atomically write pob_meta.json inside *compiled_dir*."""
    target = Path(compiled_dir) / POB_META_FILENAME
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp_path, target)


def check_compiled_staleness(
    pob_dir: str | Path,
    compiled_dir: str | Path,
) -> tuple[bool, str, dict[str, Any]]:
    """Compare local PoB2 fingerprint against compiled JSONs in *compiled_dir*."""
    cdir = Path(compiled_dir)
    current_fp = compute_pob_fingerprint(pob_dir)

    missing = [name for name in REQUIRED_COMPILED_FILES if not (cdir / name).is_file()]
    if missing:
        return (True, f"missing_compiled_files: {', '.join(missing[:3])}", current_fp)

    saved_meta = load_pob_meta(cdir)
    if saved_meta is None:
        source_mtimes = [info["mtime_ns"] for info in current_fp["files"].values()]
        source_mtimes.extend(info["max_mtime_ns"] for info in current_fp["dirs"].values() if info["max_mtime_ns"] > 0)
        compiled_mtimes: list[int] = []
        for name in REQUIRED_COMPILED_FILES:
            try:
                compiled_mtimes.append(int((cdir / name).stat().st_mtime_ns))
            except OSError:
                pass
        tree_ver_matches = False
        try:
            tree_raw = json.loads((cdir / "tree_1_0.json").read_text(encoding="utf-8"))
            tree_ver_matches = str(tree_raw.get("version") or "") == str(current_fp["tree_version"])
        except (OSError, ValueError):
            tree_ver_matches = False
        if source_mtimes and compiled_mtimes and min(compiled_mtimes) >= max(source_mtimes) and tree_ver_matches:
            return (False, "seed_meta_needed", current_fp)
        return (True, "missing_pob_meta", current_fp)

    old_pob_ver = saved_meta.get("pob_version")
    if old_pob_ver != current_fp["pob_version"]:
        return (True, f"pob_version_changed: {old_pob_ver} -> {current_fp['pob_version']}", current_fp)

    old_tree_ver = saved_meta.get("tree_version")
    if old_tree_ver != current_fp["tree_version"]:
        return (True, f"tree_version_changed: {old_tree_ver} -> {current_fp['tree_version']}", current_fp)

    if saved_meta.get("signature") != current_fp["signature"]:
        return (True, "pob_files_modified", current_fp)

    return (False, "up_to_date", current_fp)
