"""Passive tree, anoint, Rune/Soul Core, Catalyst & item upgrade recommender."""

from __future__ import annotations

from collections import deque
import statistics
from typing import Any

from backend.live_economy import EconomyIndex
from backend.optimizer.profile import analyze_build_profile, score_stat_lines

_PROTECTED_CHASE_UNIQUES = frozenset({
    "mageblood",
    "kalandra's touch",
    "headhunter",
    "temporalis",
    "original sin",
    "astramentis",
    "the last flame",
})

_MAIN_SLOTS = (
    "Weapon 1", "Weapon 2", "Helmet", "Body Armour",
    "Gloves", "Boots", "Belt", "Amulet", "Ring 1", "Ring 2",
)

_UNIQUE_CAT_TO_SLOTS: dict[str, tuple[str, ...]] = {
    "helmet": ("Helmet",),
    "body": ("Body Armour",),
    "gloves": ("Gloves",),
    "boots": ("Boots",),
    "belt": ("Belt",),
    "amulet": ("Amulet",),
    "ring": ("Ring 1", "Ring 2"),
    "shield": ("Weapon 2",),
    "buckler": ("Weapon 2",),
    "targe": ("Weapon 2",),
    "focus": ("Weapon 2",),
    "quiver": ("Weapon 2",),
    "wand": ("Weapon 1",),
    "staff": ("Weapon 1",),
    "quarterstaff": ("Weapon 1",),
    "bow": ("Weapon 1",),
    "crossbow": ("Weapon 1",),
    "sceptre": ("Weapon 1", "Weapon 2"),
    "spear": ("Weapon 1",),
    "mace": ("Weapon 1",),
    "sword": ("Weapon 1",),
    "axe": ("Weapon 1",),
    "dagger": ("Weapon 1",),
    "claw": ("Weapon 1",),
    "flail": ("Weapon 1",),
    "talisman": ("Weapon 1",),
    "trap": ("Weapon 1",),
    "traptool": ("Weapon 1",),
}

_WEAPON_CLASSES = (
    "wand", "staff", "bow", "crossbow", "sceptre", "spear",
    "mace", "sword", "axe", "dagger", "claw", "flail", "quarterstaff",
    "talisman", "trap",
)

_TWO_HAND_KEYWORDS: tuple[str, ...] = (
    "quarterstaff", "crossbow", "talisman", "trap", "bow",
    "greathammer", "greatclub", "longsword", "greatsword", "greataxe",
    "maul", "halberd", "two hand", "two-hand", "primordial blade",
    "tyrant blade", "khanda", "warstaff", "chiming staff",
)

_BREACH_CATALYSTS = (
    ("Reaver Catalyst", "Attack modifiers", ["15% increased Attack Damage"]),
    ("Sibilant Catalyst", "Caster modifiers", ["15% increased Spell Damage", "10% increased Cast Speed"]),
    ("Flesh Catalyst", "Life modifiers", ["+60 to maximum Life"]),
    ("Neural Catalyst", "Mana modifiers", ["+60 to maximum Mana", "12% increased Mana Regeneration Rate"]),
    ("Carapace Catalyst", "Defence modifiers", ["20% increased Armour, Evasion and Energy Shield"]),
    ("Adaptive Catalyst", "Attribute modifiers", ["+10 to all Attributes"]),
    ("Xoph's Catalyst", "Fire modifiers", ["12% increased Fire Damage", "+8% to Fire Resistance"]),
    ("Tul's Catalyst", "Cold modifiers", ["12% increased Cold Damage", "+8% to Cold Resistance"]),
    ("Esh's Catalyst", "Lightning modifiers", ["12% increased Lightning Damage", "+8% to Lightning Resistance"]),
    ("Chayula's Catalyst", "Chaos modifiers", ["12% increased Chaos Damage", "+8% to Chaos Resistance"]),
    ("Skittering Catalyst", "Speed modifiers", ["8% increased Cast Speed", "8% increased Attack Speed"]),
)

