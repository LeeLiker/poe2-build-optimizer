"""Passive Tree Synergy Heatmap & Shortest Connected Route Solver for Path of Exile 2."""

from __future__ import annotations

from collections import deque
from typing import Any

from backend.optimizer.profile import score_stat_lines


def _is_defense_node(node: dict[str, Any]) -> bool:
    """Detect if a node is a defense node based on its stats text."""
    stats_text = " ".join(node.get("stats") or []).lower()
    defense_keywords = [
        "energy shield", "maximum life", "armour", "evasion",
        "resistance", "block", "mind over matter", "chaos inoculation",
    ]
    return any(kw in stats_text for kw in defense_keywords)


def _is_es_node(node: dict[str, Any]) -> bool:
    stats_text = " ".join(node.get("stats") or []).lower()
    return "energy shield" in stats_text


def _is_life_node(node: dict[str, Any]) -> bool:
    stats_text = " ".join(node.get("stats") or []).lower()
    return "maximum life" in stats_text or "life" in stats_text


def _is_evasion_node(node: dict[str, Any]) -> bool:
    stats_text = " ".join(node.get("stats") or []).lower()
    return "evasion" in stats_text


def _is_armour_node(node: dict[str, Any]) -> bool:
    stats_text = " ".join(node.get("stats") or []).lower()
    return "armour" in stats_text


_GUARDED_KEYSTONES: frozenset[str] = frozenset({
    "chaos inoculation",
    "blood magic",
    "eldritch battery",
    "mind over matter",
    "embrace the night",
    "ancestral bond",
    "resolute technique",
    "avatar of fire",
    "giant's blood",
    "acrobatics",
    "iron reflexes",
    "crimson power",
    "eternal youth",
    "zealot's oath",
    "blackflame covenant",
    "pain attunement",
    "glancing blows",
    "dance with death",
    "resonance",
    "hollow palm technique",
    "conduit",
    "necromantic aegis",
    "minion instability",
})


def _is_chaos_inoculation(node: dict[str, Any]) -> bool:
    name_l = str(node.get("name") or "").lower()
    stats_text = " ".join(node.get("stats") or []).lower()
    return "chaos inoculation" in name_l or "chaos inoculation" in stats_text


def _is_blood_magic(node: dict[str, Any]) -> bool:
    name_l = str(node.get("name") or "").lower()
    stats_text = " ".join(node.get("stats") or []).lower()
    return "blood magic" in name_l or "blood magic" in stats_text


_WEAPON_GATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("quarterstaff", ("with quarterstaves", "with a quarterstaff", "quarterstaff")),
    ("bow", ("with bows", "with a bow")),
    ("crossbow", ("with crossbows", "with a crossbow")),
    ("mace", ("with maces", "with a mace", "with two hand maces", "with one hand maces")),
    ("spear", ("with spears", "with a spear")),
    ("sword", ("with swords", "with a sword", "with two hand swords", "with one hand swords")),
    ("axe", ("with axes", "with an axe")),
    ("dagger", ("with daggers", "with a dagger")),
    ("claw", ("with claws", "with a claw")),
    ("flail", ("with flails", "with a flail")),
    ("talisman", ("with talismans", "with a talisman", "while shapeshifted")),
    ("trap", ("with traps", "thrown trap", "traps you throw")),
    ("shield", ("with a shield", "with shields", "shield block", "from equipped shield")),
)


def _node_mismatched_weapon(
    node_name_low: str,
    stats_low: str,
    delivery: str,
    weapon_reqs: list[str] | None,
    mechanics: set[str] | None = None,
) -> bool:
    if not delivery:
        return False
    mechs = mechanics or set()
    reqs_l = " ".join(str(r) for r in (weapon_reqs or [])).lower()
    combined = f"{node_name_low} {stats_low}"
    # Reject Slam / Fissure-specific notables when skill is not a slam or fissure
    if ("slam skills" in stats_low or "fissure" in stats_low) and not (
        "slam" in mechs or "fissure" in mechs or "slam" in reqs_l or "mace" in reqs_l
    ):
        return True
    # Reject player-only ignite/attack notables on minion builds
    if delivery == "minion" and not any(k in stats_low for k in ("minion", "allies", "companion", "presence")):
        if any(k in stats_low for k in (
            "ignite magnitude", "ignite duration", "against ignited enemies",
            "empowered attacks", "channelling skills", "while channelling",
            "increased cold damage", "increased fire damage",
            "increased lightning damage", "increased chaos damage",
        )):
            return True
    matched_family: str | None = None
    for fam, phrases in _WEAPON_GATES:
        if any(p in combined for p in phrases):
            matched_family = fam
            break
    if matched_family is None:
        return False
    if delivery in ("spell", "minion"):
        if matched_family == "shield" and any(k in reqs_l for k in ("shield", "buckler", "targe")):
            return False
        return True
    if "trap" in mechs and not reqs_l:
        return matched_family != "trap"
    if not reqs_l or "any martial" in reqs_l:
        return False
    if "unarmed" in reqs_l and not any(f in reqs_l for f, _ in _WEAPON_GATES):
        return True
    if matched_family == "shield" and any(k in reqs_l for k in ("shield", "buckler", "targe", "spear", "one hand")):
        return False
    # Check if matched weapon family is allowed by skill's weapon_requirements
    return matched_family not in reqs_l


