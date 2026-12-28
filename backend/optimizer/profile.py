"""Build profiling, gap detection, and PoE 2 stat-line scoring."""

from __future__ import annotations

import re
from typing import Any

MODES = ("balanced", "dps", "defense")

_TAG_RE = re.compile(r"\{[^}]*\}")
_RANGE_RE = re.compile(r"\(\s*(-?\d+(?:\.\d+)?)\s*-\s*(-?\d+(?:\.\d+)?)\s*\)")

# Offence / Defence / Utility bucket classification for summary breakdowns
_OFFENSE_BUCKETS = frozenset({
    "spell_damage", "attack_damage", "elemental_damage", "fire_damage",
    "cold_damage", "lightning_damage", "chaos_damage", "physical_damage",
    "dot_damage", "gem_levels", "fire_gem_levels", "cold_gem_levels",
    "lightning_gem_levels", "chaos_gem_levels", "physical_gem_levels",
    "spell_gem_levels", "attack_gem_levels", "minion_gem_levels",
    "cast_speed", "attack_speed", "skill_speed", "crit_chance", "crit_multi",
    "extra_damage", "more_damage", "penetration", "ailment_effect",
    "area_damage", "aoe", "projectile_damage", "melee_damage", "weapon_damage",
    "curse_effect",
})
_DEFENSE_BUCKETS = frozenset({
    "life", "energy_shield", "armour", "evasion", "block",
    "fire_res", "cold_res", "lightning_res", "chaos_res",
    "all_res", "max_res", "damage_taken_from_mana", "global_defence",
})


def _clean_and_average_ranges(line: str) -> str:
    text = _TAG_RE.sub("", line).strip()

    def _avg(match: re.Match[str]) -> str:
        lo, hi = float(match.group(1)), float(match.group(2))
        val = (lo + hi) / 2.0
        return str(int(val)) if val.is_integer() else f"{val:.2f}"

    return re.sub(r"\s{2,}", " ", _RANGE_RE.sub(_avg, text))