_SLOT_RARE_PRIORITIES = {
    "Weapon 1": {
        "spell_caster": ["+X to Level of all Spell / Element Skills", "Increased Cast Speed", "More/Increased Spell Damage", "Gain % as Extra Elemental Damage"],
        "attack": ["High Local Physical/Elemental DPS", "Increased Attack Speed", "Critical Hit Chance / Bonus", "+X to Level of Attack Skills"],
        "minion": ["+X to Level of all Minion Skills", "Increased Spirit", "Minions deal increased Damage"],
    },
    "Weapon 2": {
        "spell_caster": ["+X to Level of all Spell Skills", "High Maximum Energy Shield (Focus)", "Increased Spell Damage / Cast Speed", "Spirit / Resistances (Sceptre)"],
        "attack": ["Block Chance / Armour / Evasion", "Life / Elemental Resistances", "Attributes"],
        "minion": ["+X to Level of all Minion Skills", "+X to Spirit", "Allies deal increased Damage"],
    },
    "Amulet": {
        "default": ["+X to Level of all Spell/Projectile/Melee Skills", "+X to Spirit", "Anoint a top Notable via Liquid Emotions", "Life/ES & Elemental/Chaos Resistances"],
    },
    "Body Armour": {
        "default": ["High Base Defence (ES / Armour / Evasion)", "+X to Spirit", "Maximum Life", "Dual/Triple Elemental or Chaos Resistances"],
    },
    "Boots": {
        "default": ["30-35% increased Movement Speed", "Maximum Life / Energy Shield", "Elemental or Chaos Resistances"],
    },
    "Helmet": {
        "default": ["High Defence (ES / Armour / Evasion)", "+X to Level of Minion Skills (if minion)", "Maximum Life", "Elemental / Chaos Resistances"],
    },
    "Gloves": {
        "default": ["Attack/Cast Speed or +Level of Melee Skills", "Maximum Life / ES", "Resistances / Accuracy"],
    },
    "Belt": {
        "default": ["Charm Slots (2-3)", "Maximum Life / Strength", "Elemental / Chaos Resistances", "Flask Recovery / Charges"],
    },
    "Ring 1": {
        "default": ["Elemental & Chaos Resistances", "Maximum Life / ES / Mana", "Added Damage or Cast/Attack Speed", "Attributes"],
    },
    "Ring 2": {
        "default": ["Elemental & Chaos Resistances", "Maximum Life / ES / Mana", "Added Damage or Cast/Attack Speed", "Attributes"],
    },
}


def _detect_weapon_class(base_type: str) -> str | None:
    low = (base_type or "").lower()
    if "quarterstaff" in low:
        return "staff"
    for wc in _WEAPON_CLASSES:
        if wc in low:
            return wc
    if "focus" in low:
        return "focus"
    if "buckler" in low or "targe" in low or "shield" in low:
        return "shield"
    if "quiver" in low:
        return "quiver"
    if "greathammer" in low or "greatclub" in low or "maul" in low:
        return "mace"
    if "longsword" in low or "shortsword" in low or "blade" in low or "saber" in low:
        return "sword"
    return None


def _is_two_handed_equipped(w1_item: dict[str, Any] | None, compiled_data: dict[str, Any]) -> bool:
    if not w1_item:
        return False
    base = str(w1_item.get("base_type") or "").strip().lower()
    if not base:
        return False
    for b in compiled_data.get("bases") or ():
        if str(b.get("name") or "").strip().lower() == base:
            tags = {str(t).lower() for t in (b.get("tags") or ())}
            itype = str(b.get("item_type") or "").lower()
            if "two_hand_weapon" in tags or "twohand" in tags or "two hand" in itype:
                return True
            if "one_hand_weapon" in tags or "onehand" in tags or "one hand" in itype:
                return False
            break
    if "wand" in base or "sceptre" in base or "shortsword" in base or "dagger" in base or "claw" in base:
        return False
    return any(kw in base for kw in _TWO_HAND_KEYWORDS) or ("staff" in base)


