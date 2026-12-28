"""Build comparison engine for Path of Exile 2 build optimizer."""

from __future__ import annotations

from typing import Any

from backend.pob_parser import parse_build

STAT_KEYS: list[str] = [
    "dps", "ehp", "es", "life",
    "fire_res", "cold_res", "lightning_res", "chaos_res",
    "str", "dex", "int", "spirit",
    "max_hit_phys", "max_hit_ele",
]

STAT_ALIASES: dict[str, list[str]] = {
    "dps": ["FullDPS", "CombinedDPS", "TotalDPS", "AverageDamage"],
    "ehp": ["TotalEHP"],
    "es": ["EnergyShield"],
    "life": ["Life"],
    "fire_res": ["FireResist"],
    "cold_res": ["ColdResist"],
    "lightning_res": ["LightningResist"],
    "chaos_res": ["ChaosResist"],
    "str": ["Str"],
    "dex": ["Dex"],
    "int": ["Int"],
    "spirit": ["Spirit"],
    "max_hit_phys": ["PhysicalMaximumHitTaken"],
    "max_hit_ele": [],
}

ELE_HIT_KEYS: list[str] = [
    "FireMaximumHitTaken",
    "ColdMaximumHitTaken",
    "LightningMaximumHitTaken",
]

SLOT_ORDER: list[str] = [
    "Weapon 1", "Weapon 2", "Helmet", "Body Armour",
    "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt",
]