# Stat-line regex matchers: (compiled_regex, extractor(match) -> list[(bucket, numeric_value, label)])
_PATTERNS: list[tuple[re.Pattern[str], Any]] = [
    # Gem / Skill Levels
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+Level\s+of\s+all\s+(Fire|Cold|Lightning|Chaos|Physical|Spell|Attack|Minion)?\s*(?:(Spell|Attack|Minion)\s+)?(?:Skill\s+Gems|Skills)", re.I),
        lambda m: [
            (
                f"{(m.group(2) or m.group(3)).lower()}_gem_levels"
                if (m.group(2) or m.group(3))
                else "gem_levels",
                float(m.group(1)),
                f"+{float(m.group(1)):g} {(m.group(2) or m.group(3) or 'All').title()} Skills",
            )
        ],
    ),
    # Spell / Attack Area Damage (e.g. "35% increased Spell Area Damage")
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+(increased|more)\s+(Spell|Attack)\s+Area\s+Damage", re.I),
        lambda m: [
            ("more_damage" if m.group(2).lower() == "more" else f"{m.group(3).lower()}_damage", float(m.group(1)), f"{m.group(1)}% {m.group(2)} {m.group(3).title()} Area Dmg"),
            ("area_damage", float(m.group(1)) * 0.5, ""),
        ],
    ),
    # Area of Effect
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Area\s+of\s+Effect(?:\s+for\s+(?:Attacks|Spells|Curses))?", re.I),
        lambda m: [("aoe", float(m.group(1)), f"+{float(m.group(1)):g}% AoE")],
    ),
    # Melee Damage
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+(increased|more)\s+Melee\s+Damage", re.I),
        lambda m: [("more_damage" if m.group(2).lower() == "more" else "melee_damage", float(m.group(1)), f"{m.group(1)}% {m.group(2)} Melee Dmg")],
    ),
    # Weapon-specific Damage
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+(?:Attack\s+)?Damage\s+with\s+(Bows|Crossbows|Maces|Quarterstaves|Spears|Swords|Axes|One Handed Weapons|Two Handed Weapons|Melee Weapons)", re.I),
        lambda m: [("weapon_damage", float(m.group(1)), f"+{float(m.group(1)):g}% {m.group(2)} Dmg")],
    ),
    # More / Increased Spell, Attack, Elemental, Damage Types
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+(increased|more)\s+(Spell|Attack|Elemental|Fire|Cold|Lightning|Chaos|Physical|Area|Projectile|Damage over Time|Ignite|Poison|Bleed)\s+Damage", re.I),
        lambda m: _damage_match(m),
    ),
    # Gain X% of Damage as Extra Y Damage
    (
        re.compile(r"Gain\s+(\d+(?:\.\d+)?)%\s+of\s+(?:[A-Za-z]+\s+)?Damage\s+as\s+Extra\s+(Fire|Cold|Lightning|Chaos|Physical|Elemental)\s+Damage", re.I),
        lambda m: [
            ("extra_damage", float(m.group(1)), f"{float(m.group(1)):g}% Extra {m.group(2).title()} Dmg"),
            (f"{m.group(2).lower()}_damage" if m.group(2).lower() != "elemental" else "elemental_damage", float(m.group(1)) * 0.5, ""),
        ],
    ),
    # Skill / Cast / Attack speed
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Skill\s+Speed", re.I),
        lambda m: [("skill_speed", float(m.group(1)), f"+{float(m.group(1)):g}% Skill Speed")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Cast\s+Speed", re.I),
        lambda m: [("cast_speed", float(m.group(1)), f"+{float(m.group(1)):g}% Cast Speed")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Attack\s+Speed", re.I),
        lambda m: [("attack_speed", float(m.group(1)), f"+{float(m.group(1)):g}% Attack Speed")],
    ),
    # Critical Hit Chance & Critical Damage Bonus (including Critical Spell/Attack Damage Bonus)
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+(?:Spell\s+|Attack\s+)?Critical\s+(?:Hit\s+)?Chance", re.I),
        lambda m: [("crit_chance", float(m.group(1)), f"+{float(m.group(1)):g}% Crit Chance")],
    ),
    (
        re.compile(r"\+?(\d+(?:\.\d+)?)%\s+(?:to\s+|increased\s+)?Critical\s+(?:Spell\s+|Attack\s+)?Damage\s+(?:Bonus|Multiplier)", re.I),
        lambda m: [("crit_multi", float(m.group(1)), f"+{float(m.group(1)):g}% Crit Damage")],
    ),
    # Penetration & Exposure
    (
        re.compile(r"Penetrates\s+(\d+(?:\.\d+)?)%\s+(?:of\s+)?(?:Enemy\s+)?(Fire|Cold|Lightning|Elemental|Chaos)?\s*Resistances?", re.I),
        lambda m: [("penetration", float(m.group(1)), f"Pen {float(m.group(1)):g}% {(m.group(2) or 'Res').title()}")],
    ),
    (
        re.compile(r"Exposure\s+you\s+inflict\s+lowers\s+Resistances\s+by\s+an\s+additional\s+(\d+(?:\.\d+)?)%", re.I),
        lambda m: [("penetration", float(m.group(1)) * 2.0, f"-{float(m.group(1)):g}% Exposure")],
    ),
    # Curse Magnitudes
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Curse\s+Magnitudes?", re.I),
        lambda m: [("curse_effect", float(m.group(1)), f"+{float(m.group(1)):g}% Curse Mag")],
    ),
    # Maximum Resistances
    (
        re.compile(r"\+(\d+(?:\.\d+)?)%\s+to\s+Maximum\s+(Fire|Cold|Lightning|Chaos|all\s+Elemental)\s+Resistances?", re.I),
        lambda m: [("max_res", float(m.group(1)), f"+{float(m.group(1)):g}% Max {(m.group(2)).title()} Res")],
    ),
    # Elemental / Chaos Resistances
    (
        re.compile(r"\+(\d+(?:\.\d+)?)%\s+to\s+all\s+Elemental\s+Resistances", re.I),
        lambda m: [("all_res", float(m.group(1)), f"+{float(m.group(1)):g}% All Ele Res")],
    ),
    (
        re.compile(r"\+(\d+(?:\.\d+)?)%\s+to\s+(Fire|Cold|Lightning|Chaos)\s+Resistance", re.I),
        lambda m: [(f"{m.group(2).lower()}_res", float(m.group(1)), f"+{float(m.group(1)):g}% {m.group(2).title()} Res")],
    ),
    # Flat & % Life / ES / Mana / Spirit / Armour / Evasion
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+maximum\s+Life", re.I),
        lambda m: [("life", float(m.group(1)), f"+{float(m.group(1)):g} Life")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+maximum\s+Life", re.I),
        lambda m: [("life", float(m.group(1)) * 12.0, f"+{float(m.group(1)):g}% Max Life")],
    ),
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+maximum\s+Energy\s+Shield", re.I),
        lambda m: [("energy_shield", float(m.group(1)), f"+{float(m.group(1)):g} ES")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+(?:maximum\s+)?Energy\s+Shield", re.I),
        lambda m: [("energy_shield", float(m.group(1)) * 3.5, f"+{float(m.group(1)):g}% ES")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Armour,\s*Evasion\s+and\s+Energy\s+Shield", re.I),
        lambda m: [("global_defence", float(m.group(1)), f"+{float(m.group(1)):g}% Global Defences")],
    ),
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+Armour", re.I),
        lambda m: [("armour", float(m.group(1)) * 0.25, f"+{float(m.group(1)):g} Armour")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Armour", re.I),
        lambda m: [("armour", float(m.group(1)) * 1.5, f"+{float(m.group(1)):g}% Armour")],
    ),
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+Evasion(?:\s+Rating)?", re.I),
        lambda m: [("evasion", float(m.group(1)) * 0.25, f"+{float(m.group(1)):g} Evasion")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Evasion(?:\s+Rating)?", re.I),
        lambda m: [("evasion", float(m.group(1)) * 1.5, f"+{float(m.group(1)):g}% Evasion")],
    ),
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+Spirit", re.I),
        lambda m: [("spirit", float(m.group(1)), f"+{float(m.group(1)):g} Spirit")],
    ),
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+maximum\s+Mana", re.I),
        lambda m: [("mana", float(m.group(1)), f"+{float(m.group(1)):g} Mana")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Mana\s+Regeneration\s+Rate", re.I),
        lambda m: [("mana_regen", float(m.group(1)), f"+{float(m.group(1)):g}% Mana Regen")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+of\s+Damage\s+is\s+taken\s+from\s+Mana\s+before\s+Life", re.I),
        lambda m: [("damage_taken_from_mana", float(m.group(1)), f"{float(m.group(1)):g}% MoM")],
    ),
    (
        re.compile(r"\+?(\d+(?:\.\d+)?)%\s+(?:increased\s+|to\s+)?Block\s+chance", re.I),
        lambda m: [("block", float(m.group(1)), f"+{float(m.group(1)):g}% Block")],
    ),
    # Movement Speed
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Movement\s+Speed", re.I),
        lambda m: [("movement_speed", float(m.group(1)), f"+{float(m.group(1)):g}% Move Speed")],
    ),
    # Attributes
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+all\s+Attributes", re.I),
        lambda m: [("all_attributes", float(m.group(1)), f"+{float(m.group(1)):g} All Attr")],
    ),
    (
        re.compile(r"\+(\d+(?:\.\d+)?)\s+to\s+(Strength|Dexterity|Intelligence)", re.I),
        lambda m: [(m.group(2).lower(), float(m.group(1)), f"+{float(m.group(1)):g} {m.group(2)[:3].title()}")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+(Strength|Dexterity|Intelligence)", re.I),
        lambda m: [(m.group(2).lower(), float(m.group(1)) * 2.0, f"+{float(m.group(1)):g}% {m.group(2).title()}")],
    ),
    # Ailments (including Freeze Buildup, Flammability, Shock Chance, Chill/Freeze Duration)
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+(?:Magnitude|Effect)\s+of\s+(?:Ignite|Shock|Ailments|Non-Damaging\s+Ailments)", re.I),
        lambda m: [("ailment_effect", float(m.group(1)), f"+{float(m.group(1)):g}% Ailment Effect")],
    ),
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+(Freeze\s+Buildup|Flammability\s+Magnitude|Shock\s+Chance|Chance\s+to\s+Shock|Chance\s+to\s+Ignite|Chill\s+Magnitude|Chill\s+and\s+Freeze\s+Duration|Chill\s+Duration)", re.I),
        lambda m: [("ailment_effect", float(m.group(1)), f"+{float(m.group(1)):g}% {m.group(2).title()}")],
    ),
    # Conditional Hit Damage (ailments, crit recently, hindered, heavy stunned)
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Damage\s+(?:with\s+Hits\s+against\s+Enemies\s+affected\s+by\s+Ailments|if\s+you've\s+dealt\s+a\s+Critical\s+Hit|with\s+Hits\s+against\s+Hindered\s+Enemies|against\s+Heavy\s+Stunned\s+enemies)", re.I),
        lambda m: [("elemental_damage", float(m.group(1)) * 0.65, f"+{float(m.group(1)):g}% Cond. Hit Dmg")],
    ),
    # Flat added damage (e.g. Adds 10 to 20 Fire Damage)
    (
        re.compile(r"Adds\s+(\d+(?:\.\d+)?)\s+to\s+(\d+(?:\.\d+)?)\s+(Fire|Cold|Lightning|Chaos|Physical)\s+Damage", re.I),
        lambda m: [
            (f"{m.group(3).lower()}_damage", (float(m.group(1)) + float(m.group(2))) * 0.25, f"Adds {m.group(1)}-{m.group(2)} {m.group(3).title()}"),
        ],
    ),
    # Generic increased damage
    (
        re.compile(r"(\d+(?:\.\d+)?)%\s+increased\s+Damage$", re.I),
        lambda m: [("elemental_damage", float(m.group(1)) * 0.9, f"+{float(m.group(1)):g}% Damage")],
    ),
]