def _matching_rune_slots(slot_name: str, base_type: str) -> set[str]:
    low_slot = slot_name.lower()
    if low_slot == "body armour":
        return {"body armour"}
    if low_slot == "helmet":
        return {"helmet"}
    if low_slot == "gloves":
        return {"gloves"}
    if low_slot == "boots":
        return {"boots"}
    if low_slot in ("amulet", "ring 1", "ring 2", "belt"):
        return {low_slot.split()[0], "jewellery"}

    wc = _detect_weapon_class(base_type)
    keys = {"weapon"}
    if wc == "wand":
        keys.update({"wand", "caster"})
    elif wc == "staff":
        keys.update({"staff", "caster", "two hand"})
    elif wc == "sceptre":
        keys.update({"sceptre", "caster"})
    elif wc == "focus":
        return {"focus", "caster"}
    elif wc == "shield":
        return {"shield", "armour"}
    elif wc == "quiver":
        return {"quiver"}
    elif wc:
        keys.update({wc, "martial weapon"})
    return keys


def _node_kind(nd: dict[str, Any]) -> str:
    if nd.get("is_keystone"):
        return "keystone"
    if nd.get("is_jewel_socket"):
        return "jewel_socket"
    if nd.get("is_notable"):
        return "notable"
    return "small"


def _within_budget(price_div: float | None, max_budget_div: float | None) -> bool:
    if max_budget_div is None:
        return True
    if price_div is None:
        return False
    return price_div <= max_budget_div


def _build_emotion_map(compiled_data: dict[str, Any]) -> dict[str, str]:
    """Map short emotion name (e.g. ``'Guilt'``) -> full Liquid Emotion name."""
    out: dict[str, str] = {}
    for entry in compiled_data.get("liquid_emotions") or ():
        if not isinstance(entry, dict):
            continue
        if entry.get("radius_jewel") or "Endgame" in str(entry.get("id") or ""):
            continue
        full_name = str(entry.get("name") or "").strip()
        if full_name:
            short = full_name.rsplit(" ", 1)[-1].strip().lower()
            out[short] = full_name
    return out


def _is_connected_without(
    drop_id: int,
    core_allocated: set[int],
    start_id: int,
    nodes: dict[str, dict[str, Any]],
) -> bool:
    remaining = core_allocated - {drop_id}
    if not remaining:
        return True
    if start_id not in remaining:
        return False
    visited = {start_id}
    queue = deque([start_id])
    while queue:
        cur = queue.popleft()
        nd = nodes.get(str(cur))
        if not nd:
            continue
        for nxt in nd.get("connections") or ():
            if nxt in remaining and nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return len(visited) == len(remaining)


