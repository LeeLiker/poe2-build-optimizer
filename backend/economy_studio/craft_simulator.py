"""Path of Exile 2 Item Craft Coach v2 — pool odds, simulator, diff & recombinator."""

from __future__ import annotations

from collections import Counter
import random
from typing import Any

from backend.pob_data.affix_compiler import (
    get_base_info,
    get_legal_mods_for_base,
    normalize_stat_template,
    roll_mod_line,
)

SUPPORTED_ACTIONS: frozenset[str] = frozenset({
    "exalt",
    "sinistral_exalt",
    "dextral_exalt",
    "chaos",
    "whittling",
    "fracture",
    "annul",
    "sinistral_annul",
    "dextral_annul",
    "vaal",
})


def _ex_per_div(economy_index: Any) -> float:
    snap = getattr(economy_index, "_snap", None) or {}
    rates = snap.get("rates") or {}
    val = float(rates.get("ex_per_div", 360.0) or 360.0)
    return val if val > 0 else 360.0


def _price_ex(economy_index: Any, name: str, fallback: float = 0.0) -> float:
    from backend.economy_studio.item_craft_coach import _get_currency_info

    info = _get_currency_info(economy_index, name, fallback)
    return float(info.get("price_ex", fallback) or fallback)


def _mod_weight(mod: dict[str, Any], base_tags: set[str]) -> float:
    wkeys = mod.get("wk") or []
    wvals = mod.get("wv") or []
    for wk, wv in zip(wkeys, wvals):
        if wk in base_tags:
            try:
                w = float(wv)
                return max(0.0, w)
            except (TypeError, ValueError):
                return 1000.0
    return 1000.0


def _pool_weights(pool: list[dict[str, Any]], base_tags: set[str]) -> list[tuple[dict[str, Any], float]]:
    weighted = [(m, _mod_weight(m, base_tags)) for m in pool]
    pos = [(m, w) for m, w in weighted if w > 0]
    if pos:
        return pos
    return [(m, 1000.0) for m in pool]


def _matches_target(mod: dict[str, Any], targets: list[dict[str, Any]]) -> bool:
    keywords: list[str] = []
    for t in targets:
        keywords.extend(str(kw).lower() for kw in (t.get("keywords") or []))
    if not keywords:
        return False
    for line in mod.get("lines") or ():
        low = str(line).lower()
        if any(kw in low for kw in keywords):
            return True
    return False


def _is_dead_pool_mod(mod: dict[str, Any], archetype: str) -> bool:
    from backend.economy_studio.item_craft_coach import _DEAD_KEYWORDS

    for line in mod.get("lines") or ():
        low = str(line).lower()
        if any(kw in low for kw in _DEAD_KEYWORDS):
            return True
        if archetype in ("spell_es", "minion") and "accuracy" in low:
            return True
    return False