def _score_node_breakdown(
    node: dict[str, Any],
    stat_weights: dict[str, float],
    defense_archetype: str,
    delivery: str = "",
    weapon_reqs: list[str] | None = None,
    mechanics: set[str] | None = None,
) -> tuple[float, float, float, float]:
    """Score a passive node strictly on profile.py's calibrated scale (no flat ES inflation!).

    Returns (total, offense, defense, utility).
    """
    stats = node.get("stats") or []
    name_low = str(node.get("name") or "").lower()
    stats_low = " ".join(str(s) for s in stats).lower()
    if stats and _node_mismatched_weapon(name_low, stats_low, delivery, weapon_reqs, mechanics=mechanics):
        return (0.0, 0.0, 0.0, 0.0)

    is_shapeshift = any("talisman" in str(w).lower() for w in (weapon_reqs or [])) or "shapeshift" in (mechanics or set())
    score_arch = "minion" if delivery == "minion" else ("totem" if delivery == "totem" else ("shapeshift" if is_shapeshift else ""))
    if stats:
        res = score_stat_lines(stats, stat_weights, archetype=score_arch)
        offense = max(0.0, float(res["offense"]))
        defense = max(0.0, float(res["defense"]))
        utility = max(0.0, float(res["utility"]))
        base_score = max(0.0, float(res["total"]))
    else:
        offense = defense = utility = base_score = 0.0

    # Jewel socket modest bonus (not overpowering real damage clusters)
    jewel_bonus = 18.0 if node.get("is_jewel_socket") else 0.0
    if jewel_bonus > 0:
        utility += jewel_bonus

    # Notable bonus: keep full +10 for real combat/defense notables, scale down only weak/off-archetype ones
    notable_bonus = (10.0 if base_score >= 6.0 else min(10.0, base_score * 0.5)) if (node.get("is_notable") and base_score > 0) else 0.0

    # Discount unfulfilled situational / off-archetype notable stats
    mechs_set = mechanics or set()
    if stats_low:
        if "infusion" in stats_low and "infusion" not in stat_weights:
            offense *= 0.15
            base_score *= 0.15
            notable_bonus *= 0.15
        if "flammability" in stats_low and float(stat_weights.get("fire_damage", 0.0) or 0.0) <= 0.0:
            offense *= 0.25
            base_score *= 0.25
            notable_bonus *= 0.25
        if defense_archetype == "es_ci" and "armour" in stats_low and "energy shield" not in stats_low:
            defense *= 0.20
            base_score *= 0.20
            notable_bonus *= 0.20
        if "ambushing" in stats_low and "ambush" not in mechs_set:
            offense *= 0.10
            base_score *= 0.10
            notable_bonus *= 0.10
        if "while readied" in stats_low and "readiedskill" not in mechs_set:
            offense *= 0.10
            base_score *= 0.10
            notable_bonus *= 0.10

    # Keystone handling (guarded keystones are already excluded unless compatible/pinned)
    keystone_bonus = 0.0
    if node.get("is_keystone"):
        if _is_chaos_inoculation(node):
            if defense_archetype == "es_ci":
                keystone_bonus += 45.0
            else:
                return (0.0, 0.0, 0.0, 0.0)
        elif _is_blood_magic(node):
            mana_weight = stat_weights.get("mana", 0.0) + stat_weights.get("archmage", 0.0)
            if mana_weight > 0:
                return (0.0, 0.0, 0.0, 0.0)

    total = max(0.0, base_score + jewel_bonus + notable_bonus + keystone_bonus)
    return (total, offense, defense, utility)


def _score_node(
    node: dict[str, Any],
    stat_weights: dict[str, float],
    defense_archetype: str,
) -> float:
    return _score_node_breakdown(node, stat_weights, defense_archetype)[0]


_PURE_UTILITY_ASC_KEYWORDS: tuple[str, ...] = (
    "colossal capacity",
    "chest",
    "inventory",
    "rarity of items",
    "gold found",
    "item rarity",
)


