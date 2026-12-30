from collections import deque
from typing import Any

from backend.optimizer.profile import score_stat_lines
from backend.optimizer.recommender import recommend_upgrades
from backend.pob_engine import enrich_with_pob_deltas
from backend.pob_parser import parse_build
from backend.planner.tree_router import _GUARDED_KEYSTONES, _compute_stage_balance, build_stages_and_milestones


def _is_empty_mastery(nd: dict[str, Any]) -> bool:
    return not (nd.get("stats") or []) and str(nd.get("name") or "").strip().lower().endswith("mastery")


def _build_main_adj(nodes_map: dict[str, Any]) -> dict[int, list[int]]:
    """Build undirected adjacency strictly for allocatable non-ascendancy nodes."""
    adj_sets: dict[int, set[int]] = {}
    for nid_str, nd in nodes_map.items():
        if nd.get("ascendancy") or _is_empty_mastery(nd):
            continue
        nid = int(nid_str)
        adj_sets.setdefault(nid, set())
        neighbors = nd.get("connections") or nd.get("out") or nd.get("outgoing") or []
        for n in neighbors:
            nb = int(n)
            nb_node = nodes_map.get(str(nb)) or {}
            if nb_node.get("ascendancy") or _is_empty_mastery(nb_node):
                continue
            adj_sets[nid].add(nb)
            adj_sets.setdefault(nb, set()).add(nid)
    return {k: list(v) for k, v in adj_sets.items()}


def _is_connected(node_ids: set[int], adj: dict[int, list[int]]) -> bool:
    """Standard BFS reachability check within node_ids."""
    if not node_ids:
        return True
    start = next(iter(node_ids))
    visited: set[int] = set()
    queue: deque[int] = deque([start])
    while queue:
        cur = queue.popleft()
        if cur in visited:
            continue
        visited.add(cur)
        for nb in adj.get(cur, []):
            if nb in node_ids and nb not in visited:
                queue.append(nb)
    return visited == node_ids


