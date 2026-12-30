"""Skill DNA analysis, missing-link detection, and ascendancy/keystone recommendations."""
from __future__ import annotations

from typing import Any

from backend.optimizer.profile import score_stat_lines

DAMAGE_ORDER = ("fire", "cold", "lightning", "chaos", "physical")
INTERESTING_TAGS = {
    "area", "projectile", "channelling", "nova", "melee", "slam", "bow",
    "strike", "duration", "curse", "aura", "minion", "totem", "trap",
    "mine", "trigger", "travel", "stages", "payoff", "shapeshift",
}
DEFENSE_PREFS = ("es_ci", "life_evasion", "life_armour", "hybrid")
CLASS_ATTR_BONUS = {
    "int": {"Sorceress", "Witch", "Druid", "Monk", "Shadow"},
    "dex": {"Ranger", "Huntress", "Monk", "Mercenary", "Duelist", "Shadow"},
    "str": {"Warrior", "Mercenary", "Druid", "Duelist"},
}
KEYWORD_BONUS = {
    "archmage": 25, "mana": 10, "energy shield": 25, "ignite": 20,
    "chill": 20, "shock": 20, "curse": 20, "minion": 25, "slam": 20,
    "projectile": 15, "channelling": 20,
}

_ATTACK_ONLY_ASCENDANCIES = {
    "smith of kitava", "titan", "warbringer", "amazon", "deadeye",
    "tactician", "witchhunter", "martial artist", "spirit walker",
    "master at arms", "knight",
}
_CASTER_ONLY_ASCENDANCIES = {
    "stormweaver", "chronomancer", "infernalist", "lich", "blood mage",
    "disciple of varashta", "oracle",
}

_VALID_PLAYSTYLES = ("auto", "hit_crit", "dot_ailment", "mana_stack")


def _skill_summary(entry: dict[str, Any]) -> dict[str, Any]:
    """Compact public summary of a catalog skill entry."""
    return {
        "name": entry.get("name"),
        "icon": entry.get("icon"),
        "color": entry.get("color"),
        "gem_type": entry.get("gem_type"),
        "tags": list(entry.get("tags") or []),
        "weapon_requirements": list(entry.get("weapon_requirements") or []),
        "spirit_cost": int(entry.get("spirit_cost") or 0),
        "is_spirit": bool(entry.get("is_spirit")),
        "description": entry.get("description") or "",
    }


