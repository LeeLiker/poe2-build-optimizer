"""Compile full PoB2 in-game passive tree visuals (sprites, frames, arcs, classes)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

from backend.pob_data.compiler import (
    DEFAULT_POB_DIR,
    _as_list,
    _at,
    detect_latest_tree_source,
    detect_webp_tree_assets_dir,
)
from backend.pob_data.lua_parser import parse_lua_table

DEFAULT_TREE_VISUALS_PATH = "data/compiled/tree_visuals_1_0.json"


def _node_kind(nd: dict[str, Any]) -> str:
    if nd.get("classesStart"):
        return "class_start"
    if nd.get("isAscendancyStart"):
        return "asc_start"
    if nd.get("isKeystone"):
        return "keystone"
    if nd.get("isNotable"):
        return "notable"
    if nd.get("isJewelSocket"):
        return "socket"
    return "small"


def _clean_bg(bg: Any) -> dict[str, Any] | None:
    if not isinstance(bg, dict) or not bg.get("image"):
        return None
    out: dict[str, Any] = {
        "image": str(bg["image"]),
        "x": round(float(bg.get("x", 0.0) or 0.0), 2),
        "y": round(float(bg.get("y", 0.0) or 0.0), 2),
        "width": float(bg.get("width", 1500) or 1500),
        "height": float(bg.get("height", 1500) or 1500),
    }
    if isinstance(bg.get("bg"), dict):
        out["bg"] = {
            "width": float(bg["bg"].get("width", 2000) or 2000),
            "height": float(bg["bg"].get("height", 2000) or 2000),
        }
    if isinstance(bg.get("active"), dict):
        out["active"] = {
            "width": float(bg["active"].get("width", 2000) or 2000),
            "height": float(bg["active"].get("height", 2000) or 2000),
        }
    return out


def compile_tree_visuals(
    pob_dir: str | Path = DEFAULT_POB_DIR,
    out_path: str | Path = DEFAULT_TREE_VISUALS_PATH,
) -> dict[str, Any]:
    """Parse newest TreeData/<ver>/tree.lua into a compact canvas-ready JSON payload."""
    pob_path = Path(pob_dir)
    latest = detect_latest_tree_source(pob_path)
    if latest is None:
        raise FileNotFoundError(f"PoB2 tree.lua not found under {pob_path / 'TreeData'}")
    latest_ver, tree_lua_path = latest
    if tree_lua_path.suffix.lower() != ".lua":
        candidate_lua = tree_lua_path.parent / "tree.lua"
        if not candidate_lua.is_file():
            raise FileNotFoundError(f"PoB2 tree.lua not found at {candidate_lua}")
        tree_lua_path = candidate_lua

    raw_tree = parse_lua_table(tree_lua_path.read_text(encoding="utf-8", errors="replace"))
    raw_sprites = raw_tree.get("spriteCoords") if isinstance(raw_tree.get("spriteCoords"), dict) else {}
    class_bg_fallback: dict[str, str] = {}
    asc_bg_fallback: dict[str, str] = {}
    if not raw_sprites:
        webp_dir = detect_webp_tree_assets_dir(pob_path)
        fallback_lua = (webp_dir / "tree.lua") if webp_dir is not None else None
        if fallback_lua is not None and fallback_lua.is_file():
            fb_tree = parse_lua_table(fallback_lua.read_text(encoding="utf-8", errors="replace"))
            fb_sprites = fb_tree.get("spriteCoords")
            if isinstance(fb_sprites, dict):
                raw_sprites = fb_sprites
            for fb_cls in _as_list(fb_tree.get("classes") or []):
                if not isinstance(fb_cls, dict):
                    continue
                fb_cname = str(fb_cls.get("name") or "").strip().lower()
                fb_cbg = fb_cls.get("background")
                if fb_cname and isinstance(fb_cbg, dict) and fb_cbg.get("image"):
                    class_bg_fallback[fb_cname] = str(fb_cbg["image"])
                for fb_asc in _as_list(fb_cls.get("ascendancies") or []):
                    if not isinstance(fb_asc, dict):
                        continue
                    fb_aname = str(fb_asc.get("name") or "").strip().lower()
                    fb_abg = fb_asc.get("background")
                    if fb_aname and isinstance(fb_abg, dict) and fb_abg.get("image"):
                        asc_bg_fallback[fb_aname] = str(fb_abg["image"])

    # Build sprite lookup helpers for normalizing .dds -> .png node icon paths
    skills_sheet = raw_sprites.get("skills.webp") if isinstance(raw_sprites.get("skills.webp"), dict) else {}
    skills_keys_exact = set(str(k) for k in skills_sheet.keys())
    skills_keys_lower = {str(k).lower(): str(k) for k in skills_sheet.keys()}

    def _normalize_icon_path(icon: str) -> str:
        if not icon or icon in skills_keys_exact:
            return icon
        cand = (icon[:-4] + ".png") if icon.lower().endswith(".dds") else icon
        if cand in skills_keys_exact:
            return cand
        return skills_keys_lower.get(cand.lower(), icon)

    constants = raw_tree.get("constants") if isinstance(raw_tree.get("constants"), dict) else {}
    raw_orbit_radii = _as_list(constants.get("orbitRadii") or [])
    orbit_radii = [round(float(r or 0.0), 2) for r in raw_orbit_radii]
    orbit_angles = constants.get("orbitAnglesByOrbit") or []

    groups_raw = raw_tree.get("groups") if isinstance(raw_tree.get("groups"), dict) else {}
    raw_nodes = raw_tree.get("nodes") if isinstance(raw_tree.get("nodes"), dict) else {}

    used_groups: set[str] = set()
    node_meta: dict[int, dict[str, Any]] = {}
    raw_edges: list[tuple[int, int, int]] = []
    class_starts: dict[str, int] = {}

    for raw_key, nd in raw_nodes.items():
        if raw_key == "root" or not isinstance(nd, dict):
            continue
        try:
            nid = int(raw_key)
        except (TypeError, ValueError):
            continue

        gid = nd.get("group")
        grp = None
        if isinstance(groups_raw, dict) and gid is not None:
            grp = groups_raw.get(gid)
            if grp is None:
                grp = groups_raw.get(str(gid))
        gx = float(grp.get("x", 0.0)) if isinstance(grp, dict) else 0.0
        gy = float(grp.get("y", 0.0)) if isinstance(grp, dict) else 0.0
        if gid is not None and isinstance(grp, dict):
            used_groups.add(str(gid))

        orbit = int(nd.get("orbit", 0) or 0)
        orbit_idx = int(nd.get("orbitIndex", 0) or 0)
        radius = float(_at(raw_orbit_radii, orbit, 0.0) or 0.0)
        angle_table = _at(orbit_angles, orbit, [])
        angle = float(_at(angle_table, orbit_idx, 0.0) or 0.0)
        x = round(gx + radius * math.sin(angle), 2)
        y = round(gy - radius * math.cos(angle), 2)

        starts = [str(s) for s in _as_list(nd.get("classesStart")) if isinstance(s, str)]
        for cls_name in starts:
            class_starts[cls_name] = nid

        asc = nd.get("ascendancyName")
        asc_str = str(asc) if isinstance(asc, str) and asc.strip() else None

        ov = nd.get("nodeOverlay")
        overlay_dict: dict[str, str] | None = None
        if isinstance(ov, dict) and any(k in ov for k in ("alloc", "path", "unalloc")):
            overlay_dict = {k: str(v) for k, v in ov.items() if isinstance(v, str)}

        stats = [str(s) for s in _as_list(nd.get("stats")) if isinstance(s, str) and s.strip()]
        node_meta[nid] = {
            "id": nid,
            "name": str(nd.get("name") or ""),
            "x": x,
            "y": y,
            "g": str(gid) if gid is not None else "",
            "o": orbit,
            "kind": _node_kind(nd),
            "icon": _normalize_icon_path(str(nd.get("icon") or "")),
            "overlay": overlay_dict,
            "asc": asc_str,
            "stats": stats,
        }

        conns = nd.get("connections")
        if conns:
            for c in _as_list(conns):
                if isinstance(c, dict):
                    cid = c.get("id")
                    c_orbit = int(c.get("orbit", 0) or 0)
                else:
                    cid = c
                    c_orbit = 0
                try:
                    target = int(cid)
                except (TypeError, ValueError):
                    continue
                if target != nid:
                    raw_edges.append((nid, target, c_orbit))

    # Deduplicate edges while preserving orbit metadata when present.
    edge_map: dict[tuple[int, int], int] = {}
    for a, b, c_orbit in raw_edges:
        if a not in node_meta or b not in node_meta:
            continue
        key = (min(a, b), max(a, b))
        # Flip orbit sign if endpoints swapped so PoB2 arc perpendicular points the same side.
        eff_orbit = -c_orbit if (c_orbit != 0 and a > b) else c_orbit
        if key not in edge_map or (edge_map[key] == 0 and eff_orbit != 0):
            edge_map[key] = eff_orbit

    edges_out: list[list[Any]] = []
    for (u, v), c_orbit in sorted(edge_map.items()):
        asc_name = node_meta[u]["asc"] or node_meta[v]["asc"]
        edges_out.append([u, v, c_orbit, asc_name])

    groups_out: dict[str, list[float]] = {}
    for gid_str in used_groups:
        grp = groups_raw.get(gid_str)
        if grp is None:
            try:
                grp = groups_raw.get(int(gid_str))
            except ValueError:
                grp = None
        if isinstance(grp, dict):
            groups_out[gid_str] = [
                round(float(grp.get("x", 0.0) or 0.0), 2),
                round(float(grp.get("y", 0.0) or 0.0), 2),
            ]

    classes_out: list[dict[str, Any]] = []
    for cls in _as_list(raw_tree.get("classes") or []):
        if not isinstance(cls, dict) or not cls.get("name"):
            continue
        cls_name = str(cls["name"])
        sheet_coords = raw_sprites.get(f"background-{cls_name.lower()}.webp")
        sheet_keys = set(sheet_coords.keys()) if isinstance(sheet_coords, dict) else set()
        cls_bg = _clean_bg(cls.get("background"))
        if cls_bg and cls_bg.get("image") not in sheet_keys:
            fb_img = class_bg_fallback.get(cls_name.lower())
            if fb_img:
                cls_bg["image"] = fb_img
        asc_list: list[dict[str, Any]] = []
        for asc in _as_list(cls.get("ascendancies") or []):
            if not isinstance(asc, dict) or not asc.get("name"):
                continue
            asc_name = str(asc["name"])
            asc_bg = _clean_bg(asc.get("background"))
            if asc_bg and asc_bg.get("image") not in sheet_keys:
                fb_img = asc_bg_fallback.get(asc_name.lower())
                if fb_img:
                    asc_bg["image"] = fb_img
            asc_list.append({
                "name": asc_name,
                "id": str(asc.get("id") or asc_name),
                "background": asc_bg,
            })
        classes_out.append({
            "name": cls_name,
            "integer_id": int(cls.get("integerId", 0) or 0),
            "start_node_id": class_starts.get(cls_name),
            "background": cls_bg,
            "ascendancies": asc_list,
        })

    # Compact spriteCoords (only sheets needed for rendering to keep JSON snappy).
    sprite_coords: dict[str, dict[str, dict[str, int]]] = {}
    for fn, table in raw_sprites.items():
        if not isinstance(table, dict):
            continue
        if fn in ("frame.webp", "skills.webp", "group-background.webp") or fn.startswith("background-"):
            sprite_coords[str(fn)] = {
                str(k): {
                    "x": int(v.get("x", 0)),
                    "y": int(v.get("y", 0)),
                    "w": int(v.get("w", 0)),
                    "h": int(v.get("h", 0)),
                }
                for k, v in table.items()
                if isinstance(v, dict)
            }

    payload: dict[str, Any] = {
        "version": latest_ver,
        "bounds": {
            "min_x": round(float(raw_tree.get("min_x", -15000) or -15000), 1),
            "max_x": round(float(raw_tree.get("max_x", 15000) or 15000), 1),
            "min_y": round(float(raw_tree.get("min_y", -15000) or -15000), 1),
            "max_y": round(float(raw_tree.get("max_y", 15000) or 15000), 1),
        },
        "orbit_radii": orbit_radii,
        "node_overlay": raw_tree.get("nodeOverlay") or {},
        "sprite_coords": sprite_coords,
        "classes": classes_out,
        "groups": groups_out,
        "nodes": [node_meta[k] for k in sorted(node_meta)],
        "edges": edges_out,
    }

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp_path, target)
    return payload


def load_tree_visuals(
    path: str | Path = DEFAULT_TREE_VISUALS_PATH,
    pob_dir: str | Path = DEFAULT_POB_DIR,
) -> dict[str, Any] | None:
    """Load precompiled tree visuals JSON, compiling on demand if tree.lua exists."""
    p = Path(path)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    latest = detect_latest_tree_source(pob_dir)
    if latest is not None and latest[1].suffix.lower() == ".lua":
        return compile_tree_visuals(pob_dir=pob_dir, out_path=p)
    return None
