"""Accurate PoB2-backed gear audit, 3P/3S rare synthesizer, and item comparison."""

from __future__ import annotations

import re
from typing import Any

from backend.pob_data.affix_compiler import (
    get_base_info,
    get_legal_mods_for_base,
    roll_mod_line,
)
from backend.pob_engine import PoB2Engine
from backend.trade_links import build_trade_url

MAIN_GEAR_SLOTS: tuple[str, ...] = (
    "Weapon 1",
    "Weapon 2",
    "Helmet",
    "Body Armour",
    "Gloves",
    "Boots",
    "Amulet",
    "Ring 1",
    "Ring 2",
    "Belt",
)

_PROTECTED_CHASE = frozenset({"mageblood", "kalandra's touch", "headhunter", "astramentis", "ingenuity"})

STAT_PROBES: list[dict[str, str]] = [
    {"key": "es", "label": "+100 Energy Shield", "line": "+100 to maximum Energy Shield"},
    {"key": "es_pct", "label": "+30% increased ES", "line": "30% increased Energy Shield"},
    {"key": "life", "label": "+100 Life", "line": "+100 to maximum Life"},
    {"key": "spell_dmg", "label": "+30% Spell Damage", "line": "30% increased Spell Damage"},
    {"key": "fire_dmg", "label": "+30% Fire Damage", "line": "30% increased Fire Damage"},
    {"key": "chaos_dmg", "label": "+30% Chaos Damage", "line": "30% increased Chaos Damage"},
    {"key": "elem_dmg", "label": "+30% Elemental Damage", "line": "30% increased Elemental Damage"},
    {"key": "cast_speed", "label": "+15% Cast Speed", "line": "15% increased Cast Speed"},
    {"key": "attack_speed", "label": "+15% Attack Speed", "line": "15% increased Attack Speed"},
    {"key": "phys_dmg", "label": "+30% Physical Damage", "line": "30% increased Physical Damage"},
    {"key": "spell_lvl", "label": "+1 Spell Skills", "line": "+1 to Level of all Spell Skills"},
    {"key": "fire_lvl", "label": "+1 Fire Skills", "line": "+1 to Level of all Fire Spell Skills"},
    {"key": "cold_lvl", "label": "+1 Cold Skills", "line": "+1 to Level of all Cold Spell Skills"},
    {"key": "light_lvl", "label": "+1 Lightning Skills", "line": "+1 to Level of all Lightning Spell Skills"},
    {"key": "chaos_lvl", "label": "+1 Chaos Skills", "line": "+1 to Level of all Chaos Spell Skills"},
    {"key": "crit_chance", "label": "+30% Spell Crit", "line": "30% increased Critical Hit Chance for Spells"},
    {"key": "crit_bonus", "label": "+25% Crit Damage", "line": "+25% to Critical Damage Bonus"},
    {"key": "extra_fire", "label": "10% Extra Fire", "line": "Gain 10% of Damage as Extra Fire Damage"},
    {"key": "extra_chaos", "label": "10% Extra Chaos", "line": "Gain 10% of Damage as Extra Chaos Damage"},
    {"key": "fire_res", "label": "+30% Fire Res", "line": "+30% to Fire Resistance"},
    {"key": "cold_res", "label": "+30% Cold Res", "line": "+30% to Cold Resistance"},
    {"key": "light_res", "label": "+30% Lightning Res", "line": "+30% to Lightning Resistance"},
    {"key": "chaos_res", "label": "+25% Chaos Res", "line": "+25% to Chaos Resistance"},
    {"key": "int", "label": "+30 Intelligence", "line": "+30 to Intelligence"},
    {"key": "str", "label": "+30 Strength", "line": "+30 to Strength"},
    {"key": "dex", "label": "+30 Dexterity", "line": "+30 to Dexterity"},
    {"key": "spirit", "label": "+30 Spirit", "line": "+30 to Spirit"},
]

_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)")
_LOCAL_ARMOUR_PAT = re.compile(r"^(?:(\d+)\s*%\s*increased|\+\s*\d+\s*to\s*maximum)\s+(armour|evasion|energy shield|armour and evasion|evasion and energy shield|armour and energy shield|armour, evasion and energy shield)$", re.I)