def _safe_float(value: Any) -> float:
    """Convert *value* to float, returning 0.0 on failure."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _extract_stats(
    parsed: dict[str, Any],
    engine: Any | None,
) -> tuple[dict[str, float], bool]:
    """Extract stat values from a parsed build.

    Returns ``(stats_dict, pob_verified)``.
    """
    if (
        engine is not None
        and getattr(engine, "available", False)
        and parsed.get("raw_xml")
    ):
        resp = engine.evaluate(str(parsed["raw_xml"]), {})
        if (
            isinstance(resp, dict)
            and resp.get("ok")
            and isinstance(resp.get("baseline"), dict)
        ):
            baseline: dict[str, Any] = resp["baseline"]
            stats: dict[str, float] = {
                key: _safe_float(baseline.get(key)) for key in STAT_KEYS
            }
            return stats, True

    # Fallback: use player_stats from the parser.
    player_stats: dict[str, Any] = parsed.get("player_stats") or {}
    stats = {}
    for key in STAT_KEYS:
        if key == "max_hit_ele":
            candidates = [
                _safe_float(player_stats.get(alias))
                for alias in ELE_HIT_KEYS
            ]
            non_zero = [v for v in candidates if v > 0]
            stats[key] = min(non_zero) if non_zero else 0.0
        else:
            aliases = STAT_ALIASES.get(key, [])
            val = 0.0
            for alias in aliases:
                val = _safe_float(player_stats.get(alias))
                if val != 0.0:
                    break
            stats[key] = val

    return stats, False


def _node_info(nid: int, nodes_map: dict[str, Any]) -> dict[str, Any]:
    """Build a summary dict for a single tree node."""
    n: dict[str, Any] = nodes_map.get(str(nid)) or nodes_map.get(nid) or {}
    if n.get("is_keystone") or n.get("isKeystone"):
        kind = "keystone"
    elif n.get("is_notable") or n.get("isNotable"):
        kind = "notable"
    else:
        kind = "small"
    return {
        "id": nid,
        "name": str(n.get("name") or f"Node {nid}"),
        "kind": kind,
        "stats": list(n.get("stats") or []),
    }


def _notable_sort_key(info: dict[str, Any]) -> tuple[int, str]:
    """Sort keystones first, then alphabetically by name."""
    kind_order = 0 if info["kind"] == "keystone" else 1
    return (kind_order, info["name"])


def _collect_mods(item: dict[str, Any] | None) -> set[str]:
    """Collect normalised explicit + implicit mod strings from an item."""
    if not item:
        return set()
    mods: set[str] = set()
    for mod_list_key in ("explicit_mods", "implicit_mods", "enchant_mods"):
        for mod in item.get(mod_list_key) or []:
            mods.add(str(mod).strip().lower())
    return mods


def _compare_builds(
    build_a_input: str,
    build_b_input: str,
    tree_data: dict[str, Any] | None = None,
    engine: Any | None = None,
) -> dict[str, Any]:
    """Compare two PoE2 builds and return a structured diff.

    Raises ``ValueError`` for invalid build inputs (propagated from parser).
    """
    parsed_a = parse_build(build_a_input)
    parsed_b = parse_build(build_b_input)

    # ── Metadata ────────────────────────────────────────────────────────
    def _meta(parsed: dict[str, Any]) -> dict[str, Any]:
        return {
            "class_name": parsed["class_name"],
            "ascendancy": parsed["ascendancy"],
            "level": int(parsed.get("level") or 0),
            "main_skill": parsed["skills"]["main_skill"] or "",
            "allocated_count": len(parsed["tree"]["allocated_nodes"]),
        }

    meta_a = _meta(parsed_a)
    meta_b = _meta(parsed_b)

    # ── Stats ───────────────────────────────────────────────────────────
    stats_a, ver_a = _extract_stats(parsed_a, engine)
    stats_b, ver_b = _extract_stats(parsed_b, engine)
    pob_verified = bool(ver_a and ver_b)

    stats_diff: dict[str, Any] = {}
    for key in STAT_KEYS:
        va = stats_a.get(key, 0.0)
        vb = stats_b.get(key, 0.0)
        stats_diff[key] = {
            "a": round(va, 1),
            "b": round(vb, 1),
            "delta": round(vb - va, 1),
            "pct": round(((vb - va) / va) * 100.0, 2) if va > 0 else 0.0,
        }

    # ── Tree diff ───────────────────────────────────────────────────────
    set_a: set[int] = {
        int(n) for n in (parsed_a["tree"]["allocated_nodes"] or [])
    }
    set_b: set[int] = {
        int(n) for n in (parsed_b["tree"]["allocated_nodes"] or [])
    }

    shared_nodes = sorted(set_a & set_b)
    only_a_nodes = sorted(set_a - set_b)
    only_b_nodes = sorted(set_b - set_a)

    nodes_map: dict[str, Any] = (tree_data or {}).get("nodes") or {}

    only_a_notables = sorted(
        [_node_info(nid, nodes_map) for nid in only_a_nodes],
        key=_notable_sort_key,
    )
    only_a_notables = [
        n for n in only_a_notables if n["kind"] in ("notable", "keystone")
    ]

    only_b_notables = sorted(
        [_node_info(nid, nodes_map) for nid in only_b_nodes],
        key=_notable_sort_key,
    )
    only_b_notables = [
        n for n in only_b_notables if n["kind"] in ("notable", "keystone")
    ]

    # ── Gear diff ───────────────────────────────────────────────────────
    items_a: dict[str, Any] = parsed_a.get("equipped_items") or {}
    items_b: dict[str, Any] = parsed_b.get("equipped_items") or {}

    all_slots = list(dict.fromkeys(list(items_a.keys()) + list(items_b.keys())))
    ordered_slots: list[str] = [s for s in SLOT_ORDER if s in all_slots]
    remaining = sorted(s for s in all_slots if s not in SLOT_ORDER)
    ordered_slots.extend(remaining)

    gear_diff: list[dict[str, Any]] = []
    for slot in ordered_slots:
        item_a_raw: dict[str, Any] | None = items_a.get(slot)
        item_b_raw: dict[str, Any] | None = items_b.get(slot)

        mods_a = _collect_mods(item_a_raw)
        mods_b = _collect_mods(item_b_raw)

        added_mods = sorted(mods_b - mods_a)[:8]
        removed_mods = sorted(mods_a - mods_b)[:8]

        if item_a_raw is None and item_b_raw is not None:
            status = "added"
        elif item_a_raw is not None and item_b_raw is None:
            status = "removed"
        elif item_a_raw is not None and item_b_raw is not None:
            name_same = (
                str(item_a_raw.get("name", "")).strip().lower()
                == str(item_b_raw.get("name", "")).strip().lower()
            )
            base_same = (
                str(item_a_raw.get("base_type", "")).strip().lower()
                == str(item_b_raw.get("base_type", "")).strip().lower()
            )
            mods_same = mods_a == mods_b
            status = "unchanged" if (name_same and base_same and mods_same) else "changed"
        else:
            status = "unchanged"

        def _summary(item: dict[str, Any] | None) -> dict[str, str] | None:
            if item is None:
                return None
            return {
                "name": str(item.get("name", "")),
                "base_type": str(item.get("base_type", "")),
                "rarity": str(item.get("rarity", "")),
            }

        gear_diff.append({
            "slot": slot,
            "status": status,
            "item_a": _summary(item_a_raw),
            "item_b": _summary(item_b_raw),
            "added_mods": added_mods,
            "removed_mods": removed_mods,
        })

    # ── Skill diff ──────────────────────────────────────────────────────
    main_a: str = parsed_a["skills"]["main_skill"] or ""
    main_b: str = parsed_b["skills"]["main_skill"] or ""
    sup_a: list[str] = list(parsed_a["skills"]["main_supports"] or [])
    sup_b: list[str] = list(parsed_b["skills"]["main_supports"] or [])

    supports_added = [s for s in sup_b if s not in sup_a]
    supports_removed = [s for s in sup_a if s not in sup_b]
    supports_shared = [s for s in sup_a if s in sup_b]

    skill_diff: dict[str, Any] = {
        "main_skill_a": main_a,
        "main_skill_b": main_b,
        "main_skill_changed": main_a != main_b,
        "supports_a": sup_a,
        "supports_b": sup_b,
        "supports_added": supports_added,
        "supports_removed": supports_removed,
        "supports_shared": supports_shared,
    }

    # ── Final result ────────────────────────────────────────────────────
    return {
        "build_a_meta": meta_a,
        "build_b_meta": meta_b,
        "stats_diff": stats_diff,
        "tree_diff": {
            "shared_nodes": shared_nodes,
            "only_a_nodes": only_a_nodes,
            "only_b_nodes": only_b_nodes,
            "only_a_notables": only_a_notables,
            "only_b_notables": only_b_notables,
        },
        "gear_diff": gear_diff,
        "skill_diff": skill_diff,
        "pob_verified": pob_verified,
    }


# Public alias matching the required signature.
compare_builds = _compare_builds