def _score_ascendancy_notable(
    node: dict[str, Any],
    stat_weights: dict[str, float],
    defense_archetype: str,
    dna: dict[str, Any],
) -> float:
    """Score a PoE 2 Ascendancy notable combining stat scoring + bespoke mechanical synergy."""
    name_l = str(node.get("name") or "").strip().lower()
    stats_text = " ".join(str(s) for s in (node.get("stats") or [])).lower()
    combined = f"{name_l} {stats_text}"

    # Pure non-combat utility notables stay very low so combat notables always win
    if any(kw in combined for kw in _PURE_UTILITY_ASC_KEYWORDS) and not any(
        c in combined for c in ("damage", "critical", "life", "energy shield", "armour", "evasion", "spirit", "charge")
    ):
        return 3.0

    base_sc = _score_node(node, stat_weights, defense_archetype)
    delivery = str(dna.get("delivery") or "").lower()
    damage_types = {str(d).lower() for d in (dna.get("damage_types") or [])}
    mechanics = {str(m).lower() for m in (dna.get("mechanics") or [])}

    mech_bonus = 0.0

    # Spell / Caster ascendancy mechanics
    if delivery == "spell" or "spell" in mechanics:
        if "arcane surge" in combined:
            mech_bonus += 38.0
        if "elemental storm" in combined or "tempest caller" in combined:
            mech_bonus += 36.0
        if "limit for elemental skills" in combined or "multiplying squalls" in combined:
            mech_bonus += 34.0
        if "infusion" in combined or "refracted" in combined:
            mech_bonus += 32.0
        if "exposure" in combined:
            mech_bonus += 28.0
        if "shaper of winter" in combined or "chill" in combined:
            mech_bonus += 35.0 if "cold" in damage_types else 22.0
        if "shaper of storms" in combined or "shock" in combined:
            mech_bonus += 35.0 if "lightning" in damage_types else 22.0
        if any(kw in combined for kw in (
            "cast speed", "echo", "repeat", "cooldown", "time freeze",
            "hourglass", "now and again", "unbound encore",
        )):
            mech_bonus += 32.0
        if "mana" in combined or "archmage" in combined:
            mech_bonus += 24.0

    # Attack / Projectile / Bow ascendancy mechanics
    if delivery == "attack" or "projectile" in mechanics or "attack" in mechanics:
        if "tailwind" in combined or "gathering winds" in combined:
            mech_bonus += 42.0
        if "additional projectile" in combined or "endless munitions" in combined or "additional arrow" in combined:
            mech_bonus += 42.0
        if "frenzy charge" in combined or "avidity" in combined or "thrilling chase" in combined:
            mech_bonus += 34.0
        if "mirage" in combined:
            mech_bonus += 30.0
        if any(kw in combined for kw in ("mark", "bullseye", "critical")):
            mech_bonus += 30.0
        if any(kw in combined for kw in ("chain", "fork", "pierce")):
            mech_bonus += 26.0
        if any(kw in combined for kw in ("accuracy", "attack speed")):
            mech_bonus += 24.0

    # Melee / Slam / Strike / Titan / Invoker mechanics
    if any(kw in combined for kw in ("hulking form", "effect of small passive")):
        mech_bonus += 45.0
    if any(kw in combined for kw in ("aftershock", "earthbreaker", "mountain splitter")):
        mech_bonus += 38.0
    if any(kw in combined for kw in ("ancestrally boosted", "ancestral empowerment")):
        mech_bonus += 36.0
    if any(kw in combined for kw in ("heavy stun", "crushing")):
        mech_bonus += 30.0
    if any(kw in combined for kw in (
        "extra cold", "extra lightning", "ignore elemental resistances",
        "sunder my enemies", "lead me through grace", "gain as extra",
    )):
        mech_bonus += 38.0
    if "spirit" in combined:
        mech_bonus += 26.0
    if "power charge" in combined:
        mech_bonus += 28.0

    # Minion / Chaos / Necro (Lich / Infernalist) mechanics
    if "unholy might" in combined:
        mech_bonus += 40.0
    if "additional curse" in combined:
        mech_bonus += 34.0
    if any(kw in combined for kw in ("eternal life", "soulless form", "hellhound", "demon form", "pyromantic")):
        mech_bonus += 32.0

    # Generic combat synergy fallback
    if mech_bonus == 0.0 and any(kw in combined for kw in (
        "more damage", "extra damage", "as extra", "damage penetrates",
        "ignore", "critical", "more maximum life", "more maximum energy shield",
        "trigger", "aura", "spirit", "evasion", "armour", "energy shield",
        "maximum life", "resistance", "damage",
    )):
        mech_bonus += 22.0

    # Small bonus if elemental keywords directly match build damage types
    if "cold" in damage_types and "cold" in combined:
        mech_bonus += 8.0
    if "lightning" in damage_types and ("lightning" in combined or "shock" in combined):
        mech_bonus += 8.0
    if "fire" in damage_types and ("fire" in combined or "ignite" in combined):
        mech_bonus += 8.0

    total = max(base_sc + mech_bonus, 12.0)
    return total


def _compute_stage_balance(
    stage_main_nodes: list[int],
    nodes_map: dict[int, dict[str, Any]] | dict[str, dict[str, Any]],
    stat_weights: dict[str, float],
    class_start: int,
    archetype: str = "",
) -> dict[str, int]:
    """Classify allocated notables in a stage into offense / defense / utility counts & percentages."""
    off_n = 0
    def_n = 0
    util_n = 0
    for nid in stage_main_nodes:
        if int(nid) == int(class_start):
            continue
        nd = nodes_map.get(nid) or nodes_map.get(str(nid)) or {}
        if not (nd.get("is_notable") or nd.get("is_keystone")):
            continue
        res = score_stat_lines(nd.get("stats") or [], stat_weights, archetype=archetype)
        o_sc = float(res["offense"])
        d_sc = float(res["defense"])
        if o_sc > 0 and o_sc >= d_sc * 0.55:
            off_n += 1
        elif d_sc > 0:
            def_n += 1
        else:
            util_n += 1
    denom = max(1, off_n + def_n)
    off_pct = round((off_n / denom) * 100) if (off_n + def_n) > 0 else 0
    def_pct = (100 - off_pct) if (off_n + def_n) > 0 else 0
    return {
        "offense_notables": off_n,
        "defense_notables": def_n,
        "utility_notables": util_n,
        "offense_pct": off_pct,
        "defense_pct": def_pct,
    }