def _group_max_levels(pool: list[dict[str, Any]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for m in pool:
        grp = str(m.get("group") or m.get("id") or "")
        lvl = int(m.get("level") or 1)
        if grp and lvl > out.get(grp, 0):
            out[grp] = lvl
    return out


def _is_keeper_pool_mod(
    mod: dict[str, Any],
    targets: list[dict[str, Any]],
    grp_max: dict[str, int],
    eff_ilvl: int,
    archetype: str,
) -> bool:
    if _is_dead_pool_mod(mod, archetype):
        return False
    if not _matches_target(mod, targets):
        return False
    grp = str(mod.get("group") or mod.get("id") or "")
    mlvl = int(mod.get("level") or 1)
    best = int(grp_max.get(grp) or mlvl)
    if eff_ilvl >= 65:
        return mlvl >= max(best - 18, 55)
    return mlvl >= max(best - 10, 1)


def _existing_groups(parsed: dict[str, Any]) -> set[str]:
    return {
        str(m.get("group") or "")
        for m in (parsed.get("analyzed_mods") or [])
        if m.get("group")
    }


def _primary_line(mod: dict[str, Any]) -> str:
    lines = mod.get("lines") or []
    return str(lines[0]) if lines else str(mod.get("affix") or mod.get("id") or "Unknown Mod")


def _tier_summary(pool: list[dict[str, Any]], targets: list[dict[str, Any]], base_tags: set[str]) -> list[dict[str, Any]]:
    wp = _pool_weights(pool, base_tags)
    total_w = sum(w for _, w in wp) or 1.0
    rows: list[dict[str, Any]] = []
    seen_groups: set[str] = set()
    # Target-matching mods first, highest ilvl first, then highest weight
    ordered = sorted(
        wp,
        key=lambda item: (
            1 if _matches_target(item[0], targets) else 0,
            int(item[0].get("level") or 0),
            item[1],
        ),
        reverse=True,
    )
    for m, w in ordered:
        grp = str(m.get("group") or m.get("id") or "")
        if grp in seen_groups:
            continue
        seen_groups.add(grp)
        rows.append({
            "line": _primary_line(m),
            "tier_ilvl": int(m.get("level") or 1),
            "prob_pct": round((w / total_w) * 100.0, 2),
            "matches_target": _matches_target(m, targets),
        })
        if len(rows) >= 5:
            break
    return rows


def compute_pool_odds(
    parsed: dict[str, Any],
    target_info: dict[str, Any],
    affix_data: dict[str, Any] | None,
    economy_index: Any,
) -> dict[str, Any]:
    """Compute real tag-weighted affix pool odds, expected EV cost, and ilvl breakpoints."""
    base_type = str(parsed.get("base_type") or "")
    slot = str(parsed.get("slot") or "Weapon 1")
    ilvl = int(parsed.get("item_level") or 0)
    eff_ilvl = max(ilvl, 1)

    base_info = get_base_info(affix_data, base_type) if affix_data else None
    base_tags = set((base_info or {}).get("tags") or [])

    if affix_data:
        pre_cur, suf_cur = get_legal_mods_for_base(affix_data, base_type, slot, max_ilvl=eff_ilvl)
        pre_82, suf_82 = get_legal_mods_for_base(affix_data, base_type, slot, max_ilvl=82)
    else:
        pre_cur, suf_cur, pre_82, suf_82 = [], [], [], []

    existing_groups = _existing_groups(parsed)
    existing_templates = {
        normalize_stat_template(str(m.get("text") or ""))
        for m in (parsed.get("analyzed_mods") or [])
        if m.get("text")
    }

    def _filter_existing(pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in pool:
            grp = str(m.get("group") or "")
            if grp and grp in existing_groups:
                continue
            tmpl = normalize_stat_template(_primary_line(m))
            if tmpl and tmpl in existing_templates:
                continue
            mlines = [normalize_stat_template(str(cl)) for cl in (m.get("lines") or ()) if str(cl).strip()]
            if mlines and any(cl in existing_templates for cl in mlines):
                continue
            out.append(m)
        return out

    pre_cur = _filter_existing(pre_cur)
    suf_cur = _filter_existing(suf_cur)
    pre_82 = _filter_existing(pre_82)
    suf_82 = _filter_existing(suf_82)

    t_pre = target_info.get("target_prefixes") or []
    t_suf = target_info.get("target_suffixes") or []
    arch = str(target_info.get("archetype") or "")
    pre_grp_max = _group_max_levels(pre_cur)
    suf_grp_max = _group_max_levels(suf_cur)

    def _hit_pct(pool: list[dict[str, Any]], targets: list[dict[str, Any]], grp_max: dict[str, int] | None = None) -> float:
        wp = _pool_weights(pool, base_tags)
        total_w = sum(w for _, w in wp)
        if total_w <= 0:
            return 0.0
        if grp_max is not None:
            hit_w = sum(w for m, w in wp if _is_keeper_pool_mod(m, targets, grp_max, eff_ilvl, arch))
        else:
            hit_w = sum(w for m, w in wp if _matches_target(m, targets))
        return round((hit_w / total_w) * 100.0, 1)

    open_pre_hit = _hit_pct(pre_cur, t_pre, pre_grp_max)
    open_suf_hit = _hit_pct(suf_cur, t_suf, suf_grp_max)
    any_pre_hit = _hit_pct(pre_cur, t_pre, None)
    any_suf_hit = _hit_pct(suf_cur, t_suf, None)
    exp_pre_att = round(100.0 / open_pre_hit, 1) if open_pre_hit > 0 else None
    exp_suf_att = round(100.0 / open_suf_hit, 1) if open_suf_hit > 0 else None

    open_p = int(parsed.get("open_prefixes") if parsed.get("open_prefixes") is not None else max(0, 3 - int(parsed.get("prefix_count") or 0)))
    open_s = int(parsed.get("open_suffixes") if parsed.get("open_suffixes") is not None else max(0, 3 - int(parsed.get("suffix_count") or 0)))

    exalt_p = _price_ex(economy_index, "Exalted Orb", 1.0)
    sin_p = _price_ex(economy_index, "Omen of Sinistral Exaltation", 16.5)
    dex_p = _price_ex(economy_index, "Omen of Dextral Exaltation", 11.1)
    whittle_p = _price_ex(economy_index, "Omen of Whittling", 1809.3)
    chaos_p = _price_ex(economy_index, "Chaos Orb", 15.7)
    epd = _ex_per_div(economy_index)

    expected_ev_cost_ex = 0.0
    if open_p > 0 and exp_pre_att:
        expected_ev_cost_ex = min(exp_pre_att, 25.0) * (sin_p + exalt_p)
    elif open_s > 0 and exp_suf_att:
        expected_ev_cost_ex = min(exp_suf_att, 25.0) * (dex_p + exalt_p)
    elif open_p == 0 and open_s == 0:
        dead_mods = [m for m in (parsed.get("analyzed_mods") or []) if m.get("quality") == "dead"]
        if dead_mods:
            est_att = min(max(exp_pre_att or exp_suf_att or 4.0, 1.0), 10.0)
            expected_ev_cost_ex = est_att * (whittle_p + chaos_p)

    # ilvl breakpoints vs ilvl 82 endgame cap
    locked_by_group: dict[str, dict[str, Any]] = {}
    unlocked_groups: set[str] = set()
    for pool, targets in ((pre_82, t_pre), (suf_82, t_suf)):
        for m in pool:
            if not _matches_target(m, targets):
                continue
            grp = str(m.get("group") or m.get("id") or "")
            mlvl = int(m.get("level") or 1)
            if mlvl > eff_ilvl:
                cur_locked = locked_by_group.get(grp)
                if cur_locked is None or mlvl > cur_locked["required_ilvl"]:
                    locked_by_group[grp] = {
                        "stat": _primary_line(m),
                        "required_ilvl": mlvl,
                        "deficit": mlvl - eff_ilvl,
                    }
            elif mlvl >= 65:
                unlocked_groups.add(grp)

    locked_t1_mods = sorted(
        locked_by_group.values(),
        key=lambda r: (-int(r["required_ilvl"]), str(r["stat"])),
    )[:6]

    if not locked_t1_mods:
        for t in (t_pre + t_suf):
            req = int(t.get("min_ilvl") or 0)
            if req > eff_ilvl:
                locked_t1_mods.append({
                    "stat": str(t.get("stat") or ""),
                    "required_ilvl": req,
                    "deficit": req - eff_ilvl,
                })
        locked_t1_mods = locked_t1_mods[:6]

    if locked_t1_mods:
        top_req = max(int(r["required_ilvl"]) for r in locked_t1_mods)
        bp_note = (
            f"ilvl {eff_ilvl} locks {len(locked_t1_mods)} top target tier(s) "
            f"(upgrade to an ilvl {top_req}+ base to unlock full T1 rolls)."
        )
    else:
        bp_note = f"ilvl {eff_ilvl} unlocks all endgame T1 target affixes for this slot."

    return {
        "open_prefix_hit_pct": open_pre_hit,
        "open_suffix_hit_pct": open_suf_hit,
        "any_tier_prefix_hit_pct": any_pre_hit,
        "any_tier_suffix_hit_pct": any_suf_hit,
        "expected_prefix_attempts": exp_pre_att,
        "expected_suffix_attempts": exp_suf_att,
        "expected_ev_cost_ex": round(expected_ev_cost_ex, 2),
        "expected_ev_cost_div": round(expected_ev_cost_ex / epd, 2) if epd > 0 else 0.0,
        "top_possible_prefixes": _tier_summary(pre_cur, t_pre, base_tags),
        "top_possible_suffixes": _tier_summary(suf_cur, t_suf, base_tags),
        "ilvl_breakpoints": {
            "item_level": ilvl,
            "max_possible_ilvl": 82,
            "locked_t1_mods": locked_t1_mods,
            "unlocked_t1_count": len(unlocked_groups),
            "note": bp_note,
        },
        "prefix_pool_count": len(pre_cur),
        "suffix_pool_count": len(suf_cur),
    }


def compute_advanced_options(parsed: dict[str, Any], economy_index: Any) -> dict[str, Any]:
    """Evaluate Fracturing Orb EV and directional Annulment vs Omen of Whittling."""
    epd = _ex_per_div(economy_index)
    mods = list(parsed.get("analyzed_mods") or [])
    corrupted = bool(parsed.get("corrupted"))
    rarity = str(parsed.get("rarity") or "")
    has_fracture = any(bool(m.get("fractured")) for m in mods)

    if rarity != "Rare":
        fracture_ev: dict[str, Any] = {"available": False, "reason": "Fracturing Orb requires a Rare item."}
    elif corrupted:
        fracture_ev = {"available": False, "reason": "Corrupted items cannot be fractured."}
    elif has_fracture:
        fracture_ev = {"available": False, "reason": "Item already has a fractured modifier."}
    elif len(mods) < 4:
        fracture_ev = {"available": False, "reason": "PoE 2 Fracturing Orb requires at least 4 explicit modifiers."}
    else:
        frac_ex = _price_ex(economy_index, "Fracturing Orb", 1120.0)
        frac_div = round(frac_ex / epd, 2) if epd > 0 else 0.0
        keepers = [m for m in mods if m.get("quality") == "keeper"]
        total_mods = len(mods)
        hit_pct = round((len(keepers) / total_mods) * 100.0, 1) if total_mods > 0 else 0.0
        exp_div = round(frac_div / (len(keepers) / total_mods), 2) if keepers else 0.0
        if len(keepers) >= 2:
            verdict = "CONSIDER FRACTURING"
        elif len(keepers) == 1:
            verdict = "HIGH RISK — 1-IN-4 GAMBLE"
        else:
            verdict = "DO NOT FRACTURE"
        fracture_ev = {
            "available": True,
            "keeper_count": len(keepers),
            "total_mods": total_mods,
            "hit_chance_pct": hit_pct,
            "orb_cost_ex": round(frac_ex, 2),
            "orb_cost_div": frac_div,
            "expected_cost_div": exp_div,
            "target_mods": [str(m.get("text") or "") for m in keepers],
            "verdict": verdict,
        }

    whittle_ex = _price_ex(economy_index, "Omen of Whittling", 1809.3) + _price_ex(economy_index, "Chaos Orb", 15.7)
    annul_orb_ex = _price_ex(economy_index, "Orb of Annulment", 35.0)
    sin_annul_ex = _price_ex(economy_index, "Omen of Sinistral Annulment", 900.0)
    dex_annul_ex = _price_ex(economy_index, "Omen of Dextral Annulment", 850.0)
    erasure_ex = _price_ex(economy_index, "Omen of Erasure", 1650.0)

    prefix_mods = [m for m in mods if m.get("mod_type") == "Prefix" and not m.get("fractured")]
    suffix_mods = [m for m in mods if m.get("mod_type") == "Suffix" and not m.get("fractured")]
    non_frac_mods = [m for m in mods if not m.get("fractured")]

    annul_options: list[dict[str, Any]] = []
    if not corrupted and len(non_frac_mods) >= 2:
        if prefix_mods:
            dead_p = sum(1 for m in prefix_mods if m.get("quality") == "dead")
            c_ex = round(sin_annul_ex + annul_orb_ex, 2)
            annul_options.append({
                "name": "Omen of Sinistral Annulment + Annul",
                "cost_ex": c_ex,
                "cost_div": round(c_ex / epd, 2) if epd > 0 else 0.0,
                "save_chance_pct": round(((dead_p or 1) / len(prefix_mods)) * 100.0, 1) if dead_p else 0.0,
                "cheaper_than_whittling": c_ex < whittle_ex,
                "note": f"Removes 1 of {len(prefix_mods)} unfractured Prefix(es).",
            })
        if suffix_mods:
            dead_s = sum(1 for m in suffix_mods if m.get("quality") == "dead")
            c_ex = round(dex_annul_ex + annul_orb_ex, 2)
            annul_options.append({
                "name": "Omen of Dextral Annulment + Annul",
                "cost_ex": c_ex,
                "cost_div": round(c_ex / epd, 2) if epd > 0 else 0.0,
                "save_chance_pct": round(((dead_s or 1) / len(suffix_mods)) * 100.0, 1) if dead_s else 0.0,
                "cheaper_than_whittling": c_ex < whittle_ex,
                "note": f"Removes 1 of {len(suffix_mods)} unfractured Suffix(es).",
            })
        if len(non_frac_mods) >= 3:
            lowest = min(non_frac_mods, key=lambda m: int(m.get("ilvl_req") or 99))
            c_ex = round(erasure_ex + annul_orb_ex, 2)
            annul_options.append({
                "name": "Omen of Erasure + Annul",
                "cost_ex": c_ex,
                "cost_div": round(c_ex / epd, 2) if epd > 0 else 0.0,
                "save_chance_pct": 100.0 if lowest.get("quality") == "dead" else 0.0,
                "cheaper_than_whittling": c_ex < whittle_ex,
                "note": f"Removes lowest-ilvl mod ('{lowest.get('text')}') leaving an open slot.",
            })
        lowest = min(non_frac_mods, key=lambda m: int(m.get("ilvl_req") or 99))
        annul_options.append({
            "name": "Omen of Whittling + Chaos",
            "cost_ex": round(whittle_ex, 2),
            "cost_div": round(whittle_ex / epd, 2) if epd > 0 else 0.0,
            "save_chance_pct": 100.0 if lowest.get("quality") == "dead" else 0.0,
            "cheaper_than_whittling": False,
            "note": f"Rerolls lowest-ilvl mod ('{lowest.get('text')}') directly in-place.",
        })

    # PoE 2 1.0 deterministic swaps: Crystallisation + Perfect Essence & Well of Souls Desecration
    sin_cryst_ex = _price_ex(economy_index, "Omen of Sinistral Crystallisation", 62.7)
    dex_cryst_ex = _price_ex(economy_index, "Omen of Dextral Crystallisation", 106.2)
    perf_ess_battle_ex = _price_ex(economy_index, "Perfect Essence of Battle", 35.2)
    perf_ess_haste_ex = _price_ex(economy_index, "Perfect Essence of Haste", 30.7)
    sin_necro_ex = _price_ex(economy_index, "Omen of Sinistral Necromancy", 111.8)
    dex_necro_ex = _price_ex(economy_index, "Omen of Dextral Necromancy", 99.8)
    abyss_echo_ex = _price_ex(economy_index, "Omen of Abyssal Echoes", 830.4)

    cryst_prefix_ex = round(sin_cryst_ex + perf_ess_battle_ex, 2)
    cryst_suffix_ex = round(dex_cryst_ex + perf_ess_haste_ex, 2)
    crystallisation_option: dict[str, Any] = {
        "available": (rarity == "Rare" and not corrupted and len(non_frac_mods) >= 1),
        "prefix_swap_name": "Omen of Sinistral Crystallisation + Perfect Essence",
        "prefix_swap_cost_ex": cryst_prefix_ex,
        "prefix_swap_cost_div": round(cryst_prefix_ex / epd, 2) if epd > 0 else 0.0,
        "suffix_swap_name": "Omen of Dextral Crystallisation + Perfect Essence",
        "suffix_swap_cost_ex": cryst_suffix_ex,
        "suffix_swap_cost_div": round(cryst_suffix_ex / epd, 2) if epd > 0 else 0.0,
        "cheaper_than_whittling": min(cryst_prefix_ex, cryst_suffix_ex) < whittle_ex,
        "note": "PoE 2 1.0 limit: max 1 Essence mod per item. Locks replacement strictly to Prefix or Suffix.",
    }
    desecration_cost_ex = round(min(sin_necro_ex, dex_necro_ex), 2)
    desecration_with_echo_ex = round(desecration_cost_ex + abyss_echo_ex, 2)
    desecration_option: dict[str, Any] = {
        "available": (rarity == "Rare" and not corrupted and len(mods) < 6),
        "sinistral_cost_ex": round(sin_necro_ex, 2),
        "dextral_cost_ex": round(dex_necro_ex, 2),
        "abyssal_echoes_cost_ex": round(abyss_echo_ex, 2),
        "total_cost_div": round(desecration_cost_ex / epd, 2) if epd > 0 else 0.0,
        "with_echo_cost_div": round(desecration_with_echo_ex / epd, 2) if epd > 0 else 0.0,
        "note": "Well of Souls Desecration: targets Prefix (Sinistral) or Suffix (Dextral) mod; pair with Omen of Abyssal Echoes to reroll unveil.",
    }

    return {
        "fracture_ev": fracture_ev,
        "annul_options": annul_options,
        "whittling_cost_ex": round(whittle_ex, 2),
        "crystallisation_option": crystallisation_option,
        "desecration_option": desecration_option,
    }


def _parse_and_grade(item_text: str, affix_data: dict[str, Any] | None, archetype: str) -> tuple[dict[str, Any], dict[str, Any]]:
    from backend.economy_studio.item_craft_coach import (
        _grade_mod,
        parse_clipboard_item,
        recommend_target_affixes,
    )

    parsed = parse_clipboard_item(item_text, affix_data)
    target_info = recommend_target_affixes(parsed["slot"], archetype, parsed["base_type"], affix_data)
    arch = target_info["archetype"]
    t_pre = target_info["target_prefixes"]
    t_suf = target_info["target_suffixes"]
    for m in parsed["analyzed_mods"]:
        pool = t_pre if m["mod_type"] == "Prefix" else t_suf
        m["quality"] = _grade_mod(m, pool, arch)
    return parsed, target_info


def compute_item_diff(
    previous_item_text: str,
    current_item_text: str,
    affix_data: dict[str, Any] | None = None,
    archetype: str = "auto",
) -> dict[str, Any]:
    """Compare two PoE 2 Ctrl+C item snapshots and produce an actionable step verdict."""
    prev, _ = _parse_and_grade(previous_item_text, affix_data, archetype)
    cur, _ = _parse_and_grade(current_item_text, affix_data, archetype)

    prev_mods = list(prev.get("analyzed_mods") or [])
    cur_mods = list(cur.get("analyzed_mods") or [])

    prev_counter = Counter(str(m.get("text") or "") for m in prev_mods)
    cur_counter = Counter(str(m.get("text") or "") for m in cur_mods)

    added_counter = cur_counter - prev_counter
    removed_counter = prev_counter - cur_counter
    unchanged_count = sum((prev_counter & cur_counter).values())

    cur_by_text: dict[str, dict[str, Any]] = {}
    for m in cur_mods:
        cur_by_text.setdefault(str(m.get("text") or ""), m)
    prev_by_text: dict[str, dict[str, Any]] = {}
    for m in prev_mods:
        prev_by_text.setdefault(str(m.get("text") or ""), m)

    added_mods = [
        {
            "text": txt,
            "mod_type": str((cur_by_text.get(txt) or {}).get("mod_type") or "Unknown"),
            "quality": str((cur_by_text.get(txt) or {}).get("quality") or "useful"),
        }
        for txt, cnt in added_counter.items()
        for _ in range(cnt)
    ]
    removed_mods = [
        {
            "text": txt,
            "mod_type": str((prev_by_text.get(txt) or {}).get("mod_type") or "Unknown"),
            "quality": str((prev_by_text.get(txt) or {}).get("quality") or "useful"),
        }
        for txt, cnt in removed_counter.items()
        for _ in range(cnt)
    ]

    prev_keepers = sum(1 for m in prev_mods if m.get("quality") == "keeper")
    cur_keepers = sum(1 for m in cur_mods if m.get("quality") == "keeper")
    prev_dead = sum(1 for m in prev_mods if m.get("quality") == "dead")
    cur_dead = sum(1 for m in cur_mods if m.get("quality") == "dead")
    keeper_delta = cur_keepers - prev_keepers
    dead_delta = cur_dead - prev_dead
    corrupted_now = bool(cur.get("corrupted")) and not bool(prev.get("corrupted"))

    open_total = int(cur.get("open_prefixes") or 0) + int(cur.get("open_suffixes") or 0)
    if corrupted_now or (dead_delta >= 1 and keeper_delta < 0) or (cur_dead >= 2 and dead_delta > 0):
        decision = "BRICKED — ABORT"
    elif (open_total == 0 and cur_dead == 0) or (keeper_delta >= 1 and open_total == 0):
        decision = "STOP & KEEP / SELL"
    else:
        decision = "KEEP GOING"

    if not added_mods and not removed_mods and not corrupted_now:
        summary = "No affix changes detected between snapshots."
    else:
        parts = []
        if added_mods:
            parts.append(f"+{len(added_mods)} mod ({added_mods[0]['quality']})")
        if removed_mods:
            parts.append(f"-{len(removed_mods)} mod ({removed_mods[0]['quality']})")
        if corrupted_now:
            parts.append("Corrupted")
        summary = f"{', '.join(parts)} — Keepers {keeper_delta:+d}, Dead {dead_delta:+d} → {decision}."

    return {
        "added_mods": added_mods,
        "removed_mods": removed_mods,
        "unchanged_count": unchanged_count,
        "keeper_delta": keeper_delta,
        "dead_delta": dead_delta,
        "corrupted_now": corrupted_now,
        "decision": decision,
        "summary": summary,
    }


def _weighted_pick(pool: list[dict[str, Any]], base_tags: set[str], rng: random.Random) -> dict[str, Any] | None:
    if not pool:
        return None
    wp = _pool_weights(pool, base_tags)
    total = sum(w for _, w in wp)
    r = rng.uniform(0.0, total)
    acc = 0.0
    for m, w in wp:
        acc += w
        if r <= acc:
            return m
    return wp[-1][0]


def _rebuild_item_text(
    parsed: dict[str, Any],
    mod_entries: list[tuple[str, bool]],
    corrupted: bool,
) -> str:
    sections: list[str] = []
    header = [
        f"Item Class: {parsed.get('item_class') or parsed.get('slot') or 'Wands'}",
        f"Rarity: {parsed.get('rarity') or 'Rare'}",
    ]
    nm = str(parsed.get("name") or "")
    bt = str(parsed.get("base_type") or "")
    if nm and nm != bt:
        header.append(nm)
    if bt:
        header.append(bt)
    sections.append("\n".join(header))

    meta: list[str] = []
    if int(parsed.get("quality") or 0) > 0:
        meta.append(f"Quality: +{int(parsed['quality'])}%")
    if int(parsed.get("sockets") or 0) > 0:
        meta.append("Sockets: " + " ".join(["S"] * int(parsed["sockets"])))
    if meta:
        sections.append("\n".join(meta))

    sections.append(f"Item Level: {max(int(parsed.get('item_level') or 0), 1)}")

    implicits = parsed.get("implicits") or []
    if implicits:
        sections.append("\n".join(f"{imp} (implicit)" for imp in implicits))

    runes = parsed.get("rune_mods") or []
    if runes:
        sections.append("\n".join(f"{rm} (rune)" for rm in runes))

    if mod_entries:
        sections.append(
            "\n".join(f"{txt} (fractured)" if frac else txt for txt, frac in mod_entries)
        )

    if corrupted:
        sections.append("Corrupted")

    return "\n--------\n".join(sections) + "\n"


def _action_cost_ex(action: str, economy_index: Any) -> float:
    p = lambda nm, fb: _price_ex(economy_index, nm, fb)
    table = {
        "exalt": p("Exalted Orb", 1.0),
        "sinistral_exalt": p("Omen of Sinistral Exaltation", 16.5) + p("Exalted Orb", 1.0),
        "dextral_exalt": p("Omen of Dextral Exaltation", 11.1) + p("Exalted Orb", 1.0),
        "chaos": p("Chaos Orb", 15.7),
        "whittling": p("Omen of Whittling", 1809.3) + p("Chaos Orb", 15.7),
        "fracture": p("Fracturing Orb", 1120.0),
        "annul": p("Orb of Annulment", 35.0),
        "sinistral_annul": p("Omen of Sinistral Annulment", 900.0) + p("Orb of Annulment", 35.0),
        "dextral_annul": p("Omen of Dextral Annulment", 850.0) + p("Orb of Annulment", 35.0),
        "vaal": p("Vaal Orb", 2.5),
    }
    return float(table.get(action, 0.0))


def _format_rolled_mod(mod: dict[str, Any], rng: random.Random) -> str:
    lines = mod.get("lines") or []
    if not lines:
        return str(mod.get("affix") or mod.get("id") or "Rolled Modifier")
    # roll_mod_line fills (min-max) with average roll; randomize slightly with rng
    line = str(lines[0])
    import re
    def _sub_range(match: re.Match[str]) -> str:
        lo, hi = float(match.group(1)), float(match.group(2))
        if lo.is_integer() and hi.is_integer():
            return str(rng.randint(int(lo), int(hi)))
        return f"{rng.uniform(lo, hi):.1f}"
    rolled = re.sub(r"\((\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\)", _sub_range, line)
    if "(" in rolled and ")" in rolled:
        return roll_mod_line(line)
    return rolled


def _fallback_mod(side: str, rng: random.Random) -> dict[str, Any]:
    if side == "Prefix":
        return rng.choice([
            {"group": "_fb_life", "type": "Prefix", "level": 68, "lines": [f"+{rng.randint(60, 95)} to maximum Life"]},
            {"group": "_fb_es", "type": "Prefix", "level": 72, "lines": [f"+{rng.randint(55, 105)} to maximum Energy Shield"]},
            {"group": "_fb_spell", "type": "Prefix", "level": 75, "lines": [f"{rng.randint(55, 95)}% increased Spell Damage"]},
            {"group": "_fb_mana", "type": "Prefix", "level": 62, "lines": [f"+{rng.randint(70, 125)} to maximum Mana"]},
        ])
    return rng.choice([
        {"group": "_fb_fres", "type": "Suffix", "level": 72, "lines": [f"+{rng.randint(28, 42)}% to Fire Resistance"]},
        {"group": "_fb_cres", "type": "Suffix", "level": 72, "lines": [f"+{rng.randint(28, 42)}% to Cold Resistance"]},
        {"group": "_fb_cast", "type": "Suffix", "level": 72, "lines": [f"{rng.randint(15, 24)}% increased Cast Speed"]},
        {"group": "_fb_acc", "type": "Suffix", "level": 12, "lines": [f"+{rng.randint(10, 28)} to Accuracy Rating"]},
    ])


def simulate_craft_action(
    item_text: str,
    action: str,
    economy_index: Any,
    affix_data: dict[str, Any] | None = None,
    archetype: str = "auto",
    trials: int = 100,
    seed: int | None = None,
) -> dict[str, Any]:
    """Run 1 virtual craft action + Monte Carlo odds on any PoE 2 Ctrl+C item."""
    act = (action or "").strip().lower()
    if act not in SUPPORTED_ACTIONS:
        raise ValueError(f"Unsupported simulation action: '{action}'. Allowed: {sorted(SUPPORTED_ACTIONS)}")

    from backend.economy_studio.item_craft_coach import _grade_mod

    rng = random.Random(seed)
    parsed, target_info = _parse_and_grade(item_text, affix_data, archetype)
    arch = target_info["archetype"]
    t_pre = target_info["target_prefixes"]
    t_suf = target_info["target_suffixes"]
    base_type = str(parsed.get("base_type") or "")
    slot = str(parsed.get("slot") or "Weapon 1")
    ilvl = max(int(parsed.get("item_level") or 0), 1)
    base_info = get_base_info(affix_data, base_type) if affix_data else None
    base_tags = set((base_info or {}).get("tags") or [])

    if affix_data:
        legal_pre, legal_suf = get_legal_mods_for_base(affix_data, base_type, slot, max_ilvl=ilvl)
    else:
        legal_pre, legal_suf = [], []

    cost_ex = _action_cost_ex(act, economy_index)
    epd = _ex_per_div(economy_index)
    cost_div = cost_ex / epd if epd > 0 else 0.0

    def _run_once(local_rng: random.Random) -> tuple[list[tuple[str, bool]], bool, str, bool, bool]:
        mods = [dict(m) for m in (parsed.get("analyzed_mods") or [])]
        corrupted = bool(parsed.get("corrupted"))
        mirrored = bool(parsed.get("mirrored"))
        rarity = str(parsed.get("rarity") or "Rare")
        entries = [(str(m["text"]), bool(m.get("fractured"))) for m in mods]
        if corrupted:
            return entries, True, "Item is already Corrupted — no action possible.", False, False
        if mirrored:
            return entries, False, "Item is Mirrored — no action possible.", False, False
        if rarity == "Unique":
            return entries, False, "Unique items cannot be modified with crafting currency.", False, False
        if rarity == "Normal" and act != "vaal":
            return entries, corrupted, "Normal items cannot use this currency directly — upgrade with Transmutation, Alchemy, or an Essence first.", False, False
        if rarity == "Magic" and act in ("exalt", "sinistral_exalt", "dextral_exalt", "chaos", "whittling", "fracture"):
            return entries, corrupted, "Magic items are capped at 1P/1S — use Augmentation or Regal to Rare first.", False, False

        existing = {str(m.get("group") or "") for m in mods if m.get("group")}
        existing_templates = {
            normalize_stat_template(str(m.get("text") or ""))
            for m in mods
            if m.get("text")
        }
        open_p = max(0, 3 - sum(1 for m in mods if m["mod_type"] == "Prefix"))
        open_s = max(0, 3 - sum(1 for m in mods if m["mod_type"] == "Suffix"))
        non_frac_idx = [i for i, m in enumerate(mods) if not m.get("fractured")]

        def _eligible_pool(side: str) -> list[dict[str, Any]]:
            base_pool = legal_pre if side == "Prefix" else legal_suf
            out: list[dict[str, Any]] = []
            for m in base_pool:
                grp = str(m.get("group") or "")
                if grp and grp in existing:
                    continue
                tmpl = normalize_stat_template(_primary_line(m))
                if tmpl and tmpl in existing_templates:
                    continue
                # Also guard multi-line hybrid mods whose secondary line already exists on the item
                mlines = [normalize_stat_template(str(cl)) for cl in (m.get("lines") or ()) if str(cl).strip()]
                if mlines and any(cl in existing_templates for cl in mlines):
                    continue
                out.append(m)
            return out

        pre_elig = _eligible_pool("Prefix")
        suf_elig = _eligible_pool("Suffix")
        pre_grp_max = _group_max_levels(pre_elig)
        suf_grp_max = _group_max_levels(suf_elig)

        def _pick_and_roll(side: str) -> tuple[str, str]:
            pool = pre_elig if side == "Prefix" else suf_elig
            targets = t_pre if side == "Prefix" else t_suf
            grp_max = pre_grp_max if side == "Prefix" else suf_grp_max
            picked = _weighted_pick(pool, base_tags, local_rng) or _fallback_mod(side, local_rng)
            txt = _format_rolled_mod(picked, local_rng)
            if _is_keeper_pool_mod(picked, targets, grp_max, ilvl, arch):
                q = "keeper"
            elif _is_dead_pool_mod(picked, arch):
                q = "dead"
            else:
                q = "useful"
            return txt, q

        if act in ("exalt", "sinistral_exalt", "dextral_exalt"):
            if act == "sinistral_exalt":
                if open_p <= 0:
                    return entries, corrupted, "No open Prefix slots.", False, False
                side = "Prefix"
            elif act == "dextral_exalt":
                if open_s <= 0:
                    return entries, corrupted, "No open Suffix slots.", False, False
                side = "Suffix"
            else:
                sides = (["Prefix"] if open_p > 0 else []) + (["Suffix"] if open_s > 0 else [])
                if not sides:
                    return entries, corrupted, "No open affix slots.", False, False
                side = local_rng.choice(sides)
            txt, q = _pick_and_roll(side)
            entries.append((txt, False))
            return entries, corrupted, f"Added {side}: {txt} ({q})", q == "keeper", q == "dead"

        if act in ("chaos", "whittling"):
            if not non_frac_idx:
                return entries, corrupted, "No unfractured mods to reroll.", False, False
            if act == "whittling":
                rm_idx = min(non_frac_idx, key=lambda i: int(mods[i].get("ilvl_req") or 99))
            else:
                rm_idx = local_rng.choice(non_frac_idx)
            rm_mod = mods[rm_idx]
            side = str(rm_mod.get("mod_type") or "Prefix")
            if side not in ("Prefix", "Suffix"):
                side = "Prefix"
            txt, q = _pick_and_roll(side)
            entries[rm_idx] = (txt, False)
            rm_was_keeper = rm_mod.get("quality") == "keeper"
            bricked = rm_was_keeper or q == "dead"
            return entries, corrupted, f"Replaced '{rm_mod['text']}' → '{txt}' ({q})", q == "keeper", bricked

        if act == "fracture":
            if parsed.get("rarity") != "Rare" or any(m.get("fractured") for m in mods) or len(mods) < 4:
                return entries, corrupted, "Requires unfractured Rare with 4+ mods.", False, False
            idx = local_rng.randrange(len(entries))
            entries[idx] = (entries[idx][0], True)
            hit = mods[idx].get("quality") == "keeper"
            return entries, corrupted, f"Fractured: '{entries[idx][0]}' ({mods[idx]['quality']})", hit, not hit

        if act in ("annul", "sinistral_annul", "dextral_annul"):
            candidates = non_frac_idx
            if act == "sinistral_annul":
                candidates = [i for i in non_frac_idx if mods[i].get("mod_type") == "Prefix"]
            elif act == "dextral_annul":
                candidates = [i for i in non_frac_idx if mods[i].get("mod_type") == "Suffix"]
            if not candidates:
                return entries, corrupted, "No eligible unfractured mod to annul.", False, False
            rm_idx = local_rng.choice(candidates)
            rm_mod = mods[rm_idx]
            del entries[rm_idx]
            hit = rm_mod.get("quality") == "dead"
            bricked = rm_mod.get("quality") == "keeper"
            return entries, corrupted, f"Removed: '{rm_mod['text']}' ({rm_mod['quality']})", hit, bricked

        # Vaal Orb
        roll = local_rng.random()
        if roll < 0.25:
            return entries, True, "Corrupted: no affix change.", False, False
        if roll < 0.50:
            return entries, True, "Corrupted: blessed outcome (+Quality / Implicit boost).", True, False
        if roll < 0.75 and non_frac_idx:
            rm_idx = local_rng.choice(non_frac_idx)
            side = str(mods[rm_idx].get("mod_type") or "Prefix")
            txt, q = _pick_and_roll(side if side in ("Prefix", "Suffix") else "Prefix")
            entries[rm_idx] = (txt, False)
            return entries, True, f"Corrupted reroll → '{txt}' ({q})", q == "keeper", q == "dead"
        if non_frac_idx:
            rm_idx = local_rng.choice(non_frac_idx)
            entries[rm_idx] = ("+14 to Light Radius", False)
            return entries, True, f"Corrupted brick: '{mods[rm_idx]['text']}' → Light Radius.", False, True
        return entries, True, "Corrupted.", False, False

    entries, corrupted, summary, hit_keeper, _bricked = _run_once(rng)
    new_item_text = _rebuild_item_text(parsed, entries, corrupted)

    n_trials = min(max(int(trials or 100), 10), 200)
    hits = 0
    bricks = 0
    sample_outcomes: list[str] = []
    seen_samples: set[str] = set()
    for _ in range(n_trials):
        _e, _c, mc_sum, mc_hit, mc_brick = _run_once(rng)
        if mc_hit:
            hits += 1
        if mc_brick:
            bricks += 1
        if mc_sum not in seen_samples and len(sample_outcomes) < 4:
            seen_samples.add(mc_sum)
            sample_outcomes.append(mc_sum)

    hit_pct = round((hits / n_trials) * 100.0, 1)
    brick_pct = round((bricks / n_trials) * 100.0, 1)
    avg_att = round(100.0 / hit_pct, 1) if hit_pct > 0 else None
    avg_cost_ex = round(avg_att * cost_ex, 2) if avg_att is not None else 0.0
    avg_cost_div = round(avg_cost_ex / epd, 2) if epd > 0 and avg_cost_ex > 0 else 0.0

    diff = compute_item_diff(item_text, new_item_text, affix_data, arch)

    return {
        "ok": True,
        "action": act,
        "action_cost_ex": round(cost_ex, 2),
        "action_cost_div": round(cost_div, 3),
        "outcome_summary": summary,
        "hit_keeper": bool(hit_keeper),
        "new_item_text": new_item_text,
        "monte_carlo": {
            "trials": n_trials,
            "keeper_hit_pct": hit_pct,
            "avg_attempts_to_hit": avg_att,
            "avg_cost_ex": avg_cost_ex,
            "avg_cost_div": avg_cost_div,
            "brick_pct": brick_pct,
            "sample_outcomes": sample_outcomes,
        },
        "diff": diff,
    }


def evaluate_recombinator(
    left_item_text: str,
    right_item_text: str,
    economy_index: Any,
    affix_data: dict[str, Any] | None = None,
    archetype: str = "auto",
) -> dict[str, Any]:
    """Evaluate PoE 2 Recombinator survival odds for combining two bases."""
    left, _ = _parse_and_grade(left_item_text, affix_data, archetype)
    right, _ = _parse_and_grade(right_item_text, affix_data, archetype)

    if left["slot"] != right["slot"]:
        return {
            "compatible": False,
            "slot": f"{left['slot']} vs {right['slot']}",
            "left_keepers": [],
            "right_keepers": [],
            "combined_targets": [],
            "success_chance_pct": 0.0,
            "expected_attempts": None,
            "verdict": "INCOMPATIBLE",
            "reason": f"Cannot recombine {left['slot']} with {right['slot']} — both items must share the same item slot.",
            "tips": ["Paste two items of the same slot (e.g., two Wands or two Boots)."],
        }
    if left.get("corrupted") or right.get("corrupted"):
        return {
            "compatible": False,
            "slot": left["slot"],
            "left_keepers": [],
            "right_keepers": [],
            "combined_targets": [],
            "success_chance_pct": 0.0,
            "expected_attempts": None,
            "verdict": "INCOMPATIBLE",
            "reason": "Corrupted items cannot be placed into the Recombinator.",
            "tips": ["Use two uncorrupted Rare/Magic bases."],
        }

    def _pick_good(parsed: dict[str, Any]) -> list[dict[str, Any]]:
        mods = [m for m in (parsed.get("analyzed_mods") or []) if m.get("quality") in ("keeper", "useful")]
        mods.sort(key=lambda m: (1 if m.get("quality") == "keeper" else 0, int(m.get("ilvl_req") or 0)), reverse=True)
        return mods

    l_good = _pick_good(left)
    r_good = _pick_good(right)

    combined: list[dict[str, Any]] = []
    seen_groups: set[str] = set()
    p_cnt = 0
    s_cnt = 0
    for src, pool in (("Left", l_good), ("Right", r_good)):
        for m in pool:
            if len(combined) >= 3:
                break
            grp = str(m.get("group") or m.get("text") or "").lower()
            if grp in seen_groups:
                continue
            mtype = str(m.get("mod_type") or "Prefix")
            if mtype == "Prefix" and p_cnt >= 3:
                continue
            if mtype == "Suffix" and s_cnt >= 3:
                continue
            seen_groups.add(grp)
            if mtype == "Prefix":
                p_cnt += 1
            else:
                s_cnt += 1
            combined.append({
                "source": src,
                "text": str(m.get("text") or ""),
                "mod_type": mtype,
                "tier_label": str(m.get("tier_label") or "Mid"),
                "ilvl_req": int(m.get("ilvl_req") or 1),
            })

    count = len(combined)
    base_probs = {0: 0.0, 1: 68.0, 2: 36.0, 3: 15.0}
    chance = base_probs.get(count, 15.0)
    for cm in combined:
        if cm["tier_label"] == "T1":
            chance *= 0.85
        elif cm["tier_label"] == "T2":
            chance *= 0.93
    chance = round(max(4.0, min(78.0, chance)), 1) if count > 0 else 0.0
    exp_att = round(100.0 / chance, 1) if chance > 0 else None

    if count >= 2 and chance >= 25.0:
        verdict = "RECOMBINE"
        reason = f"Strong {count}-mod combination with ~{chance:.1f}% estimated survival (avg {exp_att} attempts)."
    elif count >= 2:
        verdict = "HIGH RISK GAMBLE"
        reason = f"Combining {count} high-tier mods carries high brick risk (~{chance:.1f}% survival, avg {exp_att} attempts)."
    else:
        verdict = "SKIP — NOT WORTH COMBINING"
        reason = "Fewer than 2 strong complementary mods found across both bases."

    return {
        "compatible": True,
        "slot": left["slot"],
        "left_keepers": [str(m["text"]) for m in l_good[:3]],
        "right_keepers": [str(m["text"]) for m in r_good[:3]],
        "combined_targets": combined,
        "success_chance_pct": chance,
        "expected_attempts": exp_att,
        "verdict": verdict,
        "reason": reason,
        "tips": [
            "Strip dead mods with cheap Annuls or match lower mod counts before recombining to raise survival odds.",
            "Remember: both items must be uncorrupted and share the exact same item class/slot.",
        ],
    }