def _damage_match(m: re.Match[str]) -> list[tuple[str, float, str]]:
    val = float(m.group(1))
    kind = m.group(2).lower()
    dmg = m.group(3).lower()
    if dmg in ("damage over time", "ignite", "poison", "bleed"):
        bucket = "dot_damage"
        label = f"{val:g}% {kind} {dmg.title()} Dmg"
    else:
        bucket = f"{dmg}_damage"
        label = f"{val:g}% {kind} {dmg.title()} Dmg"
    if kind == "more":
        return [("more_damage", val, label), (bucket, val * 0.4, "")]
    return [(bucket, val, label)]


def score_stat_lines(
    stat_lines: list[str],
    stat_weights: dict[str, float],
    archetype: str = "",
) -> dict[str, Any]:
    """Score PoE 2 modifier lines against *stat_weights* into offense/defense/utility totals."""
    offense = 0.0
    defense = 0.0
    utility = 0.0
    reasons: list[tuple[float, str]] = []
    is_minion = archetype == "minion"

    for raw in stat_lines or ():
        if not isinstance(raw, str) or not raw.strip():
            continue
        cleaned = _clean_and_average_ranges(raw)
        low = cleaned.lower()

        # Ignore minion/companion/ally-only stats for non-minion builds.
        if not is_minion and any(
            kw in low for kw in ("minions have", "minions deal", "companions have", "companions deal", "while your companion", "allies in your presence", "totems have", "totems deal")
        ):
            continue
        # Ignore niche / incompatible conditional stats that inflate passive scores artificially.
        if any(kw in low for kw in (
            "while shapeshifted",
            "per curse on you",
            "with spells that cost life",
            "if a minion has been killed",
            "while parrying",
            "successfully parrying",
            "exited your presence",
        )):
            continue
        if "while wielding a martial weapon" in low and float(stat_weights.get("spell_damage", 0.0)) > float(stat_weights.get("attack_damage", 0.0)):
            continue
        # Penalize severe downsides explicitly.
        if "bypasses energy shield" in low and float(stat_weights.get("energy_shield", 0.0)) > 0.15:
            m_byp = re.search(r"(\d+(?:\.\d+)?)%\s+of\s+damage\s+taken\s+bypasses\s+energy\s+shield", low)
            if m_byp:
                pen = -float(m_byp.group(1)) * 4.0
                defense += pen
                reasons.append((abs(pen), f"Downside: {m_byp.group(1)}% bypasses ES ({pen:.1f})"))
            continue

        # Handle negative modifiers & discount local/conditional modifiers accurately.
        scale = 0.35 if low.startswith("bonded:") else 1.0
        if "from equipped " in low:
            # Single-slot local % defense is ~25% of global % defense!
            scale *= 0.25
        if "if you've used a mana flask" in low:
            scale *= 0.35
        elif "while on full energy shield" in low:
            scale *= 0.55
        elif "if you haven't dealt a critical hit recently" in low:
            scale *= 0.25
        if "reduced " in low and "reduced mana cost" not in low and "reduced flask" not in low and "reduced attribute" not in low:
            scale *= -1.0

        for pattern, extractor in _PATTERNS:
            for match in pattern.finditer(cleaned):
                # Preserve leading '-' sign immediately before the matched number/token.
                sign = -1.0 if (match.start() > 0 and cleaned[match.start() - 1] == "-") else 1.0
                # Also check if '+' in pattern skipped a '-' right before pattern start.
                if match.group(0).startswith("+"):
                    sign = 1.0
                elif re.search(r"-\s*$", cleaned[:match.start()]):
                    sign = -1.0
                for bucket, amount, label in extractor(match):
                    # Element-aware gating: never reward Fire flammability/pen on a pure Cold build!
                    g0 = match.group(0).lower()
                    if bucket == "penetration":
                        if "fire" in g0 and float(stat_weights.get("fire_damage", 0.0)) < 0.5:
                            continue
                        if "cold" in g0 and float(stat_weights.get("cold_damage", 0.0)) < 0.5:
                            continue
                        if "lightning" in g0 and float(stat_weights.get("lightning_damage", 0.0)) < 0.5:
                            continue
                    if bucket == "ailment_effect":
                        if ("flammability" in g0 or "ignite" in g0) and float(stat_weights.get("fire_damage", 0.0)) < 0.5:
                            continue
                        if ("freeze" in g0 or "chill" in g0) and float(stat_weights.get("cold_damage", 0.0)) < 0.5:
                            continue
                        if "shock" in g0 and float(stat_weights.get("lightning_damage", 0.0)) < 0.5:
                            continue
                    weight = float(stat_weights.get(bucket, 0.0))
                    if weight == 0.0 or amount == 0.0:
                        continue
                    pts = amount * weight * scale * sign
                    if bucket in _OFFENSE_BUCKETS:
                        offense += pts
                    elif bucket in _DEFENSE_BUCKETS:
                        defense += pts
                    else:
                        utility += pts
                    if label and abs(pts) >= 0.5:
                        reasons.append((abs(pts), f"{label} ({pts:+.1f})"))

        # Catch explicit negative `-X% to Maximum ... Resistance` lines not matched by `+` regex.
        for m_neg in re.finditer(r"-(\d+(?:\.\d+)?)%\s+to\s+(?:all\s+)?Maximum\s+(?:Fire|Cold|Lightning|Chaos|Elemental)\s+Resistances?", cleaned, re.I):
            pen = -float(m_neg.group(1)) * float(stat_weights.get("max_res", 14.0))
            defense += pen
            reasons.append((abs(pen), f"Downside: -{m_neg.group(1)}% Max Res ({pen:.1f})"))

    reasons.sort(key=lambda x: -x[0])
    total = offense + defense + utility
    return {
        "offense": round(offense, 2),
        "defense": round(defense, 2),
        "utility": round(utility, 2),
        "total": round(total, 2),
        "matched_reasons": [lbl for _, lbl in reasons[:5]],
    }