def _resolve_kit(
    main_skill: str, secondary_skills: list[str] | None, catalog: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Resolve the main skill and unique, known secondary skills from the catalog."""
    by_name = catalog.get("by_name") or {}
    key = (main_skill or "").strip().lower()
    if key not in by_name:
        raise ValueError(f"Unknown skill: {main_skill}")
    kit: list[dict[str, Any]] = [by_name[key]]
    seen = {key}
    for name in secondary_skills or []:
        k = (name or "").strip().lower()
        if not k or k in seen:
            continue
        seen.add(k)
        entry = by_name.get(k)
        if entry is not None:
            kit.append(entry)
    return kit[0], kit


def _derive_dna(
    main: dict[str, Any], kit: list[dict[str, Any]], defense_pref: str
) -> dict[str, Any]:
    """Derive delivery, damage types, mechanics, attribute and defense archetype."""
    main_tags = {str(t).lower() for t in (main.get("tags") or [])}
    if "minion" in main_tags:
        delivery = "minion"
    elif "totem" in main_tags:
        delivery = "totem"
    elif "spell" in main_tags or str(main.get("gem_type") or "").lower() == "spell":
        delivery = "spell"
    else:
        delivery = "attack"

    sec_tags: set[str] = set()
    for entry in kit[1:]:
        sec_tags |= {str(t).lower() for t in (entry.get("tags") or [])}
    # Trust PoB2 tags first (prevents description-text off-element pollution like Spark -> fire/cold).
    damage_types = [dt for dt in DAMAGE_ORDER if dt in main_tags]
    if not damage_types:
        damage_types = [dt for dt in DAMAGE_ORDER if dt in sec_tags]
    if not damage_types:
        main_desc_l_dt = (main.get("description") or "").lower()
        for dt in DAMAGE_ORDER:
            if f" {dt} damage" in main_desc_l_dt or f"deals {dt}" in main_desc_l_dt or f"as {dt}" in main_desc_l_dt:
                damage_types.append(dt)
    if not damage_types:
        damage_types = ["physical"] if delivery == "attack" else ["lightning"]

    mechanics = sorted(t for t in main_tags if t in INTERESTING_TAGS)
    main_desc_l = (main.get("description") or "").lower()
    main_stypes_l = {str(t).lower() for t in (main.get("skill_types") or [])}
    if ("poison" in main_desc_l or "necrotic poison" in main_desc_l) and "poison" not in mechanics:
        mechanics.append("poison")
    if "damageovertime" in main_stypes_l and "dot" not in mechanics:
        mechanics.append("dot")
    if ("igniting" in main_desc_l or "ignited ground" in main_desc_l) and "ignite" not in mechanics:
        mechanics.append("ignite")
    if "readiedskill" in main_stypes_l and "readiedskill" not in mechanics:
        mechanics.append("readiedskill")
    if "ambush" in main_desc_l and "ambush" not in mechanics:
        mechanics.append("ambush")

    color = main.get("color")
    req_str = int(main.get("req_str") or 0)
    req_dex = int(main.get("req_dex") or 0)
    req_int = int(main.get("req_int") or 0)
    if color == 3 or (req_int > 0 and req_int >= max(req_str, req_dex)):
        dominant = "int"
    elif color == 2 or req_dex > req_str:
        dominant = "dex"
    elif color == 1 or req_str > 0:
        dominant = "str"
    else:
        dominant = "int" if delivery in ("spell", "minion") else "dex"

    if defense_pref in DEFENSE_PREFS:
        archetype = defense_pref
    else:
        main_wreqs = {str(w).lower() for w in (main.get("weapon_requirements") or [])}
        main_name_l = str(main.get("name") or "").lower()
        is_trap_skill = "trap" in main_tags or "trap" in main_name_l or "hazard" in main_tags
        is_dagger_claw = any("dagger" in w or "claw" in w for w in main_wreqs)
        is_talisman = any("talisman" in w for w in main_wreqs)
        if delivery == "attack" and (is_dagger_claw or is_trap_skill):
            archetype = "life_evasion"
        elif delivery == "attack" and is_talisman:
            archetype = "life_armour"
        else:
            archetype = {"int": "es_ci", "dex": "life_evasion", "str": "life_armour"}[dominant]

    return {
        "delivery": delivery,
        "damage_types": damage_types,
        "mechanics": mechanics,
        "dominant_attribute": dominant,
        "defense_archetype": archetype,
        "weapon_requirements": list(main.get("weapon_requirements") or []),
        "main_skill_name": str(main.get("name") or ""),
        "main_tags": sorted(main_tags),
    }


def _build_stat_weights(
    dna: dict[str, Any], main: dict[str, Any], kit: list[dict[str, Any]],
    archetype: str, playstyle: str = "auto",
) -> dict[str, float]:
    """Build stat weights calibrated strictly to profile.py's numeric scale.

    Note: profile.py multiplies %ES by 3.5, %Life by 12.0, %Armour/%Evasion by 1.5,
    so defense weights MUST sit in 0.16..0.28 (NOT 2.0..3.0!) to avoid 10x-14x
    defense inflation over offense!
    """
    w: dict[str, float] = {}
    delivery = dna["delivery"]
    mechs = set(dna["mechanics"])
    dts = set(dna["damage_types"])
    names = {(e.get("name") or "").strip().lower() for e in kit}

    # --- Offense Weights ---
    if delivery == "spell":
        w.update({
            "spell_damage": 2.6,
            "cast_speed": 3.2,
            "skill_speed": 3.0,
            "spell_gem_levels": 3.5,
            "curse_effect": 0.9,
        })
        if "area" in mechs:
            w["aoe"] = 1.6
    elif delivery == "attack":
        w.update({
            "attack_damage": 2.6,
            "attack_speed": 3.2,
            "skill_speed": 3.0,
            "weapon_damage": 2.4,
            "attack_gem_levels": 3.0,
        })
        if "projectile" not in mechs or any(m in mechs for m in ("slam", "strike", "melee")):
            w["melee_damage"] = 2.4
        if "area" in mechs or "slam" in mechs:
            w["aoe"] = 1.4
    elif delivery == "minion":
        w.update({
            "minion_gem_levels": 3.5,
            "minion_damage": 2.8,
            "minion_speed": 2.4,
            "minion_crit": 1.6,
            "presence": 1.2,
            "spirit": 1.8,
        })
    elif delivery == "totem":
        w.update({
            "totem_damage": 2.8,
            "totem_speed": 2.6,
            "attack_damage": 2.2,
            "melee_damage": 2.0,
            "attack_speed": 2.0,
            "skill_speed": 2.0,
            "aoe": 1.4,
            "area_damage": 2.0,
            "attack_gem_levels": 3.0,
        })
    if "trap" in mechs or "hazard" in set(dna.get("main_tags") or []) or "trap" in str(dna.get("main_skill_name") or "").lower():
        w["trap_damage"] = 2.8
        w["trap_speed"] = 2.4
        w["trap_gem_levels"] = 3.5
    if "slam" in mechs:
        w["aftershock_chance"] = 2.0
        w["stun_buildup"] = 0.8
    if "projectile" in mechs:
        w["projectile_speed"] = 0.8
    if archetype == "life_evasion":
        w["deflection"] = 0.45
    elif archetype == "life_armour":
        w["armour_ele"] = 0.55
        w["life_regen"] = 0.35
    elif archetype == "es_ci":
        w["es_recharge"] = 0.35

    for dt in dts:
        w[f"{dt}_damage"] = w.get(f"{dt}_damage", 0.0) + 2.4
        w[f"{dt}_gem_levels"] = w.get(f"{dt}_gem_levels", 0.0) + 2.0

    if any(dt in ("fire", "cold", "lightning") for dt in dts):
        w["elemental_damage"] = 1.8
        w["penetration"] = 2.8
        w["ailment_effect"] = 1.3
    else:
        w["penetration"] = 1.2

    w["extra_damage"] = 3.2
    w["more_damage"] = 4.0

    if any(dt in ("chaos", "fire") for dt in dts) or "poison" in mechs or "dot" in mechs:
        w["dot_damage"] = w.get("dot_damage", 0.0) + 1.2
    if "poison" in mechs:
        w["dot_damage"] = w.get("dot_damage", 0.0) + 2.4
        w["ailment_effect"] = w.get("ailment_effect", 0.0) + 2.0
        w["chaos_damage"] = w.get("chaos_damage", 0.0) + 2.2
    if "dot" in mechs and "ignite" in mechs:
        w["dot_damage"] = w.get("dot_damage", 0.0) + 2.8
        w["ailment_effect"] = w.get("ailment_effect", 0.0) + 2.2
        w["fire_damage"] = w.get("fire_damage", 0.0) + 2.0
        w["crit_chance"] = 0.2
        w["crit_multi"] = 0.2
    if "area" in mechs:
        w["area_damage"] = w.get("area_damage", 0.0) + 2.2
    if "projectile" in mechs:
        w["projectile_damage"] = w.get("projectile_damage", 0.0) + 2.4

    base_crit = float(main.get("base_crit") or 0.0)
    if base_crit >= 8.0 or delivery in ("spell", "attack"):
        w["crit_chance"] = 1.8 if base_crit >= 8.0 else 1.2
        w["crit_multi"] = 2.2 if base_crit >= 8.0 else 1.6

    # --- Utility & Mana Weights (calibrated so mana regen never beats spell DPS!) ---
    if delivery == "spell" or "archmage" in names:
        w["mana"] = 0.12
        w["mana_regen"] = 0.45
    if any(int(e.get("spirit_cost") or 0) > 0 for e in kit):
        w["spirit"] = max(w.get("spirit", 0.0), 0.9)

    # --- Defense Weights (calibrated strictly to profile.py multipliers!) ---
    if archetype == "es_ci":
        w["energy_shield"] = 0.28
        w["life"] = 0.0
        w["global_defence"] = 0.75
    elif archetype == "life_evasion":
        w["life"] = 0.38
        w["evasion"] = 0.38
        w["deflection"] = 0.65
        w["energy_shield"] = 0.04
        w["global_defence"] = 0.6
        w["life_regen"] = 0.45
    elif archetype == "life_armour":
        w["life"] = 0.44
        w["armour"] = 0.38
        w["energy_shield"] = 0.0
        w["global_defence"] = 0.65
        w["armour_ele"] = 0.70
        w["life_regen"] = 0.80
        w["recoup"] = 0.45
        w["stun_threshold"] = 0.25

    w["fire_res"] = 0.45
    w["cold_res"] = 0.45
    w["lightning_res"] = 0.45
    w["all_res"] = 1.1
    w["movement_speed"] = 1.2

    # --- Playstyle overrides ---
    if playstyle == "hit_crit":
        w["crit_chance"] = w.get("crit_chance", 1.2) * 1.9
        w["crit_multi"] = w.get("crit_multi", 1.6) * 1.9
        w["penetration"] = w.get("penetration", 1.2) + 1.2
        w["extra_damage"] = w.get("extra_damage", 3.2) + 1.2
        if delivery == "spell":
            w["cast_speed"] = w.get("cast_speed", 3.2) + 1.0
        elif delivery == "attack":
            w["attack_speed"] = w.get("attack_speed", 3.2) + 1.0
    elif playstyle == "dot_ailment":
        w["dot_damage"] = w.get("dot_damage", 1.0) + 3.2
        w["ailment_effect"] = w.get("ailment_effect", 1.0) + 2.4
        primary_dt = dna["damage_types"][0] if dna["damage_types"] else None
        if primary_dt:
            w[f"{primary_dt}_damage"] = w.get(f"{primary_dt}_damage", 0.0) + 1.5
            w[f"{primary_dt}_gem_levels"] = w.get(f"{primary_dt}_gem_levels", 0.0) + 2.0
        w["crit_chance"] = 0.2
        w["crit_multi"] = 0.2
    elif playstyle == "mana_stack":
        w["mana"] = 0.65
        w["mana_regen"] = 1.4
        w["damage_taken_from_mana"] = 2.6
        w["intelligence"] = 1.2
        w["energy_shield"] = 0.28
        w["spirit"] = 1.1

    return w


def _weapon_compat(kit: list[dict[str, Any]]) -> dict[str, Any]:
    """Intersect weapon requirements across the selected kit."""
    req_sets = [
        {str(wn) for wn in (e.get("weapon_requirements") or []) if wn}
        for e in kit
    ]
    req_sets = [s for s in req_sets if s]
    if not req_sets:
        return {"compatible_weapons": [], "weapon_swap_needed": False, "warning": None}
    inter = set.intersection(*req_sets)
    if inter:
        return {"compatible_weapons": sorted(inter), "weapon_swap_needed": False, "warning": None}
    names = ", ".join(str(e.get("name") or "?") for e in kit)
    return {
        "compatible_weapons": [],
        "weapon_swap_needed": True,
        "warning": (
            f"No weapon type satisfies all selected skills ({names}); "
            "a weapon swap is required."
        ),
    }


def _spirit_budget(kit: list[dict[str, Any]]) -> dict[str, Any]:
    """Sum spirit reservations and flag deficits over the base 100 spirit."""
    items = [
        {"name": e.get("name"), "cost": int(e.get("spirit_cost") or 0), "icon": e.get("icon")}
        for e in kit if int(e.get("spirit_cost") or 0) > 0
    ]
    total = sum(i["cost"] for i in items)
    deficit = max(0, total - 100)
    warning = (
        f"Selected skills reserve {total} Spirit, exceeding the base 100 by {deficit}."
        if deficit else None
    )
    return {
        "base_spirit": 100,
        "total_reserved": total,
        "deficit": deficit,
        "items": items,
        "warning": warning,
    }


def _attribute_reqs(kit: list[dict[str, Any]]) -> dict[str, int]:
    """Approximate Lv 20 attribute requirements (scale 1.55, max across kit)."""
    reqs = {"str": 0, "dex": 0, "int": 0}
    for e in kit:
        for key, field in (("str", "req_str"), ("dex", "req_dex"), ("int", "req_int")):
            val = int(e.get(field) or 0)
            if val > 0:
                reqs[key] = max(reqs[key], round(val * 1.55))
    return reqs


def _missing_links(
    kit: list[dict[str, Any]], dna: dict[str, Any], total_reserved: int,
    by_name: dict[str, Any],
) -> list[dict[str, Any]]:
    """Suggest curse / movement / spirit-buff skills missing from the kit."""
    links: list[dict[str, Any]] = []
    selected = {(e.get("name") or "").strip().lower() for e in kit}

    def add(role: str, candidates: tuple[str, ...], reason: str) -> None:
        for cand in candidates:
            key = cand.strip().lower()
            entry = by_name.get(key)
            if entry is None or key in selected:
                continue
            links.append({
                "role": role,
                "skill_name": entry.get("name") or cand,
                "icon": entry.get("icon"),
                "reason": reason,
            })
            return

    has_curse = any(
        "curse" in {str(t).lower() for t in (e.get("tags") or [])}
        or "AppliesCurse" in (e.get("skill_types") or [])
        for e in kit
    )
    if not has_curse:
        dts = set(dna["damage_types"])
        if "fire" in dts:
            add("curse", ("Elemental Weakness", "Temporal Chains"),
                "Curse that exposes fire resistance for fire damage.")
        elif "cold" in dts:
            add("curse", ("Elemental Weakness", "Temporal Chains"),
                "Curse that lowers cold resistance and amplifies cold damage.")
        elif "lightning" in dts:
            add("curse", ("Elemental Weakness", "Temporal Chains"),
                "Curse that lowers lightning resistance and amplifies shock damage.")
        elif "chaos" in dts:
            add("curse", ("Despair",), "Chaos resistance curse for damage amp.")
        elif "physical" in dts:
            add("curse", ("Vulnerability",), "Physical exposure curse for damage amp.")
        else:
            add("curse", ("Vulnerability",), "General curse slot for damage amp.")

    has_travel = any(
        "travel" in {str(t).lower() for t in (e.get("tags") or [])} for e in kit
    )
    if not has_travel:
        dom = dna["dominant_attribute"]
        main_wreqs_l = " ".join(str(w).lower() for w in (dna.get("weapon_requirements") or []))
        if "crossbow" in main_wreqs_l or ("bow" in main_wreqs_l and "crossbow" not in main_wreqs_l):
            add("movement", ("Escape Shot", "Blink"), "Ranged-compatible travel skill.")
        elif "spear" in main_wreqs_l:
            add("movement", ("Disengage", "Escape Shot"), "Spear-compatible travel skill.")
        elif "dagger" in main_wreqs_l:
            add("movement", ("Whirling Blades", "Blink"), "Dagger-compatible travel skill.")
        elif dom == "int":
            add("movement", ("Blink",), "Int-friendly travel skill.")
        elif dom == "dex":
            add("movement", ("Escape Shot", "Vaulting Impact"), "Dex-friendly travel skill.")
        else:
            add("movement", ("Leap Slam", "Shield Charge"), "Str-friendly travel skill.")

    if total_reserved <= 70:
        delivery = dna["delivery"]
        dts = set(dna["damage_types"])
        mechs = set(dna.get("mechanics") or [])
        def_arch = str(dna.get("defense_archetype") or "").lower()
        if delivery == "spell":
            if "chaos" in dts:
                add("spirit_buff", ("Withering Presence", "Blasphemy", "Discipline"),
                    "Chaos spirit aura that stacks Wither for DoT/chaos damage.")
            else:
                add("spirit_buff", ("Archmage", "Blasphemy", "Discipline"),
                    "Spirit skill that boosts spell casting.")
        elif delivery == "attack" and ("poison" in mechs or "chaos" in dts):
            add("spirit_buff", ("Herald of Plague", "Wind Dancer", "Withering Presence"),
                "Poison proliferation spirit buff for chaos/poison attacks.")
        elif delivery == "attack" and "fire" in dts:
            add("spirit_buff", ("Herald of Ash", "Scavenged Plating", "Wind Dancer"),
                "Fire herald synergy for attacks.")
        elif delivery == "attack" and "cold" in dts:
            add("spirit_buff", ("Herald of Ice", "Wind Dancer"),
                "Cold herald synergy for attacks.")
        elif delivery == "attack" and "lightning" in dts:
            add("spirit_buff", ("Herald of Thunder", "Wind Dancer"),
                "Lightning herald synergy for attacks.")
        elif def_arch == "life_armour":
            add("spirit_buff", ("Scavenged Plating", "Herald of Ash", "Berserk", "Overwhelming Presence"),
                "Armour/melee spirit buff matched to Life+Armour builds.")
        elif def_arch == "life_evasion":
            add("spirit_buff", ("Wind Dancer", "Herald of Plague", "Herald of Ash"),
                "Evasion spirit buff matched to Life+Evasion builds.")
        else:
            add("spirit_buff", ("Discipline", "Blasphemy"), "Generic spirit buff.")
    return links


def _recommend_ascendancies(
    tree_data: dict[str, Any], dna: dict[str, Any], stat_weights: dict[str, float],
    playstyle: str = "auto",
    compatible_weapons: list[str] | None = None,
    kit_names: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Rank ascendancies by capped TOP-4 notable stat fit plus gated keyword & thematic bonuses."""
    nodes = tree_data.get("nodes") or {}
    dom = dna["dominant_attribute"]
    attr_classes = CLASS_ATTR_BONUS.get(dom, set())
    dt_set = set(dna["damage_types"])
    mech_set = set(dna["mechanics"])
    main_tags = {str(t).lower() for t in (dna.get("main_tags") or [])}
    main_name_l = str(dna.get("main_skill_name") or "").lower()
    delivery = dna["delivery"]
    archetype = str(dna.get("defense_archetype") or "").lower()
    kit_set = kit_names or set()
    weapon_reqs = {str(w).lower() for w in (compatible_weapons or dna.get("weapon_requirements") or [])}
    is_trap_hazard = (
        "trap" in mech_set or "trap" in main_tags or "trap" in main_name_l
        or "hazard" in main_tags or "mine" in mech_set
        or "detonat" in str(dna.get("raw_mechanics_text") or "").lower()
    )
    is_shield_skill = any(k in w for w in weapon_reqs for k in ("armoured shield", "any shield", "buckler", "targe"))
    is_bow = any("bow" in w and "crossbow" not in w for w in weapon_reqs) or (
        delivery == "attack"
        and "projectile" in mech_set
        and not is_trap_hazard
        and not is_shield_skill
        and not any(k in w for w in weapon_reqs for k in ("crossbow", "mace", "sword", "axe", "quarterstaff", "spear", "dagger", "claw", "talisman", "shield", "buckler", "targe"))
    )
    is_crossbow = any("crossbow" in w for w in weapon_reqs) or "grenade" in mech_set or "grenade" in main_name_l
    is_qstaff = any("quarterstaff" in w for w in weapon_reqs)
    is_melee_slam = any(k in w for w in weapon_reqs for k in ("mace", "axe", "sword", "flail")) or "slam" in mech_set
    is_sword = any("sword" in w for w in weapon_reqs)
    is_dagger_claw = any(k in w for w in weapon_reqs for k in ("dagger", "claw"))
    is_spear = any("spear" in w for w in weapon_reqs)
    is_talisman = any("talisman" in w for w in weapon_reqs) or any(k in main_tags for k in ("shapeshift", "bear", "wolf"))
    is_plant_spell = delivery == "spell" and "plant" in main_tags
    is_totem = delivery == "totem" or "totem" in main_tags or "totem" in main_name_l
    is_poison = "poison" in mech_set or "poison" in dt_set or "chaos" in dt_set
    is_shield_block = is_shield_skill or any(k in weapon_reqs for k in ("shield", "one hand sword", "one hand mace", "axe", "flail")) or "block" in mech_set or "guard" in mech_set

    # Gate KEYWORD_BONUS so unrelated notables (e.g. Invoker's ES/Chill/Shock) never hijack other archetypes.
    active_kw_bonus: dict[str, int] = {}
    if "archmage" in kit_set or playstyle == "mana_stack":
        active_kw_bonus["archmage"] = KEYWORD_BONUS["archmage"]
    if delivery == "spell" or playstyle == "mana_stack":
        active_kw_bonus["mana"] = KEYWORD_BONUS["mana"]
    if archetype == "es_ci":
        active_kw_bonus["energy shield"] = KEYWORD_BONUS["energy shield"]
    if "fire" in dt_set:
        active_kw_bonus["ignite"] = KEYWORD_BONUS["ignite"]
    if "cold" in dt_set:
        active_kw_bonus["chill"] = KEYWORD_BONUS["chill"]
    if "lightning" in dt_set:
        active_kw_bonus["shock"] = KEYWORD_BONUS["shock"]
    if "curse" in mech_set:
        active_kw_bonus["curse"] = KEYWORD_BONUS["curse"]
    if delivery == "minion":
        active_kw_bonus["minion"] = KEYWORD_BONUS["minion"]
    if "slam" in mech_set:
        active_kw_bonus["slam"] = KEYWORD_BONUS["slam"]
    if "projectile" in mech_set:
        active_kw_bonus["projectile"] = KEYWORD_BONUS["projectile"]
    if "channelling" in mech_set:
        active_kw_bonus["channelling"] = KEYWORD_BONUS["channelling"]

    results: list[dict[str, Any]] = []
    for cls in tree_data.get("classes") or []:
        cls_name = cls.get("name") or ""
        for asc in cls.get("ascendancies") or []:
            asc_name = asc.get("name") or ""
            notables = [
                n for n in nodes.values()
                if n.get("ascendancy") == asc_name and n.get("is_notable")
            ]
            # Sum ONLY the Top 4 notables, capping single-notable defense inflation (e.g. 15% Life -> 360)
            score_arch = "minion" if delivery == "minion" else ("totem" if delivery == "totem" else ("shapeshift" if is_talisman else ""))
            notable_scores: list[float] = []
            for node in notables:
                stats = node.get("stats") or []
                ns = min(45.0, float(score_stat_lines(stats, stat_weights, archetype=score_arch)["total"]))
                text = ((node.get("name") or "") + " " + " ".join(stats)).lower()
                for kw, bonus in active_kw_bonus.items():
                    if kw in text:
                        ns += bonus
                for dt in dt_set:
                    if dt in text:
                        ns += 8
                for mech in mech_set:
                    if mech in text:
                        ns += 6
                if delivery in text:
                    ns += 10
                notable_scores.append(ns)
            notable_scores.sort(reverse=True)
            score = sum(notable_scores[:4])
            if cls_name in attr_classes:
                score += 18

            # --- Smart ascendancy affinity scoring across all 10 PoE 2 1.0 classes ---
            asc_name_l = asc_name.lower()
            if asc_name_l in _ATTACK_ONLY_ASCENDANCIES and delivery in ("spell", "minion"):
                score -= 75.0
            if asc_name_l in _CASTER_ONLY_ASCENDANCIES and delivery == "attack":
                score -= 55.0
            if asc_name_l == "invoker" and delivery in ("minion", "totem", "spell"):
                score -= 65.0

            # Thematic Attack / Weapon / Minion / Totem / Trap / Shapeshift bonuses
            is_concoction = "concoction" in main_name_l
            if delivery == "attack":
                if is_concoction:
                    if asc_name_l == "pathfinder":
                        score += 135
                    elif asc_name_l == "deadeye":
                        score -= 40
                    elif asc_name_l == "invoker":
                        score -= 45
                elif is_bow:
                    if is_poison or playstyle == "dot_ailment":
                        if asc_name_l == "pathfinder":
                            score += 135
                        elif asc_name_l == "deadeye":
                            score += 75
                        elif asc_name_l == "assassin":
                            score += 55
                    else:
                        if asc_name_l == "deadeye":
                            score += 115
                        elif asc_name_l == "pathfinder":
                            score += 65
                    if asc_name_l == "invoker":
                        score -= 20
                    elif asc_name_l in ("smith of kitava", "titan", "warbringer"):
                        score -= 60
                elif is_crossbow:
                    if asc_name_l == "witchhunter":
                        score += 110
                    elif asc_name_l == "tactician":
                        score += 95
                    elif asc_name_l == "gemling legionnaire":
                        score += 80
                    elif asc_name_l == "invoker":
                        score -= 30
                elif is_spear:
                    if asc_name_l == "amazon":
                        score += 110
                    elif asc_name_l == "ritualist":
                        score += 75
                    elif asc_name_l == "spirit walker":
                        score += 65
                    elif asc_name_l == "invoker":
                        score -= 30
                elif is_talisman:
                    if asc_name_l == "shaman":
                        score += 115
                    elif asc_name_l == "oracle":
                        score += 90
                    elif asc_name_l == "invoker":
                        score -= 35
                elif is_qstaff:
                    if asc_name_l == "invoker":
                        score += 110
                    elif asc_name_l == "martial artist":
                        score += 80
                    elif asc_name_l == "acolyte of chayula":
                        score += 65
                elif is_shield_skill:
                    if asc_name_l == "knight":
                        score += 115
                    elif asc_name_l == "warbringer":
                        score += 85
                    elif asc_name_l == "smith of kitava":
                        score += 70
                    elif asc_name_l == "invoker":
                        score -= 35
                elif is_melee_slam and not is_talisman:
                    if asc_name_l == "titan":
                        score += 82
                    elif asc_name_l == "warbringer":
                        score += 65
                    elif asc_name_l == "smith of kitava":
                        score += 48
                    elif asc_name_l == "master at arms":
                        score += 78 if is_sword else 52
                    elif asc_name_l == "knight":
                        score += 58 if is_shield_block else 36

            if is_sword and delivery == "attack":
                if asc_name_l == "master at arms":
                    score += 45
                elif asc_name_l == "knight":
                    score += 22

            if is_dagger_claw:
                if asc_name_l == "assassin":
                    score += 110
                elif asc_name_l == "infiltrator":
                    score += 75
                elif asc_name_l == "acolyte of chayula" and "chaos" in dt_set:
                    score += 55
                elif asc_name_l == "invoker":
                    score -= 30

            if is_trap_hazard:
                if asc_name_l == "infiltrator":
                    score += 110
                elif asc_name_l == "assassin":
                    score += 60
                elif asc_name_l == "acolyte of chayula" and "chaos" in dt_set:
                    score += 40
                elif asc_name_l == "invoker":
                    score -= 30

            if is_poison and asc_name_l == "assassin":
                score += 45 if delivery == "attack" else 28

            if "chaos" in dt_set and asc_name_l == "assassin":
                score += 20

            if is_totem:
                if asc_name_l == "warbringer":
                    score += 115
                elif asc_name_l == "titan":
                    score += 85
                elif asc_name_l == "tactician":
                    score += 60
                elif asc_name_l == "invoker":
                    score -= 40

            if is_plant_spell:
                if asc_name_l == "oracle":
                    score += 115
                elif asc_name_l == "shaman":
                    score += 85
                elif asc_name_l == "blood mage":
                    score += 35

            if delivery == "minion":
                if asc_name_l == "infernalist":
                    score += 115
                elif asc_name_l == "lich":
                    score += 105
                elif asc_name_l == "abyssal lich":
                    score += 85
                elif asc_name_l == "disciple of varashta":
                    score += 65
                elif asc_name_l in ("invoker", "martial artist"):
                    score -= 60

            if playstyle == "hit_crit" and asc_name_l == "assassin":
                score += 28
            if playstyle == "dot_ailment" and is_poison and asc_name_l == "assassin":
                score += 32

            # Thematic caster bonuses when delivery == "spell"
            if delivery == "spell":
                if "fire" in dt_set:
                    if asc_name_l == "infernalist":
                        score += 45
                    elif asc_name_l == "stormweaver":
                        score += 25
                    elif asc_name_l == "chronomancer":
                        score += 22
                    elif asc_name_l == "blood mage":
                        score += 18
                    elif asc_name_l == "lich":
                        score += 15
                if "cold" in dt_set or "lightning" in dt_set:
                    if asc_name_l == "stormweaver":
                        score += 105
                    elif asc_name_l == "chronomancer":
                        score += 55
                    elif asc_name_l == "blood mage":
                        score += 28
                    elif asc_name_l == "lich":
                        score += 22
                    elif asc_name_l == "oracle":
                        score += 18
                    elif asc_name_l == "invoker":
                        score -= 10
                if "chaos" in dt_set:
                    if asc_name_l == "lich":
                        score += 40
                    elif asc_name_l == "blood mage":
                        score += 30
                    elif asc_name_l == "acolyte of chayula":
                        score += 22
                if "bone" in main_tags or (
                    "physical" in dt_set
                    and "plant" not in main_tags
                    and not any(e in dt_set for e in ("fire", "cold", "lightning", "chaos"))
                ):
                    if asc_name_l == "blood mage":
                        score += 95
                    elif asc_name_l == "lich":
                        score += 55
                    elif asc_name_l == "oracle":
                        score += 35

            # Playstyle thematic bonuses
            if playstyle == "mana_stack" and delivery == "spell":
                if asc_name_l == "stormweaver":
                    score += 35
                elif asc_name_l == "chronomancer":
                    score += 20
                elif asc_name_l == "lich":
                    score += 15
            if playstyle == "dot_ailment" and "fire" in dt_set:
                if asc_name_l == "infernalist":
                    score += 35
                elif asc_name_l == "blood mage":
                    score += 15

            reasons: list[str] = []
            if cls_name in attr_classes:
                reasons.append(f"Class aligns with dominant attribute ({dom}).")
            if dt_set:
                reasons.append("Notables scale " + "/".join(sorted(dt_set)) + " damage.")
            if mech_set:
                reasons.append("Notables interact with " + "/".join(sorted(mech_set)[:3]) + " mechanics.")
            key_notables = sorted(str(n.get("name") or "") for n in notables)[:4]
            results.append({
                "class_name": cls_name,
                "ascendancy": asc_name,
                "score": round(score, 1),
                "reasons": reasons[:3],
                "key_notables": key_notables,
            })
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:3]