def _rebuild_stages_connected_full(
    class_start: int,
    main_nodes_set: set[int],
    asc_nodes: list[int],
    nodes_map: dict[str, Any],
    target_level: int,
    prev_order: list[int] | None = None,
    adj: dict[int, list[int]] | None = None,
    stat_weights: dict[str, float] | None = None,
    defense_archetype: str = "",
    delivery: str = "",
    weapon_reqs: list[str] | None = None,
    mechanics: set[str] | None = None,
    prev_asc_order: list[dict[str, Any]] | None = None,
) -> tuple[list[int], dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    """Rebuild progression stages guaranteeing 100% BFS connectivity, offense-first order,
    exact stage point caps (30/62/92), jewel socket milestones, real milestone scores,
    and synced ascendancy_order.
    """
    if adj is None:
        adj = _build_main_adj(nodes_map)
    rank_map = {int(n): i for i, n in enumerate(prev_order or [])}
    ordered_main: list[int] = []
    if class_start in main_nodes_set:
        placed: set[int] = {class_start}
        ordered_main.append(class_start)
        frontier: set[int] = {nb for nb in adj.get(class_start, []) if nb in main_nodes_set and nb not in placed}
        while frontier:
            best = min(frontier, key=lambda n: (rank_map.get(n, 10_000_000), n))
            frontier.remove(best)
            placed.add(best)
            ordered_main.append(best)
            for nb in adj.get(best, []):
                if nb in main_nodes_set and nb not in placed:
                    frontier.add(nb)
        for n in sorted(main_nodes_set - placed):
            ordered_main.append(n)
    else:
        ordered_main = sorted(main_nodes_set)

    stages, milestones, ascendancy_order = build_stages_and_milestones(
        ordered_main=ordered_main,
        asc_order=asc_nodes,
        nodes_map=nodes_map,
        stat_weights=stat_weights or {},
        defense_archetype=defense_archetype,
        delivery=delivery,
        weapon_reqs=weapon_reqs,
        mechanics=mechanics,
        prev_asc_order=prev_asc_order,
    )
    return ordered_main, stages, milestones, ascendancy_order


def _rebuild_stages_connected(
    class_start: int,
    main_nodes_set: set[int],
    asc_nodes: list[int],
    nodes_map: dict[str, Any],
    target_level: int,
    prev_order: list[int] | None = None,
    adj: dict[int, list[int]] | None = None,
    stat_weights: dict[str, float] | None = None,
    defense_archetype: str = "",
    delivery: str = "",
    weapon_reqs: list[str] | None = None,
    mechanics: set[str] | None = None,
    prev_asc_order: list[dict[str, Any]] | None = None,
) -> tuple[list[int], dict[str, Any], list[dict[str, Any]]]:
    """Backwards-compatible 3-tuple wrapper around _rebuild_stages_connected_full."""
    ordered_main, stages, milestones, _ = _rebuild_stages_connected_full(
        class_start=class_start,
        main_nodes_set=main_nodes_set,
        asc_nodes=asc_nodes,
        nodes_map=nodes_map,
        target_level=target_level,
        prev_order=prev_order,
        adj=adj,
        stat_weights=stat_weights,
        defense_archetype=defense_archetype,
        delivery=delivery,
        weapon_reqs=weapon_reqs,
        mechanics=mechanics,
        prev_asc_order=prev_asc_order,
    )
    return ordered_main, stages, milestones


def refine_route_with_pob2(
    main_skill_entry: dict[str, Any],
    support_entries: list[dict[str, Any]],
    secondary_entries: list[dict[str, Any]],
    dna_result: dict[str, Any],
    route: dict[str, Any],
    compiled_data: dict[str, Any],
    economy_index: Any,
    engine: Any,
    xml_builder: Any,
    mode: str = "balanced",
    max_rounds: int = 6,
) -> dict[str, Any]:
    """
    PoB2-verified auto-optimization loop that refines a Skill Planner's passive route
    using the exact same recommend_upgrades + enrich_with_pob_deltas engine as Optimizer mode.
    """
    # Step 1: Early return if engine unavailable
    if engine is None or not getattr(engine, "available", False):
        return {
            "route": route,
            "xml": xml_builder(route),
            "pob_baseline": None,
            "optimization_summary": {
                "rounds": 0,
                "swaps_applied": 0,
                "initial_dps": 0.0,
                "final_dps": 0.0,
                "dps_gain_pct": 0.0,
                "pob_optimized": False,
            },
        }

    # Step 2: Extract tree data
    tree = compiled_data["tree"]
    nodes_map = tree["nodes"]
    adj = _build_main_adj(nodes_map)

    # Step 3: Extract route components
    class_start = int(route["class_start"])
    pinned_set = {int(x) for x in (route.get("pinned_nodes") or [])}
    excluded_set = {int(x) for x in (route.get("excluded_nodes") or [])}
    asc_nodes = [int(x) for x in (route.get("ascendancy_nodes") or [])]

    # Step 4: Current main allocated nodes (non-ascendancy)
    current_main = {
        int(x) for x in (route.get("allocated_nodes") or [])
        if not (nodes_map.get(str(int(x))) or {}).get("ascendancy")
    }
    current_main.add(class_start)

    # Step 5: DNA context
    dna = dna_result.get("dna") or {}
    def_arch = str(dna.get("defense_archetype") or "")
    playstyle = str(dna.get("playstyle") or "auto")
    dts = [str(d).lower() for d in (dna.get("damage_types") or [])]

    def _allowed_keystone(nid: int) -> bool:
        nd = nodes_map.get(str(nid)) or {}
        if not nd.get("is_keystone"):
            return True
        if nid in pinned_set:
            return True
        name_lower = str(nd.get("name", "")).lower()
        if name_lower == "chaos inoculation":
            return def_arch == "es_ci"
        if name_lower == "mind over matter":
            return playstyle == "mana_stack"
        if name_lower == "avatar of fire":
            return dts == ["fire"]
        # Check against _GUARDED_KEYSTONES
        if name_lower in _GUARDED_KEYSTONES:
            return False
        return True

    # Step 6: Score gain helper
    def _score_gain(item: dict[str, Any]) -> float:
        dps = float(item.get("dps_pct") or 0.0)
        ehp = float(item.get("ehp_pct") or 0.0)
        if mode == "dps":
            return dps
        elif mode == "defense":
            return ehp
        else:
            return dps + 0.8 * ehp

    # Step 7: Optimization loop
    swaps_applied = 0
    rounds_run = 0
    initial_dps = 0.0
    initial_ehp = 0.0
    final_baseline: dict[str, Any] | None = None
    final_dps = 0.0

    prev_order: list[int] = [int(x) for x in (route.get("allocated_nodes") or [])]
    stat_weights = dict((dna_result.get("dna") or {}).get("stat_weights") or {})
    delivery = str(dna.get("delivery") or "").lower()
    weapon_reqs = list(dna.get("weapon_requirements") or main_skill_entry.get("weapon_requirements") or [])
    mechanics_set = {str(m).lower() for m in (dna.get("mechanics") or [])}
    score_arch = "minion" if delivery == "minion" else ("totem" if delivery == "totem" else ("shapeshift" if any("talisman" in str(w).lower() for w in weapon_reqs) else ""))
    prev_asc_order = list(route.get("ascendancy_order") or [])
    for r in range(1, max_rounds + 1):
        # Rebuild cur_route with current_main preserving offense-first progression order
        cur_route = dict(route)
        ordered_main, stages, milestones, asc_ord_cur = _rebuild_stages_connected_full(
            class_start, current_main, asc_nodes, nodes_map, 95, prev_order=prev_order, adj=adj,
            stat_weights=stat_weights, defense_archetype=def_arch, delivery=delivery,
            weapon_reqs=weapon_reqs, mechanics=mechanics_set, prev_asc_order=prev_asc_order,
        )
        prev_order = ordered_main
        cur_route["allocated_nodes"] = ordered_main
        cur_route["stages"] = stages
        cur_route["milestones"] = milestones
        cur_route["ascendancy_order"] = asc_ord_cur

        xml = xml_builder(cur_route)
        parsed = parse_build(xml)
        opt = recommend_upgrades(
            parsed, compiled_data, economy_index, mode=mode, max_budget_div=None, max_hops=3
        )
        baseline = enrich_with_pob_deltas(xml, opt, compiled_data, mode, engine)

        if r == 1:
            initial_dps = float((baseline or {}).get("dps") or 0.0)
            initial_ehp = float((baseline or {}).get("ehp") or 0.0)

        final_baseline = baseline
        rounds_run = r

        # Try best swap from passive_swaps
        add_path_map: dict[int, set[int]] = {
            int(a["node_id"]): {int(p) for p in (a.get("path_node_ids") or [a["node_id"]])}
            for a in (opt.get("passive_additions") or [])
        }

        swap_found = False
        for sw in (opt.get("passive_swaps") or []):
            if _score_gain(sw) <= 0.25:
                continue

            drop_nodes_raw = sw.get("drop_nodes") or []
            drop_ids = {
                int(x["node_id"]) if isinstance(x, dict) else int(x)
                for x in drop_nodes_raw
            }
            if not drop_ids:
                drop_ids = {int(x) for x in (sw.get("drop_node_ids") or sw.get("drop_ids") or [])}
            add_ids: set[int] = set()
            if sw.get("add_node_id") is not None:
                add_ids.add(int(sw["add_node_id"]))
            else:
                add_ids = {int(x) for x in (sw.get("add_node_ids") or sw.get("add_ids") or [])}
            if not drop_ids or not add_ids:
                continue

            # Check drop_ids disjoint from class_start and pinned_set
            if drop_ids & ({class_start} | pinned_set):
                continue

            # Protect pure defense notables from being stripped into glass-cannon builds in balanced/defense mode
            if mode != "dps" and stat_weights and float(sw.get("ehp_pct") or 0.0) < -0.5:
                drops_pure_def = False
                for did in drop_ids:
                    dnd = nodes_map.get(str(did)) or {}
                    if dnd.get("is_notable") or dnd.get("is_keystone"):
                        d_res = score_stat_lines(dnd.get("stats") or [], stat_weights, archetype=score_arch)
                        if float(d_res["defense"]) > 0 and float(d_res["offense"]) <= float(d_res["defense"]) * 0.35:
                            drops_pure_def = True
                            break
                if drops_pure_def:
                    continue

            # Build add_path preferring sw["add_path_ids"], then add_path_map, then {aid}
            add_path: set[int] = set()
            sw_path = sw.get("add_path_ids") or []
            if sw_path:
                add_path |= {int(p) for p in sw_path}
            for aid in add_ids:
                if not sw_path:
                    if aid in add_path_map:
                        add_path |= add_path_map[aid]
                    else:
                        add_path.add(aid)

            # Check none in add_path is excluded, fails keystone check, or is ascendancy
            valid = True
            for nid in add_path:
                if nid in excluded_set:
                    valid = False
                    break
                if not _allowed_keystone(nid):
                    valid = False
                    break
                if (nodes_map.get(str(nid)) or {}).get("ascendancy"):
                    valid = False
                    break
            if not valid:
                continue

            # Check connectivity
            candidate = (current_main - drop_ids) | add_path
            if not _is_connected(candidate, adj):
                continue

            # Apply swap
            current_main = candidate
            swaps_applied += 1
            swap_found = True
            break

        if swap_found:
            continue

        # Fallback: try top passive_additions (sorted by gain) instead of giving up on #1 alone!
        fallback_found = False
        # Build prioritized leaf-safe removal pool: harmful first, then verified dead notables, then optimizer removals, then zero-impact small nodes
        removal_entries: list[tuple[int, float, int]] = []
        seen_rem: set[int] = set()
        dead_notable_ids: set[int] = set()
        for rem in (opt.get("passive_removals") or []):
            rid = int(rem.get("node_id") or rem.get("id") or 0)
            if rid == 0 or rid == class_start or rid in pinned_set or rid in seen_rem:
                continue
            r_dps = float(rem.get("dps_pct") or 0.0)
            r_ehp = float(rem.get("ehp_pct") or 0.0)
            r_comp = r_dps + 0.8 * r_ehp
            is_verified = bool(rem.get("pob_verified"))
            is_harmful = is_verified and r_comp > 0.05
            is_verified_dead = is_verified and abs(r_dps) < 0.05 and abs(r_ehp) < 0.05
            rnd = nodes_map.get(str(rid)) or {}
            if is_verified_dead and rnd.get("is_notable") and not rnd.get("ascendancy"):
                dead_notable_ids.add(rid)
            if mode != "dps" and stat_weights and not is_verified_dead and not is_harmful:
                if rnd.get("is_notable") or rnd.get("is_keystone"):
                    r_res = score_stat_lines(rnd.get("stats") or [], stat_weights, archetype=score_arch)
                    if float(r_res["defense"]) > 0 and float(r_res["offense"]) <= float(r_res["defense"]) * 0.35:
                        continue
            seen_rem.add(rid)
            # Tier 0: harmful (removal gains DPS/EHP), Tier 1: verified dead notable, Tier 2: other optimizer removal
            tier = 0 if is_harmful else (1 if rid in dead_notable_ids else 2)
            removal_entries.append((tier, -r_comp, rid))

        removal_entries.sort(key=lambda x: (x[0], x[1]))
        removal_candidates: list[int] = [rid for _, _, rid in removal_entries]

        min_add_gain = 0.15 if dead_notable_ids else 0.5
        candidate_additions: list[tuple[float, dict[str, Any]]] = []
        for ad in (opt.get("passive_additions") or []):
            gain = _score_gain(ad)
            pts = int(ad.get("points_needed") or ad.get("pts") or ad.get("passive_points") or 1)
            if gain <= min_add_gain or pts > 4:
                continue
            add_ids_chk = {int(x) for x in (ad.get("path_node_ids") or ad.get("node_ids") or [ad.get("node_id")])}
            valid = True
            for nid in add_ids_chk:
                if nid in excluded_set or not _allowed_keystone(nid) or (nodes_map.get(str(nid)) or {}).get("ascendancy"):
                    valid = False
                    break
            if valid:
                candidate_additions.append((gain, ad))

        candidate_additions.sort(key=lambda x: x[0], reverse=True)

        # Append low-scoring non-notable small nodes as iterative peel candidates
        small_peel: list[tuple[float, int]] = []
        for nid in current_main:
            if nid == class_start or nid in pinned_set or nid in seen_rem:
                continue
            rnd = nodes_map.get(str(nid)) or {}
            if rnd.get("is_notable") or rnd.get("is_keystone") or rnd.get("is_jewel_socket"):
                continue
            s_tot = float(score_stat_lines(rnd.get("stats") or [], stat_weights, archetype=score_arch)["total"]) if stat_weights else 0.0
            small_peel.append((s_tot, nid))
        small_peel.sort(key=lambda x: x[0])
        for _, nid in small_peel[:24]:
            removal_candidates.append(nid)

        for _, cand_add in candidate_additions[:8]:
            add_ids = {int(x) for x in (cand_add.get("path_node_ids") or cand_add.get("node_ids") or [cand_add.get("node_id")])}
            new_only = add_ids - current_main
            pts = len(new_only) if new_only else int(cand_add.get("points_needed") or 1)

            # Iterative branch-peeling: removing leaf A may unlock leaf B on the next pass!
            cand_main = set(current_main) | add_ids
            removed_count = 0
            while removed_count < pts:
                peeled_one = False
                for rid in removal_candidates:
                    if rid not in cand_main or rid in add_ids:
                        continue
                    test_main = cand_main - {rid}
                    if _is_connected(test_main, adj):
                        cand_main = test_main
                        removed_count += 1
                        peeled_one = True
                        break
                if not peeled_one:
                    break

            if removed_count < pts:
                continue

            cand_route = dict(route)
            cand_route["allocated_nodes"] = sorted(cand_main)
            cand_ordered, cand_stages, cand_milestones, _ = _rebuild_stages_connected_full(
                class_start, cand_main, asc_nodes, nodes_map, 95,
                stat_weights=stat_weights, defense_archetype=def_arch, delivery=delivery,
                weapon_reqs=weapon_reqs, mechanics=mechanics_set, prev_asc_order=prev_asc_order,
            )
            cand_route["allocated_nodes"] = cand_ordered
            cand_route["stages"] = cand_stages
            cand_route["milestones"] = cand_milestones
            cand_xml = xml_builder(cand_route)

            try:
                cand_eval = engine.evaluate(cand_xml, {})
                cand_base = (cand_eval or {}).get("baseline") if isinstance(cand_eval, dict) else {}
                cand_dps = float((cand_base or {}).get("dps") or 0.0)
                current_dps = float((final_baseline or {}).get("dps") or 0.0)
                current_ehp = float((final_baseline or {}).get("ehp") or 0.0)
                cand_ehp = float((cand_base or {}).get("ehp") or 0.0)
                dps_pct = ((cand_dps - current_dps) / current_dps * 100.0) if current_dps > 0 else 0.0
                ehp_pct = ((cand_ehp - current_ehp) / current_ehp * 100.0) if current_ehp > 0 else 0.0
                if mode == "dps":
                    improved = dps_pct > 0.2
                elif mode == "defense":
                    improved = ehp_pct > 0.2 and dps_pct >= -1.0
                else:
                    min_ehp = -2.0 if dps_pct >= 3.0 else -0.5
                    improved = (dps_pct + 0.8 * ehp_pct) > 0.3 and ehp_pct >= min_ehp
                if improved:
                    current_main = cand_main
                    swaps_applied += 1
                    fallback_found = True
                    break
            except Exception:
                pass

        if fallback_found:
            continue

        # Nothing improved, break
        break

    # Step 8: Rebuild final route preserving offense-first progression order + stage_balance
    ordered_main, stages, milestones, final_asc_order = _rebuild_stages_connected_full(
        class_start, current_main, asc_nodes, nodes_map, 95, prev_order=prev_order, adj=adj,
        stat_weights=stat_weights, defense_archetype=def_arch, delivery=delivery,
        weapon_reqs=weapon_reqs, mechanics=mechanics_set, prev_asc_order=prev_asc_order,
    )
    updated_route = dict(route)
    updated_route["allocated_nodes"] = ordered_main
    updated_route["ascendancy_nodes"] = list(asc_nodes)
    updated_route["ascendancy_points_used"] = max(0, len(asc_nodes) - 1)
    updated_route["ascendancy_order"] = final_asc_order
    updated_route["stages"] = stages
    updated_route["milestones"] = milestones
    updated_route["stage_balance"] = {
        st_key: _compute_stage_balance(st_val["main_nodes"], nodes_map, stat_weights, class_start, archetype=score_arch)
        for st_key, st_val in stages.items()
    }
    final_xml = xml_builder(updated_route)

    if swaps_applied > 0:
        try:
            final_eval = engine.evaluate(final_xml, {})
            if isinstance(final_eval, dict) and isinstance(final_eval.get("baseline"), dict):
                final_baseline = final_eval["baseline"]
            final_dps = float((final_baseline or {}).get("dps") or 0.0)
        except Exception:
            pass

    # Step 9: Return result
    initial_dps_val = float((final_baseline or {}).get("dps") or 0.0) if swaps_applied == 0 else initial_dps
    final_dps_val = final_dps if swaps_applied > 0 else float((final_baseline or {}).get("dps") or 0.0)

    if initial_dps > 0:
        dps_gain_pct = round(((final_dps_val - initial_dps) / initial_dps * 100.0), 2)
    else:
        dps_gain_pct = 0.0

    final_ehp_val = float((final_baseline or {}).get("ehp") or 0.0)
    if initial_ehp > 0:
        ehp_gain_pct = round(((final_ehp_val - initial_ehp) / initial_ehp * 100.0), 2)
    else:
        ehp_gain_pct = 0.0

    return {
        "route": updated_route,
        "xml": final_xml,
        "pob_baseline": final_baseline,
        "optimization_summary": {
            "rounds": rounds_run,
            "swaps_applied": swaps_applied,
            "initial_dps": round(initial_dps, 1),
            "final_dps": round(final_dps_val, 1),
            "dps_gain_pct": dps_gain_pct,
            "initial_ehp": round(initial_ehp, 1),
            "final_ehp": round(final_ehp_val, 1),
            "ehp_gain_pct": ehp_gain_pct,
            "pob_optimized": True,
        },
    }
