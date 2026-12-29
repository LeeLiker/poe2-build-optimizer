"""Accessory audit: jewels, flasks, and charms analysis for Path of Exile builds."""

from __future__ import annotations

import math
from typing import Any


def audit_jewels_flasks_charms(
    parsed_build: dict[str, Any],
    tree_data: dict[str, Any],
    engine: Any = None,
) -> dict[str, Any]:
    """Audit jewels, flasks, and charms in a parsed PoB build."""

    # ── 1. CI Detection ──────────────────────────────────────────────
    stats: dict[str, float] = parsed_build.get("player_stats") or {}
    nodes: dict[str, dict] = tree_data.get("nodes") or {}
    allocated: set[int] = {
        int(x) for x in ((parsed_build.get("tree") or {}).get("allocated_nodes") or [])
    }

    has_ci: bool = (
        float(stats.get("Life") or 0) <= 10
        and float(stats.get("EnergyShield") or 0) > 500
    ) or any(
        "chaos inoculation"
        in str((nodes.get(str(nid)) or {}).get("name") or "").lower()
        for nid in allocated
    )

    # ── 2. Jewels & Sockets ──────────────────────────────────────────
    socketed_map: dict[str, int] = (parsed_build.get("tree") or {}).get(
        "socketed_jewels"
    ) or {}
    raw_all_items = parsed_build.get("all_items") or {}
    items_by_id: dict[int, dict] = {}
    if isinstance(raw_all_items, dict):
        for k, it in raw_all_items.items():
            if isinstance(it, dict):
                try:
                    items_by_id[int(it.get("id", k))] = it
                except (ValueError, TypeError):
                    continue
    else:
        for it in raw_all_items:
            if isinstance(it, dict) and it.get("id") is not None:
                items_by_id[int(it["id"])] = it
    equipped: dict[str, dict] = parsed_build.get("equipped_items") or {}

    # Collect all socket node ids: allocated sockets + any in socketed_map
    socket_nids: set[int] = set()
    for nid in allocated:
        nd = nodes.get(str(nid)) or {}
        if nd.get("is_jewel_socket"):
            socket_nids.add(nid)
    for key in socketed_map:
        try:
            socket_nids.add(int(key))
        except (ValueError, TypeError):
            pass

    # Radius detection helper
    def _detect_radius(item: dict) -> int:
        """Detect jewel radius from mod lines, base_type, and name."""
        text_parts: list[str] = []
        text_parts.append(str(item.get("base_type") or ""))
        text_parts.append(str(item.get("name") or ""))
        for mod_list_key in ("implicits", "explicits"):
            mods = item.get(mod_list_key) or []
            if isinstance(mods, list):
                for m in mods:
                    text_parts.append(str(m))
            elif isinstance(mods, str):
                text_parts.append(mods)
        blob = " ".join(text_parts).lower()

        if "very large radius" in blob:
            return 1800
        if "large radius" in blob:
            return 1500
        if "medium radius" in blob:
            return 1200
        if "small radius" in blob:
            return 800
        if "in radius" in blob or "time-lost" in blob or "controlled metamorphosis" in blob or "against the darkness" in blob or "from nothing" in blob or "heroic tragedy" in blob or "undying hate" in blob:
            return 1200
        return 0

    jewels: list[dict[str, Any]] = []
    empty_sockets: list[dict[str, Any]] = []
    resolved_sockets: list[tuple[int, dict[str, Any]]] = []

    for nid in sorted(socket_nids):
        # Resolve jewel item
        jewel_item: dict | None = None
        if str(nid) in socketed_map:
            try:
                item_id = int(socketed_map[str(nid)])
                jewel_item = items_by_id.get(item_id)
            except (ValueError, TypeError):
                pass
        if jewel_item is None:
            jewel_item = equipped.get(f"Jewel {nid}")

        if jewel_item is None:
            empty_sockets.append({"node_id": nid, "name": "Empty Jewel Socket"})
            continue
        resolved_sockets.append((nid, jewel_item))

    # Batch PoB2 jewel removal evaluation (one IPC round-trip instead of N)
    jewel_eval_map: dict[str, dict[str, Any]] = {}
    if (
        resolved_sockets
        and engine is not None
        and getattr(engine, "available", False)
        and parsed_build.get("raw_xml")
    ):
        try:
            raw_xml = parsed_build["raw_xml"]
            batch_items = [
                {
                    "key": str(nid),
                    "slot": f"Jewel {nid}",
                    "raw": "Rarity: NORMAL\nRuby\nImplicits: 0\n",
                }
                for nid, _ in resolved_sockets
            ]
            batch_res = engine.eval_items(raw_xml, batch_items)
            if isinstance(batch_res, dict):
                if isinstance(batch_res.get("results"), dict):
                    jewel_eval_map = batch_res["results"]
                elif "dps_pct" in batch_res or "ehp_pct" in batch_res:
                    # Legacy flat mock compatibility
                    for nid, _ in resolved_sockets:
                        jewel_eval_map[str(nid)] = batch_res
        except Exception:
            jewel_eval_map = {}

    for nid, jewel_item in resolved_sockets:
        radius: int = _detect_radius(jewel_item)

        # Find affected notables for radius jewels
        affected_notables: list[str] = []
        if radius > 0:
            socket_node = nodes.get(str(nid)) or {}
            x1 = socket_node.get("x")
            y1 = socket_node.get("y")
            if x1 is not None and y1 is not None:
                x1f = float(x1)
                y1f = float(y1)
                nearby: list[tuple[str, float]] = []
                for nid2 in allocated:
                    if nid2 == nid:
                        continue
                    nd2 = nodes.get(str(nid2)) or {}
                    if not nd2.get("is_notable"):
                        continue
                    x2 = nd2.get("x")
                    y2 = nd2.get("y")
                    if x2 is None or y2 is None:
                        continue
                    dist = math.hypot(float(x2) - x1f, float(y2) - y1f)
                    if dist <= radius:
                        name = str(nd2.get("name") or "")
                        nearby.append((name, dist))
                nearby.sort(key=lambda t: t[0])
                affected_notables = [name for name, _ in nearby]

        dps_pct: float = 0.0
        ehp_pct: float = 0.0
        dps_delta: float = 0.0
        ehp_delta: float = 0.0
        pob_verified: bool = False

        ev_entry = jewel_eval_map.get(str(nid))
        if isinstance(ev_entry, dict) and not ev_entry.get("error"):
            removal_dps_pct = float(ev_entry.get("dps_pct") or 0.0)
            removal_ehp_pct = float(ev_entry.get("ehp_pct") or 0.0)
            dps_pct = round(-removal_dps_pct, 2)
            ehp_pct = round(-removal_ehp_pct, 2)
            dps_delta = round(-float(ev_entry.get("dps_delta") or 0.0), 1)
            ehp_delta = round(-float(ev_entry.get("ehp_delta") or 0.0), 1)
            pob_verified = True

        jewels.append(
            {
                "node_id": nid,
                "slot": f"Jewel {nid}",
                "name": jewel_item.get("name", ""),
                "base_type": jewel_item.get("base_type", ""),
                "rarity": jewel_item.get("rarity", ""),
                "implicits": jewel_item.get("implicits", []),
                "explicits": jewel_item.get("explicits", []),
                "corrupted": jewel_item.get("corrupted", False),
                "radius": radius,
                "affected_notables": affected_notables,
                "dps_pct": dps_pct,
                "ehp_pct": ehp_pct,
                "dps_delta": dps_delta,
                "ehp_delta": ehp_delta,
                "pob_verified": pob_verified,
            }
        )

    # ── 3. Flasks ────────────────────────────────────────────────────
    flasks: list[dict[str, Any]] = []
    for slot in ("Flask 1", "Flask 2"):
        it = equipped.get(slot)
        if it is None:
            flasks.append(
                {
                    "slot": slot,
                    "equipped": False,
                    "name": "Empty",
                    "base_type": "",
                    "rarity": "",
                    "quality": 0,
                    "mods": [],
                    "status": "missing",
                    "issues": [f"{slot} is empty."],
                }
            )
        else:
            quality: int = int(it.get("quality") or 0)
            issues: list[str] = []
            if quality < 20:
                issues.append(f"Quality is {quality}% (can craft to 20%)")
            base_type = str(it.get("base_type") or "")
            if "life flask" in base_type.lower() and has_ci:
                issues.append("Life Flask has no effect with Chaos Inoculation")
            flasks.append(
                {
                    "slot": slot,
                    "equipped": True,
                    "name": it.get("name", ""),
                    "base_type": base_type,
                    "rarity": it.get("rarity", ""),
                    "quality": quality,
                    "mods": it.get("implicits", []) + it.get("explicits", []),
                    "status": "warn" if issues else "good",
                    "issues": issues,
                }
            )

    # ── 4. Charms ────────────────────────────────────────────────────
    protection_keyword_map: dict[str, tuple[str, ...]] = {
        "freeze": ("thawing", "frozen", "freeze"),
        "stun": ("stone", "stun"),
        "shock": ("topaz", "grounding", "shock"),
        "ignite": ("dousing", "ruby", "ignite", "burn"),
        "bleed": ("staunching", "bleed"),
        "poison": ("antidote", "poison"),
        "chaos": ("amethyst", "chaos"),
        "slow": ("silver", "slow", "hinder", "maim"),
    }

    charms: list[dict[str, Any]] = []
    all_detected_protections: set[str] = set()

    for slot in ("Charm 1", "Charm 2", "Charm 3"):
        it = equipped.get(slot)
        if it is None:
            charms.append(
                {
                    "slot": slot,
                    "equipped": False,
                    "name": "Empty",
                    "base_type": "",
                    "rarity": "",
                    "protections": [],
                    "status": "missing",
                    "issues": [f"{slot} is empty."],
                }
            )
        else:
            base_type = str(it.get("base_type") or "")
            name = str(it.get("name") or "")
            implicits = it.get("implicits") or []
            explicits = it.get("explicits") or []
            if isinstance(implicits, list):
                implicit_strs = [str(m) for m in implicits]
            else:
                implicit_strs = [str(implicits)]
            if isinstance(explicits, list):
                explicit_strs = [str(m) for m in explicits]
            else:
                explicit_strs = [str(explicits)]

            search_blob = " ".join(
                [base_type, name] + implicit_strs + explicit_strs
            ).lower()

            protections: list[str] = []
            for protection_name, keywords in protection_keyword_map.items():
                if any(kw in search_blob for kw in keywords):
                    protections.append(protection_name)
                    all_detected_protections.add(protection_name)

            charms.append(
                {
                    "slot": slot,
                    "equipped": True,
                    "name": name,
                    "base_type": base_type,
                    "rarity": it.get("rarity", ""),
                    "protections": protections,
                    "status": "good",
                    "issues": [],
                }
            )

    covered: list[str] = sorted(all_detected_protections)
    missing_essential: list[str] = [
        p for p in ("freeze", "stun") if p not in covered
    ]
    prot_counts: dict[str, int] = {}
    for ch in charms:
        for pr in ch.get("protections") or []:
            prot_counts[pr] = prot_counts.get(pr, 0) + 1
    duplicate_protections: list[str] = sorted(p for p, cnt in prot_counts.items() if cnt >= 2)

    # ── 5. Warnings & Return ─────────────────────────────────────────
    warnings: list[str] = []

    # Empty sockets
    if empty_sockets:
        warnings.append(
            f"{len(empty_sockets)} empty jewel socket(s) found."
        )

    # Flask issues
    for flask_info in flasks:
        for issue in flask_info.get("issues", []):
            warnings.append(issue)

    # Empty charms
    for charm_info in charms:
        if charm_info.get("status") == "missing":
            for issue in charm_info.get("issues", []):
                warnings.append(issue)

    # Missing essential charm protections
    for p in missing_essential:
        warnings.append(f"Missing {p} charm protection.")

    # Duplicate charm protections (e.g., 2x Stone Charm)
    for p in duplicate_protections:
        warnings.append(
            f"Duplicate {p} charm equipped — consider swapping one for Freeze, Bleed, or Chaos protection."
        )

    return {
        "jewels": jewels,
        "empty_sockets": empty_sockets,
        "flasks": flasks,
        "charms": charms,
        "summary": {
            "total_jewels": len(jewels),
            "empty_socket_count": len(empty_sockets),
            "covered_charm_protections": covered,
            "missing_charm_protections": missing_essential,
            "duplicate_charm_protections": duplicate_protections,
            "warnings": warnings,
        },
    }