_STAT_PATTERNS: list[tuple[re.Pattern[str], str, float]] = [
    (re.compile(r"to maximum energy shield", re.I), "es", 100.0),
    (re.compile(r"increased energy shield", re.I), "es_pct", 30.0),
    (re.compile(r"to maximum life", re.I), "life", 100.0),
    (re.compile(r"increased spell damage", re.I), "spell_dmg", 30.0),
    (re.compile(r"increased fire damage", re.I), "fire_dmg", 30.0),
    (re.compile(r"increased chaos damage", re.I), "chaos_dmg", 30.0),
    (re.compile(r"increased elemental damage", re.I), "elem_dmg", 30.0),
    (re.compile(r"increased cast speed", re.I), "cast_speed", 15.0),
    (re.compile(r"increased attack speed", re.I), "attack_speed", 15.0),
    (re.compile(r"increased physical damage", re.I), "phys_dmg", 30.0),
    (re.compile(r"to level of all spell skills", re.I), "spell_lvl", 1.0),
    (re.compile(r"to level of all fire(?: spell)? skills", re.I), "fire_lvl", 1.0),
    (re.compile(r"to level of all cold(?: spell)? skills", re.I), "cold_lvl", 1.0),
    (re.compile(r"to level of all lightning(?: spell)? skills", re.I), "light_lvl", 1.0),
    (re.compile(r"to level of all chaos(?: spell)? skills", re.I), "chaos_lvl", 1.0),
    (re.compile(r"increased critical hit chance for spells", re.I), "crit_chance", 30.0),
    (re.compile(r"increased critical hit chance", re.I), "crit_chance", 30.0),
    (re.compile(r"to critical damage bonus", re.I), "crit_bonus", 25.0),
    (re.compile(r"damage as extra fire damage", re.I), "extra_fire", 10.0),
    (re.compile(r"damage as extra chaos damage", re.I), "extra_chaos", 10.0),
    (re.compile(r"to fire resistance", re.I), "fire_res", 30.0),
    (re.compile(r"to cold resistance", re.I), "cold_res", 30.0),
    (re.compile(r"to lightning resistance", re.I), "light_res", 30.0),
    (re.compile(r"to chaos resistance", re.I), "chaos_res", 25.0),
    (re.compile(r"to intelligence", re.I), "int", 30.0),
    (re.compile(r"to strength", re.I), "str", 30.0),
    (re.compile(r"to dexterity", re.I), "dex", 30.0),
    (re.compile(r"to spirit", re.I), "spirit", 30.0),
    (re.compile(r"to all elemental resistances", re.I), "_all_res", 15.0),
    (re.compile(r"to all attributes", re.I), "_all_attr", 15.0),
]

_ARMOUR_SLOTS = frozenset({"Helmet", "Body Armour", "Gloves", "Boots", "Weapon 2"})


def _mode_weight(dps_pct: float, ehp_pct: float, mode: str) -> float:
    if mode == "dps":
        return dps_pct
    if mode == "defense":
        return ehp_pct
    return dps_pct + 0.85 * ehp_pct


def _estimate_line_score(
    line: str,
    stat_weights: dict[str, dict[str, Any]],
    baseline: dict[str, Any],
    mode: str,
    slot: str,
) -> float:
    if "movement speed" in line.lower() and slot == "Boots":
        m = _NUM_RE.search(line)
        return (float(m.group(1)) if m else 20.0) * 0.14

    if "rarity of items" in line.lower() or "minion" in line.lower() or "allies" in line.lower() or "companion" in line.lower():
        return -0.5

    m = _NUM_RE.search(line)
    val = float(m.group(1)) if m else 1.0
    total = 0.0

    def _w(key: str, scale: float) -> float:
        entry = stat_weights.get(key)
        if not entry:
            return 0.0
        base_gain = _mode_weight(float(entry.get("dps_pct") or 0.0), float(entry.get("ehp_pct") or 0.0), mode)
        return base_gain * scale

    for pat, key, ref in _STAT_PATTERNS:
        if not pat.search(line):
            continue
        scale = val / ref if ref > 0 else 1.0
        if key == "_all_res":
            for rk, rstat in (("fire_res", "fire_res"), ("cold_res", "cold_res"), ("light_res", "lightning_res")):
                missing = max(0.0, 75.0 - float(baseline.get(rstat) or 0.0))
                gap_bonus = 0.12 * min(val, missing) if mode != "dps" else 0.02 * min(val, missing)
                total += _w(rk, scale) + gap_bonus
        elif key == "_all_attr":
            total += _w("str", scale) + _w("dex", scale) + _w("int", scale)
        else:
            sc = _w(key, scale)
            # Local armour/ES lines scale dramatically on armour pieces even if global probe differs
            if key in ("es", "es_pct") and slot in _ARMOUR_SLOTS and _LOCAL_ARMOUR_PAT.search(line):
                sc *= 1.5
            # Resistance gap priority (fill uncapped resistances!)
            if key in ("fire_res", "cold_res", "light_res"):
                bkey = "lightning_res" if key == "light_res" else key
                missing = max(0.0, 75.0 - float(baseline.get(bkey) or 0.0))
                if missing > 0:
                    sc += (0.14 if mode != "dps" else 0.03) * min(val, missing)
            total += sc
        break
    return total