def _infer_archetype_and_elements(parsed_build: dict[str, Any], compiled_data: dict[str, Any] | None) -> tuple[str, list[str], bool, bool]:
    skills = parsed_build.get("skills") or {}
    main_skill = str(skills.get("main_skill") or "").lower()
    supports = " ".join(str(s).lower() for s in (skills.get("main_supports") or ()))
    stats = parsed_build.get("player_stats") or {}

    weapon = (parsed_build.get("equipped_items") or {}).get("Weapon 1") or {}
    wep_text = " ".join([
        str(weapon.get("base_type") or ""),
        " ".join(weapon.get("explicits") or ()),
        " ".join(weapon.get("implicits") or ()),
    ]).lower()

    node_text = ""
    if compiled_data and isinstance(compiled_data.get("tree"), dict):
        nodes = compiled_data["tree"].get("nodes") or {}
        alloc = (parsed_build.get("tree") or {}).get("allocated_nodes") or ()
        sample_stats = []
        for nid in alloc:
            nd = nodes.get(str(nid))
            if nd and nd.get("stats"):
                sample_stats.extend(nd["stats"])
        node_text = " ".join(sample_stats).lower()

    blob = f"{main_skill} {supports} {wep_text}"
    spell_signals = (
        ("spell" in blob) or ("wand" in wep_text) or ("staff" in wep_text)
        or any(k in main_skill for k in (
            "flameblast", "fireball", "spark", "arc", "comet", "ice nova",
            "detonate dead", "bonestorm", "essence drain", "contagion",
            "ball lightning", "frostbolt", "ember fusillade", "solar orb",
        ))
    )
    minion_signals = any(k in main_skill for k in ("skeleton", "zombie", "minion", "spectre", "skeletal", "raging spirit", "raise "))
    if minion_signals:
        archetype = "minion"
    elif spell_signals:
        archetype = "spell_caster"
    elif any(k in wep_text for k in ("bow", "crossbow", "spear", "mace", "sword", "axe", "quarterstaff", "dagger", "claw", "flail")):
        archetype = "attack"
    else:
        archetype = "spell_caster" if "spell damage" in node_text else "attack"

    elem_scores = {"fire": 0.0, "cold": 0.0, "lightning": 0.0, "chaos": 0.0, "physical": 0.0}
    keywords = {
        "fire": ("fire", "flame", "ignite", "ember", "pyro", "infernal", "magma", "meteor", "incinerate", "solar", "volcan"),
        "cold": ("cold", "frost", "ice", "freeze", "chill", "comet", "glacial", "hypotherm", "arctic"),
        "lightning": ("lightning", "spark", "arc", "shock", "storm", "voltaic", "thunder", "conduit", "tempest"),
        "chaos": ("chaos", "poison", "wither", "contagion", "essence drain", "hexblast", "despair", "profane"),
        "physical": ("physical", "bleed", "impale", "bone", "sunder", "slam", "seismic", "earthshatter"),
    }
    for elem, kws in keywords.items():
        for kw in kws:
            if kw in main_skill:
                elem_scores[elem] += 5.0
            if kw in supports:
                elem_scores[elem] += 2.0
            if kw in wep_text:
                elem_scores[elem] += 2.0
            if kw in node_text:
                elem_scores[elem] += min(3.0, node_text.count(kw) * 0.25)

    if (stats.get("IgniteDPS") or 0.0) > 0:
        elem_scores["fire"] += 4.0

    ranked = sorted(elem_scores.items(), key=lambda kv: -kv[1])
    damage_types = [e for e, sc in ranked if sc >= 2.0]
    if not damage_types:
        damage_types = [ranked[0][0]]

    crit_chance = float(stats.get("CritChance") or 0.0)
    is_crit = (crit_chance >= 18.0) or ("crit" in supports and crit_chance > 5.0)
    total_dps = float(stats.get("TotalDPS") or 0.0)
    total_dot = float(stats.get("TotalDotDPS") or stats.get("TotalDot") or stats.get("IgniteDPS") or 0.0)
    is_dot = total_dot > 0 and (total_dot >= total_dps * 0.2 or "ignite" in main_skill or "poison" in main_skill)

    return archetype, damage_types, is_crit, is_dot