def _multi_source_bfs(
    sources: set[int],
    adj: dict[int, list[int]],
    excluded: set[int],
) -> tuple[dict[int, int], dict[int, int]]:
    """
    Multi-source BFS from allocated nodes.
    Returns (dist, parent) where dist maps node_id -> distance from nearest source,
    and parent maps node_id -> parent node for path reconstruction.
    Only includes nodes not in excluded and not in sources.
    """
    dist: dict[int, int] = {}
    parent: dict[int, int] = {}
    queue: deque[int] = deque()

    for s in sources:
        queue.append(s)

    while queue:
        current = queue.popleft()
        current_dist = dist.get(current, 0)

        for neighbor in adj.get(current, []):
            if neighbor in excluded:
                continue
            if neighbor in sources:
                continue
            if neighbor not in dist:
                dist[neighbor] = current_dist + 1
                parent[neighbor] = current
                queue.append(neighbor)

    return dist, parent


def build_stages_and_milestones(
    ordered_main: list[int],
    asc_order: list[int],
    nodes_map: dict[Any, dict[str, Any]],
    stat_weights: dict[str, float],
    defense_archetype: str = "",
    delivery: str = "",
    weapon_reqs: list[str] | None = None,
    mechanics: set[str] | None = None,
    prev_asc_order: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Canonical stage & milestone builder shared by tree_router and route_optimizer."""
    def _mk(m_slice: list[int], a_slice: list[int]) -> dict[str, Any]:
        return {
            "main_nodes": m_slice,
            "ascendancy_nodes": a_slice,
            "all_nodes": m_slice + a_slice,
            "main_points": max(0, len(m_slice) - 1),
            "ascendancy_points": min(8, max(0, len(a_slice) - 1)),
        }

    stages: dict[str, dict[str, Any]] = {
        "lv25": _mk(list(ordered_main[:min(len(ordered_main), 31)]), list(asc_order[:min(len(asc_order), 3)])),
        "lv50": _mk(list(ordered_main[:min(len(ordered_main), 63)]), list(asc_order[:min(len(asc_order), 5)])),
        "lv75": _mk(list(ordered_main[:min(len(ordered_main), 93)]), list(asc_order[:min(len(asc_order), 7)])),
        "lv95": _mk(list(ordered_main), list(asc_order)),
    }

    stage_order = ["lv25", "lv50", "lv75", "lv95"]
    node_stage: dict[int, str] = {}
    for sk in stage_order:
        for nid in stages[sk]["main_nodes"]:
            node_stage.setdefault(int(nid), sk)
        for nid in stages[sk]["ascendancy_nodes"]:
            node_stage.setdefault(int(nid), sk)

    milestones: list[dict[str, Any]] = []
    for nid in ordered_main[1:]:
        nd = nodes_map.get(nid) or nodes_map.get(str(nid)) or {}
        if nd.get("is_notable") or nd.get("is_keystone") or nd.get("is_jewel_socket"):
            kind = "keystone" if nd.get("is_keystone") else ("socket" if nd.get("is_jewel_socket") else "notable")
            sc_val, _, _, _ = _score_node_breakdown(
                nd, stat_weights, defense_archetype,
                delivery=delivery, weapon_reqs=weapon_reqs, mechanics=mechanics,
            )
            if sc_val <= 0.0 and kind == "socket":
                sc_val = 18.0
            milestones.append({
                "node_id": int(nid),
                "name": nd.get("name", ""),
                "kind": kind,
                "stage": node_stage.get(int(nid), "lv95"),
                "stats": list(nd.get("stats") or []),
                "score": round(max(sc_val, 0.5), 2),
            })

    prev_asc_by_id = {int(a["node_id"]): a for a in (prev_asc_order or []) if a.get("node_id") is not None}
    ascendancy_order: list[dict[str, Any]] = []
    if len(asc_order) > 1:
        trial_idx = 0
        for nid in asc_order[1:]:
            nd = nodes_map.get(nid) or nodes_map.get(str(nid)) or {}
            if nd.get("is_notable"):
                trial_num = trial_idx + 1
                trial_points = min(8, trial_num * 2)
                st_key = node_stage.get(int(nid), stage_order[min(trial_idx, 3)])
                prev_a = prev_asc_by_id.get(int(nid)) or {}
                sc_val = float(prev_a.get("score") or 0.0)
                if sc_val <= 0.0:
                    sc_val, _, _, _ = _score_node_breakdown(
                        nd, stat_weights, defense_archetype,
                        delivery=delivery, weapon_reqs=weapon_reqs, mechanics=mechanics,
                    )
                sc_val = round(max(sc_val, 12.0), 2)
                milestones.append({
                    "node_id": int(nid),
                    "name": nd.get("name", ""),
                    "kind": "ascendancy",
                    "stage": st_key,
                    "stats": list(nd.get("stats") or []),
                    "score": sc_val,
                })
                ascendancy_order.append({
                    "trial": trial_num,
                    "points": trial_points,
                    "node_id": int(nid),
                    "name": nd.get("name", ""),
                    "stats": list(nd.get("stats") or []),
                    "stage": st_key,
                    "score": sc_val,
                })
                trial_idx += 1

    return stages, milestones, ascendancy_order


def _reconstruct_path(
    target: int,
    parent: dict[int, int],
    sources: set[int],
) -> list[int]:
    """
    Reconstruct path from nearest source to target.
    Returns path ordered FROM frontier OUTWARD (so appending keeps connectivity).
    """
    path: list[int] = []
    current = target

    while current not in sources:
        path.append(current)
        if current not in parent:
            break
        current = parent[current]

    path.reverse()
    return path


def build_passive_route(
    dna_result: dict[str, Any],
    class_name: str,
    ascendancy: str,
    tree_data: dict[str, Any],
    target_level: int = 95,
    defense_pref: str = "auto",
    pinned_nodes: list[int] | None = None,
    excluded_nodes: list[int] | None = None,
) -> dict[str, Any]:
    """
    Build a passive tree route based on DNA profile and class information.
    
    Returns a dict with allocated nodes, heatmap, milestones, and progression stages.
    """
    # Extract DNA information
    dna = dna_result.get("dna", {})
    stat_weights = dna.get("stat_weights", {})
    defense_archetype = dna.get("defense_archetype", "")
    dominant_attribute = dna.get("dominant_attribute", "")
    attribute_reqs = dna_result.get("attribute_reqs", {"str": 0, "dex": 0, "int": 0})

    # Resolve class start
    class_starts = tree_data.get("class_starts", {})
    if class_name not in class_starts:
        raise ValueError(f"Class '{class_name}' not found in tree_data['class_starts']")
    class_start = int(class_starts[class_name])

    # Build excluded set
    excluded_set = {int(x) for x in (excluded_nodes or []) if int(x) != class_start}

    # Extract nodes
    nodes_raw = tree_data.get("nodes", {})
    nodes: dict[int, dict[str, Any]] = {}
    for nid_str, nd in nodes_raw.items():
        nid = int(nd.get("id", nid_str))
        nodes[nid] = nd

    # Keystone Safety Guard: block build-breaking keystones (CI, Embrace the Night, Blood Magic, etc.)
    # unless explicitly pinned or explicitly compatible with the build archetype.
    pinned_set = {int(x) for x in (pinned_nodes or [])}
    playstyle_val = str(dna.get("playstyle") or dna_result.get("playstyle") or "auto").lower()
    damage_types = [str(d).lower() for d in (dna.get("damage_types") or [])]
    for nid, nd in nodes.items():
        if not nd.get("is_keystone") or nd.get("ascendancy"):
            continue
        kname = str(nd.get("name") or "").strip().lower()
        if kname not in _GUARDED_KEYSTONES:
            continue
        if nid in pinned_set:
            continue
        # Only auto-allocate Chaos Inoculation when explicitly pinned by the user
        # (allocating CI on starter gear with <4000 ES kills Life to 1 and tanks EHP!).
        if kname == "mind over matter" and playstyle_val == "mana_stack":
            continue
        if kname == "avatar of fire" and damage_types == ["fire"]:
            continue
        if nid != class_start:
            excluded_set.add(nid)

    def _is_empty_mastery(nd: dict[str, Any]) -> bool:
        return not (nd.get("stats") or []) and str(nd.get("name") or "").strip().lower().endswith("mastery")

    # Build main-tree adjacency (allocatable non-ascendancy nodes only; exclude empty Mastery cluster-center icons)
    main_adj: dict[int, list[int]] = {}
    for nid, nd in nodes.items():
        if nd.get("ascendancy") or _is_empty_mastery(nd):
            continue
        if nid in excluded_set:
            continue
        conns = nd.get("connections", [])
        main_adj[nid] = [
            int(c) for c in conns
            if int(c) in nodes
            and not nodes[int(c)].get("ascendancy")
            and not _is_empty_mastery(nodes[int(c)])
            and int(c) not in excluded_set
        ]

    # Score all main-tree nodes with full offense/defense breakdown
    dna_delivery = str(dna.get("delivery") or "").lower()
    main_wreqs = list((dna_result.get("main_skill") or {}).get("weapon_requirements") or dna.get("weapon_requirements") or [])
    dna_mechs = {str(m).lower() for m in (dna.get("mechanics") or [])}
    node_scores: dict[int, float] = {}
    node_off: dict[int, float] = {}
    node_def: dict[int, float] = {}
    for nid, nd in nodes.items():
        if nd.get("ascendancy"):
            continue
        if nid in excluded_set:
            continue
        tot, off_sc, def_sc, _ = _score_node_breakdown(
            nd, stat_weights, defense_archetype,
            delivery=dna_delivery,
            weapon_reqs=main_wreqs,
            mechanics=dna_mechs,
        )
        node_scores[nid] = tot
        node_off[nid] = off_sc
        node_def[nid] = def_sc

    # Build heatmap (top 260 positive-score nodes)
    positive_scored = [(nid, sc) for nid, sc in node_scores.items() if sc > 0]
    positive_scored.sort(key=lambda x: x[1], reverse=True)
    top_nodes = positive_scored[:260]

    heatmap: dict[str, float] = {}
    if top_nodes:
        max_sc = top_nodes[0][1]
        if max_sc > 0:
            for nid, sc in top_nodes:
                normalized = 0.15 + 0.85 * (sc / max_sc)
                heatmap[str(nid)] = round(normalized, 3)

    # Main tree budget
    main_budget = max(24, min(122, int(target_level) + 23))

    # Initialize allocation
    allocated_order: list[int] = [class_start]
    allocated_set: set[int] = {class_start}

    # Step A: Pinned nodes
    for pid in (pinned_nodes or []):
        pid = int(pid)
        if pid not in nodes or nodes[pid].get("ascendancy"):
            continue
        if pid in excluded_set or pid in allocated_set:
            continue

        dist, parent = _multi_source_bfs(allocated_set, main_adj, excluded_set)
        if pid in dist:
            path = _reconstruct_path(pid, parent, allocated_set)
            remaining_budget = main_budget - (len(allocated_set) - 1)
            if len(path) <= remaining_budget:
                for node_id in path:
                    if node_id not in allocated_set:
                        allocated_order.append(node_id)
                        allocated_set.add(node_id)

    # Step B: Offense-First Stage-Aware Greedy Steiner-style expansion
    while len(allocated_set) - 1 < main_budget:
        dist, parent = _multi_source_bfs(allocated_set, main_adj, excluded_set)
        pts_used = len(allocated_set) - 1
        rem = main_budget - pts_used

        # Track offense vs defense notable balance accurately using calibrated stat breakdown
        off_notables = 0
        def_notables = 0
        for nid in allocated_set:
            if nid == class_start:
                continue
            nd = nodes.get(nid, {})
            if nd.get("is_notable") or nd.get("is_keystone"):
                o_sc = node_off.get(nid, 0.0)
                d_sc = node_def.get(nid, 0.0)
                if o_sc > 0 and o_sc >= d_sc * 0.55:
                    off_notables += 1
                elif d_sc > 0:
                    def_notables += 1

        def_ratio = def_notables / max(1, off_notables + def_notables)

        # Evaluate reachable unallocated targets
        best_target: int | None = None
        best_efficiency = 0.0
        best_path: list[int] = []

        for v, d in dist.items():
            if v in allocated_set or v in excluded_set:
                continue
            if d < 1 or d > rem:
                continue

            nd = nodes.get(v, {})
            if not (nd.get("is_notable") or nd.get("is_keystone") or nd.get("is_jewel_socket")):
                continue

            sc = node_scores.get(v, 0.0)
            if sc <= 0:
                continue

            if nd.get("is_keystone"):
                if _is_chaos_inoculation(nd) and defense_archetype != "es_ci":
                    continue
                if _is_blood_magic(nd):
                    mana_weight = stat_weights.get("mana", 0.0) + stat_weights.get("archmage", 0.0)
                    if mana_weight > 0:
                        continue

            path = _reconstruct_path(v, parent, allocated_set)
            path_value = sum(node_scores.get(u, 0.0) for u in path)

            v_off = node_off.get(v, 0.0)
            v_def = node_def.get(v, 0.0)
            is_pure_def = (v_def > 0 and v_off <= v_def * 0.35)
            is_off = (v_off > 0 and v_off >= v_def * 0.55)

            # Stage-aware Offense/Defense pacing (Campaign -> Midgame -> Endgame!)
            if pts_used < 32:
                # Lv 25 Phase: ~75-82% Offense / ~18-25% Defense (fast campaign clear + 1-2 defensive anchors)
                if is_pure_def and def_ratio >= 0.25:
                    path_value *= 0.12
                elif is_pure_def and pts_used >= 18 and def_ratio < 0.16:
                    path_value *= 2.8
                elif is_off:
                    path_value *= 1.55
            elif pts_used < 64:
                # Lv 50 Phase: ~68-72% Offense / ~28-32% Defense
                if is_pure_def and def_ratio >= 0.36:
                    path_value *= 0.18
                elif is_pure_def and def_ratio < 0.26:
                    path_value *= 3.4
                elif is_off and def_ratio >= 0.28:
                    path_value *= 1.25
            else:
                # Lv 75-95 Endgame Phase: ~62-68% Offense / ~32-38% Defense (true T15+ survivability!)
                if is_pure_def and def_ratio >= 0.42:
                    path_value *= 0.20
                elif is_pure_def and def_ratio < 0.34:
                    path_value *= 4.2

            efficiency = path_value / (d ** 1.15) if d > 0 else 0.0

            if efficiency > best_efficiency:
                best_efficiency = efficiency
                best_target = v
                best_path = path

        if best_target is None or best_efficiency <= 0.1:
            break

        # Append path to allocation
        for node_id in best_path:
            if node_id not in allocated_set:
                allocated_order.append(node_id)
                allocated_set.add(node_id)

    # Ascendancy allocation (<= 8 non-root points)
    asc_nodes: dict[int, dict[str, Any]] = {}
    for nid, nd in nodes.items():
        if nd.get("ascendancy") == ascendancy:
            asc_nodes[nid] = nd

    # Find ascendancy root with deterministic priority:
    # 1. is_ascendancy_start == True
    # 2. exact name match with ascendancy
    # 3. connected to class_start with no stats
    # 4. highest-degree node inside asc_nodes with no stats (preferring non-notable)
    # 5. highest-degree node inside asc_nodes
    asc_root: int | None = None
    if asc_nodes:
        def _asc_degree(nid: int) -> int:
            conns = asc_nodes[nid].get("connections", [])
            return sum(1 for c in conns if int(c) in asc_nodes)

        asc_name_lower = ascendancy.strip().lower()
        # 1. is_ascendancy_start flag
        for nid, nd in asc_nodes.items():
            if bool(nd.get("is_ascendancy_start")):
                asc_root = nid
                break
        # 2. Exact name match
        if asc_root is None:
            for nid, nd in asc_nodes.items():
                if str(nd.get("name") or "").strip().lower() == asc_name_lower:
                    asc_root = nid
                    break
        # 3. Connected to class_start with no stats
        if asc_root is None:
            for nid, nd in asc_nodes.items():
                if class_start in [int(c) for c in (nd.get("connections") or [])] and not nd.get("stats"):
                    asc_root = nid
                    break
        # 4. Highest-degree node inside asc_nodes with no stats (prefer non-notable)
        if asc_root is None:
            no_stat_non_notable = [
                nid for nid, nd in asc_nodes.items()
                if not nd.get("stats") and not nd.get("is_notable")
            ]
            if no_stat_non_notable:
                asc_root = max(no_stat_non_notable, key=_asc_degree)
            else:
                no_stat_any = [nid for nid, nd in asc_nodes.items() if not nd.get("stats")]
                if no_stat_any:
                    asc_root = max(no_stat_any, key=_asc_degree)
        # 5. Fallback: highest-degree node inside asc_nodes
        if asc_root is None:
            asc_root = max(asc_nodes.keys(), key=_asc_degree)

    # Build ascendancy adjacency
    asc_adj: dict[int, list[int]] = {}
    for nid in asc_nodes:
        if nid in excluded_set:
            continue
        nd = asc_nodes[nid]
        conns = nd.get("connections", [])
        asc_adj[nid] = [int(c) for c in conns if int(c) in asc_nodes and int(c) not in excluded_set]

    # Ascendancy allocation (full 8/8 points = 4 major notables + 4 travel smalls)
    asc_order: list[int] = []
    asc_set: set[int] = set()
    asc_notable_scores: dict[int, float] = {}

    if asc_root is not None:
        asc_order = [asc_root]
        asc_set = {asc_root}

        while len(asc_set) - 1 < 8:
            dist, parent = _multi_source_bfs(asc_set, asc_adj, excluded_set)
            rem = 8 - (len(asc_set) - 1)

            best_target: int | None = None
            best_efficiency = 0.0
            best_path: list[int] = []

            for v, d in dist.items():
                if v in asc_set or v in excluded_set:
                    continue
                if d < 1 or d > rem:
                    continue

                nd = asc_nodes.get(v, {})
                if not nd.get("is_notable"):
                    continue

                sc = _score_ascendancy_notable(nd, stat_weights, defense_archetype, dna)
                asc_notable_scores[v] = sc

                path = _reconstruct_path(v, parent, asc_set)
                if not path:
                    continue
                path_value = sum(
                    asc_notable_scores.get(u, _score_ascendancy_notable(asc_nodes.get(u, {}), stat_weights, defense_archetype, dna))
                    if asc_nodes.get(u, {}).get("is_notable")
                    else max(1.0, _score_node(asc_nodes.get(u, {}), stat_weights, defense_archetype))
                    for u in path
                )
                efficiency = path_value / (d ** 1.05) if d > 0 else 0.0

                if efficiency > best_efficiency:
                    best_efficiency = efficiency
                    best_target = v
                    best_path = path

            # Fallback if remaining points cannot reach another notable (e.g. rem == 1)
            if best_target is None:
                best_small: int | None = None
                best_small_sc = -1.0
                for v, d in dist.items():
                    if v in asc_set or v in excluded_set or d != 1:
                        continue
                    sc_s = max(1.0, _score_node(asc_nodes.get(v, {}), stat_weights, defense_archetype))
                    if sc_s > best_small_sc:
                        best_small_sc = sc_s
                        best_small = v
                if best_small is not None:
                    asc_order.append(best_small)
                    asc_set.add(best_small)
                    continue
                break

            for node_id in best_path:
                if node_id not in asc_set:
                    asc_order.append(node_id)
                    asc_set.add(node_id)

    # Progression stages
    stages: dict[str, dict[str, Any]] = {}

    # lv25
    m25 = list(allocated_order[:min(len(allocated_order), 31)])
    a25 = list(asc_order[:min(len(asc_order), 3)])
    stages["lv25"] = {
        "main_nodes": m25,
        "ascendancy_nodes": a25,
        "all_nodes": m25 + a25,
        "main_points": max(0, len(m25) - 1),
        "ascendancy_points": max(0, len(a25) - 1),
    }

    # lv50
    m50 = list(allocated_order[:min(len(allocated_order), 63)])
    a50 = list(asc_order[:min(len(asc_order), 5)])
    stages["lv50"] = {
        "main_nodes": m50,
        "ascendancy_nodes": a50,
        "all_nodes": m50 + a50,
        "main_points": max(0, len(m50) - 1),
        "ascendancy_points": max(0, len(a50) - 1),
    }

    # lv75
    m75 = list(allocated_order[:min(len(allocated_order), 93)])
    a75 = list(asc_order[:min(len(asc_order), 7)])
    stages["lv75"] = {
        "main_nodes": m75,
        "ascendancy_nodes": a75,
        "all_nodes": m75 + a75,
        "main_points": max(0, len(m75) - 1),
        "ascendancy_points": max(0, len(a75) - 1),
    }

    # lv95 (full)
    m95 = list(allocated_order)
    a95 = list(asc_order)
    stages["lv95"] = {
        "main_nodes": m95,
        "ascendancy_nodes": a95,
        "all_nodes": m95 + a95,
        "main_points": max(0, len(m95) - 1),
        "ascendancy_points": max(0, len(a95) - 1),
    }

    # Milestones
    milestones: list[dict[str, Any]] = []
    stage_order = ["lv25", "lv50", "lv75", "lv95"]

    # Build node-to-stage mapping
    node_stage: dict[int, str] = {}
    for stage_name in stage_order:
        stage_data = stages[stage_name]
        for nid in stage_data["main_nodes"]:
            if nid not in node_stage:
                node_stage[nid] = stage_name
        for nid in stage_data["ascendancy_nodes"]:
            if nid not in node_stage:
                node_stage[nid] = stage_name

    # Collect milestones from main tree (skip class_start)
    for nid in allocated_order[1:]:
        nd = nodes.get(nid, {})
        if nd.get("is_notable") or nd.get("is_keystone") or nd.get("is_jewel_socket"):
            kind = "notable"
            if nd.get("is_keystone"):
                kind = "keystone"
            elif nd.get("is_jewel_socket"):
                kind = "socket"

            milestones.append({
                "node_id": nid,
                "name": nd.get("name", ""),
                "kind": kind,
                "stage": node_stage.get(nid, "lv95"),
                "stats": nd.get("stats") or [],
                "score": round(node_scores.get(nid, 0.0), 2),
            })

    # Collect milestones and structured Trial order from ascendancy (skip root)
    ascendancy_order: list[dict[str, Any]] = []
    if asc_root is not None and len(asc_order) > 1:
        trial_idx = 0
        for nid in asc_order[1:]:
            nd = asc_nodes.get(nid, {})
            if nd.get("is_notable"):
                trial_num = trial_idx + 1
                trial_points = min(8, trial_num * 2)
                trial_stage = stage_order[min(trial_idx, 3)]
                sc_val = round(
                    asc_notable_scores.get(
                        nid,
                        _score_ascendancy_notable(nd, stat_weights, defense_archetype, dna),
                    ),
                    2,
                )
                milestones.append({
                    "node_id": nid,
                    "name": nd.get("name", ""),
                    "kind": "ascendancy",
                    "stage": node_stage.get(nid, trial_stage),
                    "stats": list(nd.get("stats") or []),
                    "score": sc_val,
                })
                ascendancy_order.append({
                    "trial": trial_num,
                    "points": trial_points,
                    "node_id": nid,
                    "name": nd.get("name", ""),
                    "stats": list(nd.get("stats") or []),
                    "stage": node_stage.get(nid, trial_stage),
                })
                trial_idx += 1

    # Attribute overrides
    attribute_overrides: dict[str, list[int]] = {"str": [], "dex": [], "int": []}
    attr_nodes = [nid for nid in allocated_order if nodes.get(nid, {}).get("is_attribute")]

    if attr_nodes:
        str_req = attribute_reqs.get("str", 0)
        dex_req = attribute_reqs.get("dex", 0)
        int_req = attribute_reqs.get("int", 0)

        # Default to dominant attribute with balanced secondary floor when >= 12 travel nodes exist
        n_attr = len(attr_nodes)
        if str_req == 0 and dex_req == 0 and int_req == 0:
            if dominant_attribute == "str":
                str_req, dex_req, int_req = 100, 14, 14
            elif dominant_attribute == "dex":
                str_req, dex_req, int_req = 14, 100, 14
            elif dominant_attribute == "int":
                str_req, dex_req, int_req = 14, 14, 100
            else:
                str_req, dex_req, int_req = 100, 14, 14
        elif n_attr >= 12:
            # Ensure non-dominant attributes still get a small playable floor for gear/gem reqs
            floor_w = 12
            if str_req == 0:
                str_req = floor_w
            if dex_req == 0:
                dex_req = floor_w
            if int_req == 0:
                int_req = floor_w

        total_req = str_req + dex_req + int_req
        if total_req > 0:
            str_count = round(len(attr_nodes) * str_req / total_req)
            dex_count = round(len(attr_nodes) * dex_req / total_req)
            int_count = len(attr_nodes) - str_count - dex_count

            # Distribute proportionally (simple round-robin for now)
            idx = 0
            for i in range(str_count):
                if idx < len(attr_nodes):
                    attribute_overrides["str"].append(attr_nodes[idx])
                    idx += 1
            for i in range(dex_count):
                if idx < len(attr_nodes):
                    attribute_overrides["dex"].append(attr_nodes[idx])
                    idx += 1
            for i in range(int_count):
                if idx < len(attr_nodes):
                    attribute_overrides["int"].append(attr_nodes[idx])
                    idx += 1
            # Remaining go to str
            while idx < len(attr_nodes):
                attribute_overrides["str"].append(attr_nodes[idx])
                idx += 1

    # Pinned nodes that were actually included
    pinned_included = sorted(set(int(x) for x in (pinned_nodes or [])) & allocated_set)

    # Compute offense/defense notable balance per progression stage
    sb_arch = "minion" if dna_delivery == "minion" else ("totem" if dna_delivery == "totem" else ("shapeshift" if any("talisman" in str(w).lower() for w in main_wreqs) else ""))
    stage_balance = {
        st_key: _compute_stage_balance(st_val["main_nodes"], nodes, stat_weights, class_start, archetype=sb_arch)
        for st_key, st_val in stages.items()
    }

    # Build result
    result: dict[str, Any] = {
        "class_name": class_name,
        "ascendancy": ascendancy,
        "class_start": class_start,
        "target_level": target_level,
        "main_points_used": len(allocated_order) - 1,
        "ascendancy_points_used": max(0, len(asc_order) - 1),
        "allocated_nodes": allocated_order,
        "ascendancy_nodes": asc_order,
        "ascendancy_order": ascendancy_order,
        "stages": stages,
        "stage_balance": stage_balance,
        "heatmap": heatmap,
        "milestones": milestones,
        "pinned_nodes": pinned_included,
        "excluded_nodes": sorted(excluded_set),
        "attribute_overrides": attribute_overrides,
    }

    return result