def _score_mod(
    mod: dict[str, Any],
    stat_weights: dict[str, dict[str, Any]],
    baseline: dict[str, Any],
    mode: str,
    slot: str,
    quality: float,
) -> tuple[float, list[str]]:
    rolled = [roll_mod_line(ln, quality) for ln in (mod.get("lines") or ())]
    score = sum(_estimate_line_score(ln, stat_weights, baseline, mode, slot) for ln in rolled)
    return score, rolled


def _pick_best_affixes(
    mods: list[dict[str, Any]],
    count: int,
    stat_weights: dict[str, dict[str, Any]],
    baseline: dict[str, Any],
    mode: str,
    slot: str,
    quality: float,
) -> list[dict[str, Any]]:
    """Select the highest-scoring non-overlapping mod groups up to `count`."""
    best_by_group: dict[str, dict[str, Any]] = {}
    for mod in mods:
        sc, rolled = _score_mod(mod, stat_weights, baseline, mode, slot, quality)
        if sc <= 0.05:
            continue
        grp = str(mod.get("group") or mod.get("id"))
        prev = best_by_group.get(grp)
        if prev is None or sc > prev["score"]:
            best_by_group[grp] = {
                "id": mod["id"],
                "group": grp,
                "type": mod["type"],
                "affix": mod.get("affix") or "",
                "level": int(mod.get("level") or 1),
                "templates": list(mod.get("lines") or ()),
                "lines": rolled,
                "score": round(sc, 2),
            }

    ranked = sorted(best_by_group.values(), key=lambda x: -x["score"])
    return ranked[:count]


def _build_rare_raw(name: str, base_name: str, implicit: str | None, mods: list[dict[str, Any]]) -> str:
    lines = ["Rarity: RARE", name, base_name, "Quality: 20"]
    if implicit:
        lines.append("Implicits: 1")
        lines.append(roll_mod_line(implicit, 0.85))
    else:
        lines.append("Implicits: 0")
    for mod in mods:
        for ln in mod["lines"]:
            lines.append(ln)
    return "\n".join(lines)


def _warnings_from_delta(delta: dict[str, Any], slot: str, is_chase: bool = False) -> list[str]:
    warns: list[str] = []
    if is_chase:
        warns.append("Replaces a build-defining chase unique.")
    if delta.get("req_met") is False:
        short = ", ".join(delta.get("req_shortfall") or [])
        warns.append(f"Requirements not met ({short})." if short else "Attribute requirements not met.")
    for label, key, dkey in (
        ("Fire Res", "new_fire_res", "fire_res_delta"),
        ("Cold Res", "new_cold_res", "cold_res_delta"),
        ("Lightning Res", "new_lightning_res", "lightning_res_delta"),
    ):
        nv = float(delta.get(key) or 0.0)
        dv = float(delta.get(dkey) or 0.0)
        if nv < 75.0 and dv < -1.0:
            warns.append(f"Drops {label} to {round(nv)}% ({dv:+.0f}%).")
        elif nv < 75.0:
            warns.append(f"{label} remains uncapped ({round(nv)}% / 75%).")
    if slot == "Ring 1" and float(delta.get("chaos_res_delta") or 0.0) < -5.0:
        warns.append(f"Chaos Res drops {float(delta['chaos_res_delta']):+.0f}%.")
    return warns