def recommend_upgrades(
    parsed_build: dict[str, Any],
    compiled_data: dict[str, Any],
    economy: EconomyIndex | dict[str, Any] | None = None,
    mode: str = "balanced",
    max_budget_div: float | None = None,
    max_hops: int = 3,
) -> dict[str, Any]:
    """Generate passive, anoint, component, catalyst, and item upgrade recommendations."""
    econ = economy if isinstance(economy, EconomyIndex) else EconomyIndex(economy)
    profile = analyze_build_profile(parsed_build, compiled_data, mode=mode)
    weights = profile["stat_weights"]

    tree = compiled_data.get("tree") or {}
    nodes: dict[str, dict[str, Any]] = tree.get("nodes") or {}
    class_starts: dict[str, int] = tree.get("class_starts") or {}
    class_name = str(parsed_build.get("class_name") or "")
    ascendancy = str(parsed_build.get("ascendancy") or "")
    items: dict[str, dict[str, Any]] = parsed_build.get("equipped_items") or {}

    allocated_set = {
        int(nid)
        for nid in (parsed_build.get("tree") or {}).get("allocated_nodes") or ()
        if str(nid) in nodes
    }
    start_id = class_starts.get(class_name)
    if start_id is None:
        for nid in allocated_set:
            if nodes[str(nid)].get("classes_start"):
                start_id = nid
                break

    # Score allocated notables for realistic Jewel socket baseline.
    arch = profile["archetype"]
    alloc_notable_scores = [
        score_stat_lines(nodes[str(nid)].get("stats") or [], weights, archetype=arch)["total"]
        for nid in allocated_set
        if nodes[str(nid)].get("is_notable")
    ]
    jewel_baseline = (
        max(22.0, float(statistics.median(alloc_notable_scores)) * 0.95)
        if alloc_notable_scores
        else 25.0
    )

    def _is_empty_mastery(nd: dict[str, Any]) -> bool:
        return not (nd.get("stats") or []) and str(nd.get("name") or "").strip().lower().endswith("mastery")

    core_allocated = {nid for nid in allocated_set if not nodes[str(nid)].get("ascendancy") and not _is_empty_mastery(nodes[str(nid)])}
    # --- 1. Passive Tree Additions (Multi-source BFS up to max_hops, MAIN tree only) ---
    parent: dict[int, int | None] = {nid: None for nid in core_allocated}
    dist: dict[int, int] = {nid: 0 for nid in core_allocated}
    bfs = deque(sorted(core_allocated))
    while bfs:
        cur = bfs.popleft()
        d = dist[cur]
        if d >= max_hops:
            continue
        for nxt in nodes[str(cur)].get("connections") or ():
            snxt = str(nxt)
            if nxt in dist or snxt not in nodes:
                continue
            nd = nodes[snxt]
            # Never traverse ascendancy nodes, empty Mastery cluster-center icons, or other classes' start nodes.
            if nd.get("ascendancy") or _is_empty_mastery(nd):
                continue
            if nd.get("classes_start") and class_name not in nd["classes_start"]:
                continue
            dist[nxt] = d + 1
            parent[nxt] = cur
            bfs.append(nxt)

    def _reconstruct_path(target_id: int) -> list[int]:
        path: list[int] = []
        cur: int | None = target_id
        while cur is not None and cur not in allocated_set:
            path.append(cur)
            cur = parent.get(cur)
        path.reverse()
        return path

    passive_additions: list[dict[str, Any]] = []
    for nid, d in dist.items():
        if d == 0:
            continue
        nd = nodes[str(nid)]
        kind = _node_kind(nd)
        if kind not in ("notable", "keystone", "jewel_socket"):
            continue
        path = _reconstruct_path(nid)
        if not path:
            continue
        if kind == "jewel_socket":
            target_sc = {"offense": round(jewel_baseline * 0.55, 2), "defense": round(jewel_baseline * 0.45, 2), "utility": 0.0, "total": round(jewel_baseline, 2), "matched_reasons": ["Jewel Socket (flexible stats)"]}
        else:
            target_sc = score_stat_lines(nd.get("stats") or [], weights, archetype=arch)

        path_off = 0.0
        path_def = 0.0
        path_total = 0.0
        for pid in path[:-1]:
            psc = score_stat_lines(nodes[str(pid)].get("stats") or [], weights, archetype=arch)
            path_off += psc["offense"]
            path_def += psc["defense"]
            path_total += psc["total"]

        total_score = target_sc["total"] + path_total
        if total_score <= 0:
            continue
        pts = len(path)
        passive_additions.append({
            "node_id": nid,
            "name": nd.get("name") or f"Node {nid}",
            "kind": kind,
            "points_needed": pts,
            "path_node_ids": path,
            "stats": nd.get("stats") or [],
            "score": round(total_score, 2),
            "score_per_point": round(total_score / pts, 2),
            "offense_gain": round(target_sc["offense"] + path_off, 2),
            "defense_gain": round(target_sc["defense"] + path_def, 2),
            "reasons": target_sc["matched_reasons"],
        })

    passive_additions.sort(key=lambda r: (-r["score_per_point"], -r["score"], r["name"]))
    passive_additions = passive_additions[:12]

    # --- 2. Weak Removable Passives (Connectivity Guard) & Swaps ---
    passive_removals: list[dict[str, Any]] = []
    if start_id is not None and start_id in core_allocated:
        for nid in sorted(core_allocated):
            nd = nodes[str(nid)]
            if nid == start_id or nd.get("classes_start") or nd.get("is_jewel_socket") or nd.get("is_keystone"):
                continue
            if not _is_connected_without(nid, core_allocated, start_id, nodes):
                continue
            sc = score_stat_lines(nd.get("stats") or [], weights, archetype=arch)
            passive_removals.append({
                "node_id": nid,
                "name": nd.get("name") or f"Node {nid}",
                "kind": _node_kind(nd),
                "stats": nd.get("stats") or [],
                "score": sc["total"],
                "reasons": sc["matched_reasons"] or ["Low direct stat impact"],
            })
        passive_removals.sort(key=lambda r: (r["score"], r["name"]))
        passive_removals = passive_removals[:10]

    def _is_set_connected(node_set: set[int]) -> bool:
        if start_id is None or start_id not in node_set:
            return True
        vis = {start_id}
        q = deque([start_id])
        while q:
            c = q.popleft()
            for nb in nodes[str(c)].get("connections") or ():
                if nb in node_set and nb not in vis and not _is_empty_mastery(nodes[str(nb)]):
                    vis.add(nb)
                    q.append(nb)
        return len(vis) == len(node_set)

    passive_swaps: list[dict[str, Any]] = []
    for add in passive_additions[:5]:
        pts = add["points_needed"]
        add_path_ids = list(add.get("path_node_ids") or [add["node_id"]])
        add_path_set = {int(x) for x in add_path_ids}
        if len(passive_removals) >= pts:
            # Pick first `pts` removals whose joint removal + add_path stays connected!
            cand_tree = set(core_allocated) | add_path_set
            chosen_drops: list[dict[str, Any]] = []
            for rem in passive_removals:
                rid = int(rem["node_id"])
                if rid in add_path_set or rid not in cand_tree:
                    continue
                trial = cand_tree - {rid}
                if _is_set_connected(trial):
                    cand_tree = trial
                    chosen_drops.append(rem)
                    if len(chosen_drops) >= pts:
                        break
            if len(chosen_drops) < pts:
                continue
            drop_score = sum(d["score"] for d in chosen_drops)
            net = round(add["score"] - drop_score, 2)
            if net > 0:
                passive_swaps.append({
                    "add_node_id": add["node_id"],
                    "add_name": add["name"],
                    "add_path_ids": add_path_ids,
                    "drop_nodes": [{"node_id": d["node_id"], "name": d["name"], "score": d["score"]} for d in chosen_drops],
                    "points": pts,
                    "net_score_gain": net,
                })

    # --- 3. Amulet Anoints ---
    emotion_map = _build_emotion_map(compiled_data)
    current_anoint_name = (items.get("Amulet") or {}).get("anoint")
    current_anoint_score = 0.0
    if current_anoint_name:
        target_low = current_anoint_name.strip().lower()
        for nd in nodes.values():
            if nd.get("is_notable") and str(nd.get("name") or "").strip().lower() == target_low:
                current_anoint_score = score_stat_lines(nd.get("stats") or [], weights, archetype=arch)["total"]
                break

    anoint_recommendations: list[dict[str, Any]] = []
    for nd in nodes.values():
        if not nd.get("is_notable") or not nd.get("recipe"):
            continue
        nid = int(nd["id"])
        if nid in allocated_set:
            continue
        sc = score_stat_lines(nd.get("stats") or [], weights, archetype=arch)
        delta = sc["total"] - current_anoint_score
        if current_anoint_name and current_anoint_score > 0:
            if str(nd.get("name") or "").strip().lower() == current_anoint_name.strip().lower():
                continue
            if sc["total"] < 0.72 * current_anoint_score:
                continue
        elif delta <= 0:
            continue
        full_emotions = [emotion_map.get(str(e).strip().lower(), f"Liquid {e}") for e in nd["recipe"]]
        ex_parts = [econ.get_price_ex(fn) for fn in full_emotions]
        div_parts = [econ.get_price_div(fn) for fn in full_emotions]
        if all(p is not None for p in ex_parts):
            price_ex = round(sum(float(p) for p in ex_parts), 2)  # type: ignore[arg-type]
            price_div = round(sum(float(p) for p in div_parts), 4) if all(d is not None for d in div_parts) else (
                round(price_ex / econ.ex_per_div, 4) if econ.ex_per_div > 0 else None
            )
        else:
            price_ex = None
            price_div = None
        if not _within_budget(price_div, max_budget_div):
            continue
        val_per_div = round(delta / price_div, 2) if (price_div and price_div > 0) else None
        emotion_icons = [
            econ.get_icon(em) or econ.get_icon(f"Liquid {r}")
            for em, r in zip(full_emotions, nd["recipe"])
        ]
        anoint_recommendations.append({
            "node_id": nid,
            "name": nd.get("name") or f"Node {nid}",
            "stats": nd.get("stats") or [],
            "recipe": list(nd["recipe"]),
            "emotion_names": full_emotions,
            "emotion_icons": emotion_icons,
            "price_ex": price_ex,
            "price_div": price_div,
            "score": sc["total"],
            "score_delta": round(delta, 2),
            "value_per_div": val_per_div,
            "reasons": sc["matched_reasons"],
        })

    anoint_recommendations.sort(key=lambda r: (-r["score_delta"], r["price_div"] if r["price_div"] is not None else 999999.0))
    anoint_recommendations = anoint_recommendations[:40]

    # --- 4. Item Components (Runes, Soul Cores, Breach Catalysts) ---
    all_runes: list[dict[str, Any]] = compiled_data.get("runes") or []
    rune_stats_by_name_slot: dict[tuple[str, str], list[str]] = {}
    for r in all_runes:
        rune_stats_by_name_slot[(str(r["name"]).lower(), str(r["slot"]).lower())] = r.get("stats") or []

    component_recommendations: list[dict[str, Any]] = []
    for slot_name in _MAIN_SLOTS:
        item = items.get(slot_name)
        if not item:
            continue
        socket_count = int(item.get("socket_count") or 0)
        if socket_count <= 0:
            continue
        slot_keys = _matching_rune_slots(slot_name, str(item.get("base_type") or ""))
        current_runes: list[str] = list(item.get("socketed_runes") or ())
        has_empty = len(current_runes) < socket_count

        if has_empty:
            baseline_score = 0.0
            replaces_name: str | None = None
        else:
            scored_curr = []
            for rname in current_runes:
                rstats = []
                for sk in slot_keys:
                    if (rname.lower(), sk) in rune_stats_by_name_slot:
                        rstats = rune_stats_by_name_slot[(rname.lower(), sk)]
                        break
                scored_curr.append((score_stat_lines(rstats, weights, archetype=arch)["total"], rname))
            baseline_score, replaces_name = min(scored_curr, key=lambda x: x[0])

        seen_for_slot: set[str] = set()
        slot_candidates: list[dict[str, Any]] = []
        for rune in all_runes:
            if rune.get("slot") not in slot_keys:
                continue
            rname = str(rune.get("name") or "")
            if not rname or rname in seen_for_slot:
                continue
            if not has_empty and replaces_name and rname.lower() == replaces_name.lower():
                continue
            sc = score_stat_lines(rune.get("stats") or [], weights, archetype=arch)
            delta = sc["total"] - baseline_score
            if delta <= 0.5:
                continue
            price_ex = econ.get_price_ex(rname)
            price_div = econ.get_price_div(rname)
            if not _within_budget(price_div, max_budget_div):
                continue
            seen_for_slot.add(rname)
            val_per_ex = round(delta / price_ex, 3) if (price_ex and price_ex > 0) else None
            slot_candidates.append({
                "slot": slot_name,
                "item_name": str(item.get("name") or slot_name),
                "component_type": str(rune.get("type") or "Rune"),
                "suggested_component": rname,
                "icon": econ.get_icon(rname),
                "replaces": replaces_name,
                "stats": list(rune.get("stats") or []),
                "price_ex": round(price_ex, 2) if price_ex is not None else None,
                "price_div": round(price_div, 4) if price_div is not None else None,
                "score_delta": round(delta, 2),
                "value_per_ex": val_per_ex,
                "reasons": sc["matched_reasons"],
                "is_empty_socket": has_empty,
            })

        slot_candidates.sort(key=lambda c: (-c["score_delta"], -(c["value_per_ex"] or 0.0)))
        component_recommendations.extend(slot_candidates[:4])

    component_recommendations.sort(key=lambda c: (not c["is_empty_socket"], -c["score_delta"], -(c["value_per_ex"] or 0.0)))
    component_recommendations = component_recommendations[:20]

    catalyst_recommendations: list[dict[str, Any]] = []
    for slot_name in ("Amulet", "Ring 1", "Ring 2"):
        item = items.get(slot_name)
        if not item or item.get("corrupted"):
            continue
        best_cat = None
        for cname, desc, proxy_stats in _BREACH_CATALYSTS:
            sc = score_stat_lines(proxy_stats, weights)
            price_ex = econ.get_price_ex(cname)
            price_div = econ.get_price_div(cname)
            if not _within_budget(price_div, max_budget_div):
                continue
            cand = {
                "slot": slot_name,
                "item_name": str(item.get("name") or slot_name),
                "catalyst": cname,
                "icon": econ.get_icon(cname),
                "focus": desc,
                "price_ex": round(price_ex, 2) if price_ex is not None else None,
                "price_div": round(price_div, 4) if price_div is not None else None,
                "score": sc["total"],
                "reasons": sc["matched_reasons"] or [desc],
            }
            if best_cat is None or cand["score"] > best_cat["score"]:
                best_cat = cand
        if best_cat is not None:
            catalyst_recommendations.append(best_cat)

    # --- 5. Item Upgrades (Slot Scores, Unique Upgrades, Rare Targets) ---
    slot_scores: dict[str, float] = {}
    for slot_name in _MAIN_SLOTS:
        item = items.get(slot_name)
        if not item:
            slot_scores[slot_name] = 0.0
            continue
        all_lines = list(item.get("implicits") or ()) + list(item.get("explicits") or ())
        slot_scores[slot_name] = score_stat_lines(all_lines, weights, archetype=arch)["total"]

    unique_upgrades: list[dict[str, Any]] = []
    w1_item = items.get("Weapon 1")
    w2_item = items.get("Weapon 2")
    is_unarmed = not w1_item and not w2_item
    w1_is_two_handed = _is_two_handed_equipped(w1_item, compiled_data)
    current_wep_class = _detect_weapon_class(str((w1_item or {}).get("base_type") or ""))
    current_off_class = _detect_weapon_class(str((w2_item or {}).get("base_type") or ""))

    for uniq in compiled_data.get("uniques") or ():
        cat = str(uniq.get("category") or "").lower()
        target_slots = _UNIQUE_CAT_TO_SLOTS.get(cat)
        if not target_slots:
            continue
        u_name = str(uniq.get("name") or "")
        u_base = str(uniq.get("base_type") or "")
        u_lines = list(uniq.get("implicits") or ()) + list(uniq.get("explicits") or ())
        u_sc = score_stat_lines(u_lines, weights, archetype=arch)
        if u_sc["total"] <= 0:
            continue

        price_info = econ.get_unique_price(u_name, u_base)
        price_div = price_info["price_div"] if price_info else None
        price_ex = price_info["price_ex"] if price_info else None
        if max_budget_div is not None and not _within_budget(price_div, max_budget_div):
            continue

        for slot_name in target_slots:
            if is_unarmed and slot_name in ("Weapon 1", "Weapon 2"):
                continue
            # Weapon / Off-hand class guard (never suggest a Bow for a Wand, or Shield for a 2H weapon).
            if slot_name == "Weapon 1" and current_wep_class and cat not in (current_wep_class,):
                if not (current_wep_class in ("wand", "staff") and cat in ("wand", "staff")):
                    continue
            if slot_name == "Weapon 2":
                if w1_is_two_handed:
                    if current_wep_class == "bow" and cat == "quiver":
                        pass
                    else:
                        continue
                elif current_off_class and cat not in (current_off_class,):
                    continue

            curr_item = items.get(slot_name) or {}
            curr_name_low = str(curr_item.get("name") or "").lower()
            if curr_name_low == u_name.lower() or curr_name_low in _PROTECTED_CHASE_UNIQUES:
                continue
            curr_score = slot_scores.get(slot_name, 0.0)
            delta = u_sc["total"] - curr_score
            if delta <= 0:
                continue
            val_per_div = round(delta / price_div, 2) if (price_div and price_div > 0) else None
            unique_upgrades.append({
                "slot": slot_name,
                "current_item": str(curr_item.get("name") or "(empty)"),
                "current_icon": econ.get_icon(str(curr_item.get("name") or "")),
                "current_score": round(curr_score, 2),
                "suggested_unique": u_name,
                "base_type": u_base,
                "icon": (price_info.get("icon") if price_info else None) or econ.get_icon(u_name),
                "price_ex": round(price_ex, 2) if price_ex is not None else None,
                "price_div": round(price_div, 2) if price_div is not None else None,
                "listing_count": price_info["listing_count"] if price_info else None,
                "score": u_sc["total"],
                "score_delta": round(delta, 2),
                "value_per_div": val_per_div,
                "stats": u_lines[:8],
                "reasons": u_sc["matched_reasons"],
            })

    unique_upgrades.sort(key=lambda u: (-u["score_delta"], u["price_div"] if u["price_div"] is not None else 999999.0))
    unique_upgrades = unique_upgrades[:24]

    rare_targets: list[dict[str, Any]] = []
    sorted_slots = sorted(_MAIN_SLOTS, key=lambda s: slot_scores.get(s, 0.0))
    for slot_name in sorted_slots:
        if slot_name == "Weapon 2" and w1_is_two_handed and current_wep_class != "bow":
            continue
        if is_unarmed and slot_name in ("Weapon 1", "Weapon 2"):
            continue
        item = items.get(slot_name)
        if not item:
            continue
        rarity = str(item.get("rarity") or "RARE")
        if str(item.get("name") or "").lower() in _PROTECTED_CHASE_UNIQUES:
            continue
        if rarity == "UNIQUE" and len(rare_targets) >= 3:
            continue
        prio_map = _SLOT_RARE_PRIORITIES.get(slot_name, {})
        prios = prio_map.get(profile["archetype"]) or prio_map.get("default") or ["Life / ES", "Resistances", "Damage"]
        reason = "Lowest-scoring equipped slot in your current profile."
        if item.get("corrupted") and slot_name == "Amulet" and not item.get("anoint"):
            reason = "Corrupted without an Anoint — replacing this opens a free notable via Liquid Emotions."
        rare_targets.append({
            "slot": slot_name,
            "current_item": str(item.get("name") or slot_name),
            "current_rarity": rarity,
            "current_score": round(slot_scores.get(slot_name, 0.0), 2),
            "priority_mods": prios,
            "reason": reason,
        })
        if len(rare_targets) >= 5:
            break

    # --- 6. Passive Tree Visualization Subgraph ---
    add_ids = {r["node_id"] for r in passive_additions}
    path_ids = {pid for r in passive_additions for pid in r["path_node_ids"]}
    drop_ids = {r["node_id"] for r in passive_removals[:5]}

    sub_ids: set[int] = set(allocated_set) | add_ids | path_ids
    for nid in list(allocated_set):
        for nxt in nodes[str(nid)].get("connections") or ():
            if str(nxt) in nodes and len(sub_ids) < 600:
                sub_ids.add(nxt)

    graph_nodes = []
    for nid in sorted(sub_ids):
        nd = nodes[str(nid)]
        if nid in add_ids:
            status = "recommended_add"
        elif nid in drop_ids:
            status = "recommended_drop"
        elif nid in allocated_set:
            status = "allocated"
        else:
            status = "nearby"
        graph_nodes.append({
            "id": nid,
            "name": nd.get("name") or "",
            "x": nd.get("x", 0.0),
            "y": nd.get("y", 0.0),
            "kind": _node_kind(nd),
            "status": status,
            "stats": nd.get("stats") or [],
        })

    edge_set: set[tuple[int, int]] = set()
    for nid in sub_ids:
        for nxt in nodes[str(nid)].get("connections") or ():
            if nxt in sub_ids and nid != nxt:
                edge_set.add((min(nid, nxt), max(nid, nxt)))

    return {
        "profile": profile,
        "passive_additions": passive_additions,
        "passive_removals": passive_removals,
        "passive_swaps": passive_swaps,
        "anoint_recommendations": anoint_recommendations,
        "component_recommendations": component_recommendations,
        "catalyst_recommendations": catalyst_recommendations,
        "item_recommendations": {
            "slot_scores": {k: round(v, 2) for k, v in slot_scores.items()},
            "unique_upgrades": unique_upgrades,
            "rare_targets": rare_targets,
        },
        "tree_graph": {
            "nodes": graph_nodes,
            "edges": [list(e) for e in sorted(edge_set)],
        },
    }