def analyze_build_profile(
    parsed_build: dict[str, Any],
    compiled_data: dict[str, Any] | None = None,
    mode: str = "balanced",
) -> dict[str, Any]:
    """Build an offense/defense profile, detect gaps, and compute stat weights."""
    active_mode = mode if mode in MODES else "balanced"
    stats = parsed_build.get("player_stats") or {}
    items = parsed_build.get("equipped_items") or {}
    level = int(parsed_build.get("level") or 1)

    archetype, damage_types, is_crit, is_dot = _infer_archetype_and_elements(parsed_build, compiled_data)
    primary_element = damage_types[0]

    life = float(stats.get("Life") or 0.0)
    es = float(stats.get("EnergyShield") or 0.0)
    armour = float(stats.get("Armour") or 0.0)
    evasion = float(stats.get("Evasion") or 0.0)
    if es >= life * 1.4 and es >= 1000:
        defense_style = "es"
    elif life >= 1000 and es >= 1000:
        defense_style = "hybrid"
    elif armour >= evasion * 1.5 and armour >= 1500:
        defense_style = "armour"
    elif evasion >= armour * 1.5 and evasion >= 1500:
        defense_style = "evasion"
    else:
        defense_style = "life"

    res = {
        "fire": float(stats.get("FireResist") or 0.0),
        "cold": float(stats.get("ColdResist") or 0.0),
        "lightning": float(stats.get("LightningResist") or 0.0),
        "chaos": float(stats.get("ChaosResist") or 0.0),
    }
    attrs = {
        "str": float(stats.get("Str") or 0.0),
        "dex": float(stats.get("Dex") or 0.0),
        "int": float(stats.get("Int") or 0.0),
    }

    # Detect Chaos Inoculation (CI): Life == 1 with ES, or allocated CI keystone.
    has_ci = (life <= 1.0 and es >= 500.0)
    if not has_ci and compiled_data and isinstance(compiled_data.get("tree"), dict):
        tree_nodes = compiled_data["tree"].get("nodes") or {}
        for nid in (parsed_build.get("tree") or {}).get("allocated_nodes") or ():
            nd = tree_nodes.get(str(nid))
            if nd and str(nd.get("name") or "").lower() == "chaos inoculation":
                has_ci = True
                break

    # --- Gap Detection ---
    gaps: list[dict[str, str]] = []
    for elem in ("fire", "cold", "lightning"):
        val = res[elem]
        if val < 75.0:
            gaps.append({
                "id": f"uncapped_{elem}_res",
                "severity": "critical" if val < 60.0 else "high",
                "category": "resistance",
                "title": f"{elem.title()} Resistance Uncapped ({val:.0f}% / 75%)",
                "detail": f"Missing {75.0 - val:.0f}% {elem.title()} Resistance significantly increases elemental damage taken.",
                "target_stat": f"{elem}_res",
            })
    if not has_ci:
        if res["chaos"] < 0.0:
            gaps.append({
                "id": "negative_chaos_res",
                "severity": "high",
                "category": "resistance",
                "title": f"Negative Chaos Resistance ({res['chaos']:.0f}%)",
                "detail": "Chaos hits and ground DoTs in endgame maps punish negative Chaos Resistance heavily.",
                "target_stat": "chaos_res",
            })
        elif res["chaos"] < 40.0:
            gaps.append({
                "id": "low_chaos_res",
                "severity": "medium",
                "category": "resistance",
                "title": f"Low Chaos Resistance ({res['chaos']:.0f}% / 40%+)",
                "detail": f"Aim for at least 40%–75% Chaos Resistance for comfortable T15+ mapping.",
                "target_stat": "chaos_res",
            })

    amulet = items.get("Amulet")
    if amulet and not amulet.get("anoint"):
        sev = "medium" if amulet.get("corrupted") else "high"
        note = " (Note: current Amulet is corrupted — anoint requires a non-corrupted upgrade first.)" if amulet.get("corrupted") else ""
        gaps.append({
            "id": "missing_anoint",
            "severity": sev,
            "category": "anoint",
            "title": "Missing Amulet Anoint",
            "detail": f"No notable is allocated via Liquid Emotions on your Amulet.{note}",
            "target_stat": "anoint",
        })

    for slot, item in items.items():
        if "Swap" in slot or "Set 3" in slot:
            continue
        scount = int(item.get("socket_count") or 0)
        used = len(item.get("socketed_runes") or ())
        if scount > used:
            gaps.append({
                "id": f"empty_socket_{slot.lower().replace(' ', '_')}",
                "severity": "medium",
                "category": "sockets",
                "title": f"Empty Rune Socket in {slot} ({used}/{scount} filled)",
                "detail": f"Insert a Rune or Soul Core into {item.get('name') or slot} for free stats.",
                "target_stat": "rune_socket",
            })

    ehp_pool = life + es
    if level >= 70 and ehp_pool > 0:
        if ehp_pool < 2500:
            gaps.append({
                "id": "low_pool_critical",
                "severity": "critical",
                "category": "survivability",
                "title": f"Very Low Life+ES Pool ({ehp_pool:.0f})",
                "detail": "Below 2,500 combined Life + Energy Shield risks frequent one-shots in endgame content.",
                "target_stat": "energy_shield" if defense_style == "es" else "life",
            })
        elif ehp_pool < 4000:
            gaps.append({
                "id": "low_pool_medium",
                "severity": "medium",
                "category": "survivability",
                "title": f"Moderate Life+ES Pool ({ehp_pool:.0f})",
                "detail": "Increasing Life/ES toward 4,500+ improves endgame boss survivability.",
                "target_stat": "energy_shield" if defense_style == "es" else "life",
            })

    # --- Stat Weights ---
    weights: dict[str, float] = {
        "spell_damage": 1.4 if archetype == "spell_caster" else 0.05,
        "attack_damage": 1.4 if archetype == "attack" else 0.05,
        "elemental_damage": 1.1 if any(e in damage_types for e in ("fire", "cold", "lightning")) else 0.1,
        "fire_damage": 1.35 if "fire" in damage_types else 0.05,
        "cold_damage": 1.35 if "cold" in damage_types else 0.05,
        "lightning_damage": 1.35 if "lightning" in damage_types else 0.05,
        "chaos_damage": 1.35 if "chaos" in damage_types else 0.1,
        "physical_damage": 1.35 if "physical" in damage_types else 0.05,
        "dot_damage": 1.25 if is_dot else 0.15,
        "area_damage": 0.9,
        "aoe": 0.9,
        "projectile_damage": 0.9 if archetype == "attack" else 0.3,
        "melee_damage": 1.25 if archetype == "attack" else 0.0,
        "weapon_damage": 1.15 if archetype == "attack" else 0.0,
        "curse_effect": 0.8 if archetype == "spell_caster" else 0.2,
        "gem_levels": 90.0 if archetype in ("spell_caster", "minion") else 45.0,
        "spell_gem_levels": 100.0 if archetype == "spell_caster" else 1.0,
        "attack_gem_levels": 50.0 if archetype == "attack" else 0.5,
        "minion_gem_levels": 100.0 if archetype == "minion" else 0.0,
        "fire_gem_levels": 95.0 if "fire" in damage_types else 0.5,
        "cold_gem_levels": 95.0 if "cold" in damage_types else 0.5,
        "lightning_gem_levels": 95.0 if "lightning" in damage_types else 0.5,
        "chaos_gem_levels": 95.0 if "chaos" in damage_types else 0.5,
        "physical_gem_levels": 70.0 if "physical" in damage_types else 0.5,
        "cast_speed": 2.4 if archetype == "spell_caster" else 0.1,
        "attack_speed": 2.4 if archetype == "attack" else 0.05,
        "skill_speed": 2.2,
        "crit_chance": 1.1 if is_crit else 0.15,
        "crit_multi": 1.8 if is_crit else 0.15,
        "extra_damage": 3.5,
        "more_damage": 4.2,
        "penetration": 2.2 if any(e in damage_types for e in ("fire", "cold", "lightning")) else 0.3,
        "ailment_effect": 1.15 if is_dot else 0.35,
        "life": 0.0 if has_ci else (0.22 if defense_style in ("life", "hybrid", "armour", "evasion") else 0.08),
        "energy_shield": 0.32 if (defense_style in ("es", "hybrid") or has_ci) else 0.04,
        "global_defence": 0.9,
        "armour": 0.14 if defense_style == "armour" else 0.04,
        "evasion": 0.14 if defense_style == "evasion" else 0.04,
        "block": 1.4,
        "fire_res": 2.6 if res["fire"] < 75 else 0.25,
        "cold_res": 2.6 if res["cold"] < 75 else 0.25,
        "lightning_res": 2.6 if res["lightning"] < 75 else 0.25,
        "chaos_res": 0.0 if has_ci else (1.8 if res["chaos"] < 40 else 0.45),
        "all_res": 3.8 if min(res["fire"], res["cold"], res["lightning"]) < 75 else 0.65,
        "max_res": 16.0,
        "damage_taken_from_mana": 0.0 if has_ci else (2.2 if defense_style in ("es", "hybrid") else 0.6),
        "spirit": 0.9,
        "mana": 0.12 if archetype == "spell_caster" else 0.04,
        "mana_regen": 0.6 if archetype == "spell_caster" else 0.15,
        "movement_speed": 1.6,
        "strength": 0.35,
        "dexterity": 0.35,
        "intelligence": 0.55 if archetype == "spell_caster" else 0.25,
        "all_attributes": 0.9,
    }

    if active_mode == "dps":
        for k in list(weights):
            if k in _OFFENSE_BUCKETS:
                weights[k] *= 1.6
            elif k in _DEFENSE_BUCKETS:
                weights[k] *= 0.45
    elif active_mode == "defense":
        for k in list(weights):
            if k in _DEFENSE_BUCKETS:
                weights[k] *= 1.6
            elif k in _OFFENSE_BUCKETS:
                weights[k] *= 0.45

    return {
        "mode": active_mode,
        "archetype": archetype,
        "damage_types": damage_types,
        "primary_element": primary_element,
        "is_crit": is_crit,
        "is_dot": is_dot,
        "has_ci": has_ci,
        "defense_style": defense_style,
        "resistances": res,
        "attributes": attrs,
        "gaps": gaps,
        "stat_weights": weights,
    }