def normalize_pasted_item(raw_text: str) -> str:
    """Convert in-game Ctrl+C or trade-site item text into clean PoB2 Item text."""
    if not raw_text or not raw_text.strip():
        raise ValueError("Item text is empty.")
    lines = [ln.strip() for ln in raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]

    # Strip header metadata lines PoB2 doesn't need and convert section dividers.
    cleaned: list[str] = []
    skip_section = False
    for ln in lines:
        if ln == "--------":
            skip_section = False
            continue
        if ln.startswith(("Item Class:", "Note:", "Stack Size:")):
            continue
        if ln.startswith(("Requirements:", "Item Level:")):
            skip_section = ln.startswith("Requirements:")
            continue
        if skip_section:
            continue
        if ln:
            # Strip in-game parenthetical tier tags like `(augmented)` or `(implicit)`
            if "(implicit)" in ln:
                ln = ln.replace("(implicit)", "").strip()
            if "(augmented)" in ln:
                ln = ln.replace("(augmented)", "").strip()
            if "(enchant)" in ln:
                ln = "{enchant}" + ln.replace("(enchant)", "").strip()
            if "(rune)" in ln:
                ln = "{rune}" + ln.replace("(rune)", "").strip()
            if "(crafted)" in ln:
                ln = "{crafted}" + ln.replace("(crafted)", "").strip()
            if "(fractured)" in ln:
                ln = "{fractured}" + ln.replace("(fractured)", "").strip()
            if "(desecrated)" in ln:
                ln = "{desecrated}" + ln.replace("(desecrated)", "").strip()
            # PoB2 Lua ModParser drops percentage scaling mods prefixed with a leading '+'
            # (e.g. "+26% increased Spell Damage" -> "26% increased Spell Damage").
            ln = re.sub(
                r"^(\{(?:crafted|enchant|rune|fractured|desecrated)\})?\+(\d+(?:\.\d+)?%\s+(?:increased|reduced|more|less)\b)",
                lambda m: f"{m.group(1) or ''}{m.group(2)}",
                ln,
                flags=re.I,
            )
            cleaned.append(ln)

    if not cleaned:
        raise ValueError("Could not parse item text.")
    if not any(ln.lower().startswith("rarity:") for ln in cleaned[:3]):
        cleaned.insert(0, "Rarity: RARE")
    return "\n".join(cleaned)


def run_gear_audit(
    raw_xml: str,
    engine: PoB2Engine | None,
    mode: str = "balanced",
) -> dict[str, Any]:
    """Audit all 10 gear slots and extract real PoB2 stat sensitivity DNA."""
    if engine is None or not engine.available:
        raise RuntimeError("PoB2 calculation engine is not available.")

    resp = engine.gear_audit(raw_xml=raw_xml, probes=STAT_PROBES, slots=list(MAIN_GEAR_SLOTS))
    if not resp or not resp.get("ok"):
        raise RuntimeError(f"PoB2 gear audit failed: {(resp or {}).get('error', 'unknown error')}")

    slot_audits: dict[str, dict[str, Any]] = resp.get("slot_audits") or {}
    stat_weights: dict[str, dict[str, Any]] = resp.get("stat_weights") or {}

    # Rank slots by upgrade opportunity (dead mods, open affixes, low total contribution).
    ranked_slots: list[dict[str, Any]] = []
    for slot_name in MAIN_GEAR_SLOTS:
        sa = slot_audits.get(slot_name)
        if not sa:
            continue
        base_title = str(sa.get("name") or "").split(",")[0].strip().lower()
        is_chase = base_title in _PROTECTED_CHASE
        total_dps = round(sum(float(m.get("dps_pct") or 0.0) for m in (sa.get("mods") or ())), 2)
        total_ehp = round(sum(float(m.get("ehp_pct") or 0.0) for m in (sa.get("mods") or ())), 2)
        dead = int(sa.get("dead_mod_count") or 0)
        if "open_affixes" in sa:
            open_aff = int(sa.get("open_affixes") or 0)
        else:
            open_aff = int(sa.get("open_prefixes") or 0) + int(sa.get("open_suffixes") or 0)
        # Higher opportunity score = better candidate to replace or finish crafting
        opportunity = 0.0 if is_chase else (dead * 22.0 + open_aff * 14.0 - _mode_weight(total_dps, total_ehp, mode))
        sa["total_dps_pct"] = total_dps
        sa["total_ehp_pct"] = total_ehp
        sa["is_chase_unique"] = is_chase
        sa["upgrade_opportunity"] = round(opportunity, 2)
        ranked_slots.append({
            "slot": slot_name,
            "name": sa["name"],
            "rarity": sa["rarity"],
            "dead_mod_count": dead,
            "open_affixes": open_aff,
            "total_dps_pct": total_dps,
            "total_ehp_pct": total_ehp,
            "is_chase_unique": is_chase,
            "upgrade_opportunity": round(opportunity, 2),
        })

    ranked_slots.sort(key=lambda r: (r["is_chase_unique"], -r["upgrade_opportunity"]))

    return {
        "baseline": resp.get("baseline") or {},
        "stat_weights": stat_weights,
        "slot_audits": slot_audits,
        "ranked_slots": ranked_slots,
        "eval_ms": resp.get("eval_ms", 0),
    }