def _recommend_keystones(
    tree_data: dict[str, Any], dna: dict[str, Any], stat_weights: dict[str, float],
    kit_names: set[str], playstyle: str = "auto",
) -> list[dict[str, Any]]:
    """Rank non-ascendancy keystones by stat fit plus archetype synergies."""
    nodes = tree_data.get("nodes") or {}
    archetype = dna["defense_archetype"]
    results: list[dict[str, Any]] = []
    for node in nodes.values():
        if not node.get("is_keystone") or node.get("ascendancy"):
            continue
        name = str(node.get("name") or "")
        name_l = name.lower()
        if name_l == "chaos inoculation" and archetype != "es_ci":
            continue
        if name_l == "blood magic" and ("archmage" in kit_names or archetype == "es_ci"):
            continue
        stats = node.get("stats") or []
        score = float(score_stat_lines(stats, stat_weights)["total"])
        text = (name + " " + " ".join(stats)).lower()
        pros: list[str] = []
        if "chaos inoculation" in text and archetype == "es_ci":
            score += 80
            pros.append("Chaos Inoculation anchors the ES/CI defense plan.")
        if ("eldritch battery" in text or "mind over matter" in text) and (
            dna["delivery"] == "spell" or "archmage" in kit_names
        ):
            score += 40
            pros.append("Mana/reservation synergy for spell casting.")
        if "avatar of fire" in text and dna["damage_types"] == ["fire"]:
            score += 40
            pros.append("Converts damage to pure fire.")
        if "iron reflexes" in text and archetype == "life_armour":
            score += 40
            pros.append("Armour-focused defense synergy.")

        # Playstyle: mana_stack bonus for Eldritch Battery / Mind Over Matter
        if playstyle == "mana_stack":
            if "eldritch battery" in text or "mind over matter" in text:
                score += 55

        reqs = [a.capitalize() for a in ("strength", "dexterity", "intelligence") if a in text]
        results.append({
            "node_id": node.get("id"),
            "name": name,
            "stats": stats,
            "fit_score": round(score, 2),
            "pros": pros,
            "requirement": ", ".join(reqs) if reqs else None,
        })
    results.sort(key=lambda r: r["fit_score"], reverse=True)
    return results[:6]


