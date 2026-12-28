"""Compile full PoB2 in-game passive tree visuals (sprites, frames, arcs, classes)."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

from backend.pob_data.compiler import DEFAULT_POB_DIR, _as_list, _at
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
    """Parse TreeData/1_0/tree.lua into a compact canvas-ready JSON payload."""
    pob_path = Path(pob_dir)
    tree_lua_path = pob_path / "TreeData" / "1_0" / "tree.lua"
    if not tree_lua_path.is_file():
        raise FileNotFoundError(f"PoB2 tree.lua not found at {tree_lua_path}")

    raw_tree = parse_lua_table(tree_lua_path.read_text(encoding="utf-8", errors="replace"))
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
            "icon": str(nd.get("icon") or ""),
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
        asc_list: list[dict[str, Any]] = []
        for asc in _as_list(cls.get("ascendancies") or []):
            if not isinstance(asc, dict) or not asc.get("name"):
                continue
            asc_list.append({
                "name": str(asc["name"]),
                "id": str(asc.get("id") or asc["name"]),
                "background": _clean_bg(asc.get("background")),
            })
        classes_out.append({
            "name": cls_name,
            "integer_id": int(cls.get("integerId", 0) or 0),
            "start_node_id": class_starts.get(cls_name),
            "background": _clean_bg(cls.get("background")),
            "ascendancies": asc_list,
        })

    # Compact spriteCoords (only sheets needed for rendering to keep JSON snappy).
    raw_sprites = raw_tree.get("spriteCoords") if isinstance(raw_tree.get("spriteCoords"), dict) else {}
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
        "version": "1_0",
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
    tree_lua = Path(pob_dir) / "TreeData" / "1_0" / "tree.lua"
    if tree_lua.is_file():
        return compile_tree_visuals(pob_dir=pob_dir, out_path=p)
    return None