def synthesize_slot_targets(
    raw_xml: str,
    slot: str,
    affix_data: dict[str, Any],
    trade_stats: dict[str, str],
    engine: PoB2Engine | None,
    mode: str = "balanced",
    max_budget_div: float | None = None,
    league: str = "Standard",
    base_override: str | None = None,
) -> dict[str, Any]:
    """Synthesize PoB2-verified Budget, Endgame, and BiS 3P/3S Rare targets for a slot."""
    if engine is None or not engine.available:
        raise RuntimeError("PoB2 calculation engine is not available.")

    audit = run_gear_audit(raw_xml=raw_xml, engine=engine, mode=mode)
    baseline = audit["baseline"]
    stat_weights = audit["stat_weights"]
    sa = (audit["slot_audits"] or {}).get(slot) or {}

    base_name = (base_override or sa.get("base_type") or "").strip() or None
    base_info = get_base_info(affix_data, base_name)
    implicit = base_info.get("implicit") if base_info else None
    base_type_cat = base_info.get("type") if base_info else None

    tiers_spec = [
        ("budget", "Budget Target (ilvl 68)", 68, 2, 2, 0.60),
        ("endgame", "Endgame Target (ilvl 78)", 78, 3, 2, 0.78),
        ("bis", "Best-in-Slot (ilvl 82)", 82, 3, 3, 0.94),
    ]

    tier_drafts: list[dict[str, Any]] = []
    eval_payload: list[dict[str, str]] = []

    for key, label, max_ilvl, n_pre, n_suf, qual in tiers_spec:
        legal_pre, legal_suf = get_legal_mods_for_base(affix_data, base_name, slot, max_ilvl=max_ilvl)
        picked_pre = _pick_best_affixes(legal_pre, n_pre, stat_weights, baseline, mode, slot, qual)
        picked_suf = _pick_best_affixes(legal_suf, n_suf, stat_weights, baseline, mode, slot, qual)
        all_picked = picked_pre + picked_suf
        raw_item = _build_rare_raw(
            name=f"{label.split(' (')[0]} {slot}",
            base_name=base_name or slot,
            implicit=implicit,
            mods=all_picked,
        )
        trade_mods = [
            {"template": m["templates"][0], "weight": max(0.5, m["score"])}
            for m in all_picked
            if m.get("templates")
        ]
        trade = build_trade_url(
            league=league,
            slot=slot,
            target_mods=trade_mods,
            trade_stats=trade_stats,
            max_budget_div=max_budget_div if key != "bis" else None,
            base_type=base_type_cat,
        )
        eval_payload.append({"key": key, "slot": slot, "raw": raw_item})
        tier_drafts.append({
            "tier": key,
            "label": label,
            "base_name": base_name or slot,
            "base_type": base_type_cat,
            "prefixes": picked_pre,
            "suffixes": picked_suf,
            "raw_item": raw_item,
            "trade_url": trade["url"],
            "trade_matched_stats": trade["matched_stats"],
        })

    eval_resp = engine.eval_items(raw_xml=raw_xml, items=eval_payload)
    eval_results = (eval_resp or {}).get("results") or {}
    is_chase = bool(sa.get("is_chase_unique"))

    for td in tier_drafts:
        delta = eval_results.get(td["tier"]) or {}
        if "error" not in delta:
            td["delta"] = delta
            td["warnings"] = _warnings_from_delta(delta, slot, is_chase=is_chase)
        else:
            td["delta"] = None
            td["warnings"] = [str(delta["error"])]

    return {
        "slot": slot,
        "current": sa,
        "baseline": baseline,
        "stat_weights": stat_weights,
        "targets": tier_drafts,
    }


def compare_pasted_item(
    raw_xml: str,
    slot: str,
    item_text: str,
    engine: PoB2Engine | None,
) -> dict[str, Any]:
    """Compare any pasted PoE 2 Ctrl+C / Trade item against the equipped slot in PoB2."""
    if engine is None or not engine.available:
        raise RuntimeError("PoB2 calculation engine is not available.")

    normalized = normalize_pasted_item(item_text)
    resp = engine.eval_items(raw_xml=raw_xml, items=[{"key": "pasted", "slot": slot, "raw": normalized}])
    if not resp or not resp.get("ok"):
        raise RuntimeError(f"PoB2 item evaluation failed: {(resp or {}).get('error', 'unknown error')}")

    delta = (resp.get("results") or {}).get("pasted") or {}
    if "error" in delta:
        raise ValueError(f"Could not evaluate pasted item: {delta['error']}")

    return {
        "slot": slot,
        "normalized_item": normalized,
        "baseline": resp.get("baseline") or {},
        "delta": delta,
        "warnings": _warnings_from_delta(delta, slot),
        "eval_ms": resp.get("eval_ms", 0),
    }