def analyze_skill_kit(
    main_skill: str,
    secondary_skills: list[str] | None,
    catalog: dict[str, Any],
    tree_data: dict[str, Any],
    defense_pref: str = "auto",
    playstyle: str = "auto",
) -> dict[str, Any]:
    """Analyze a skill kit: DNA, weapons, spirit, links, ascendancy/keystone picks."""
    # Normalize playstyle
    active_playstyle = playstyle if playstyle in _VALID_PLAYSTYLES else "auto"

    main, kit = _resolve_kit(main_skill, secondary_skills, catalog)
    by_name = catalog.get("by_name") or {}
    dna = _derive_dna(main, kit, defense_pref)
    dna["playstyle"] = active_playstyle
    spirit = _spirit_budget(kit)
    stat_weights = _build_stat_weights(dna, main, kit, dna["defense_archetype"], active_playstyle)
    dna["stat_weights"] = stat_weights
    kit_names = {(e.get("name") or "").strip().lower() for e in kit}

    all_classes = [
        {
            "class_name": str(cls.get("name") or ""),
            "ascendancies": [
                str(a.get("name") or "")
                for a in (cls.get("ascendancies") or [])
                if a.get("name")
            ],
        }
        for cls in (tree_data.get("classes") or [])
        if cls.get("name")
    ]

    weapon_compat = _weapon_compat(kit)

    return {
        "main_skill": _skill_summary(main),
        "secondary_skills": [_skill_summary(e) for e in kit[1:]],
        "dna": dna,
        "weapon_compatibility": weapon_compat,
        "spirit_budget": spirit,
        "attribute_reqs": _attribute_reqs(kit),
        "missing_links": _missing_links(kit, dna, spirit["total_reserved"], by_name),
        "recommended_ascendancies": _recommend_ascendancies(
            tree_data, dna, stat_weights, active_playstyle,
            compatible_weapons=weapon_compat.get("compatible_weapons"),
            kit_names=kit_names,
        ),
        "recommended_keystones": _recommend_keystones(tree_data, dna, stat_weights, kit_names, active_playstyle),
        "all_classes": all_classes,
    }
