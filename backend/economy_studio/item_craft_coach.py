"""Interactive Path of Exile 2 Item Craft Coach engine.

Parses raw PoE 2 Ctrl+C / Trade item text, classifies Prefixes & Suffixes
against compiled item_affixes.json, identifies open slots and the lowest-ilvl
Omen of Whittling target, recommends ideal 3P/3S target affixes, prices every
currency/omen/essence live from economy_index, and outputs an actionable step
plan with honest stop rules.
"""

from __future__ import annotations

import re
from typing import Any

from backend.pob_data.affix_compiler import get_legal_mods_for_base, normalize_stat_template

# ---------------------------------------------------------------------------
# Slot mapping & metadata filtering
# ---------------------------------------------------------------------------

_SLOT_KEYWORDS: list[tuple[str, str]] = [
    ("body armour", "Body Armour"),
    ("helmet", "Helmet"),
    ("helm", "Helmet"),
    ("gloves", "Gloves"),
    ("boots", "Boots"),
    ("amulet", "Amulet"),
    ("ring", "Ring 1"),
    ("belt", "Belt"),
    ("focus", "Weapon 2"),
    ("foci", "Weapon 2"),
    ("shield", "Weapon 2"),
    ("buckler", "Weapon 2"),
    ("bucklers", "Weapon 2"),
    ("targe", "Weapon 2"),
    ("targes", "Weapon 2"),
    ("quiver", "Weapon 2"),
    ("wand", "Weapon 1"),
    ("quarterstaff", "Weapon 1"),
    ("quarterstaves", "Weapon 1"),
    ("staff", "Weapon 1"),
    ("staves", "Weapon 1"),
    ("sceptre", "Weapon 1"),
    ("crossbow", "Weapon 1"),
    ("bow", "Weapon 1"),
    ("talisman", "Weapon 1"),
    ("talismans", "Weapon 1"),
    ("trap", "Weapon 1"),
    ("traps", "Weapon 1"),
    ("mace", "Weapon 1"),
    ("spear", "Weapon 1"),
    ("sword", "Weapon 1"),
    ("axe", "Weapon 1"),
    ("dagger", "Weapon 1"),
    ("claw", "Weapon 1"),
    ("flail", "Weapon 1"),
]

_META_PREFIXES = (
    "item class:",
    "rarity:",
    "requirements:",
    "strength:",
    "dexterity:",
    "intelligence:",
    "level:",
    "energy shield:",
    "armour:",
    "evasion rating:",
    "evasion:",
    "block chance:",
    "attacks per second:",
    "critical hit chance:",
    "physical damage:",
    "elemental damage:",
    "chaos damage:",
    "weapon range:",
    "item level:",
    "quality:",
    "sockets:",
    "spirit:",
    "note:",
    "price:",
    "stack size:",
    "unidentified",
    "corrupted",
    "mirrored",
    "fractured item",
    "can be used",
    "hold ctrl",
    "place into",
)

_FALLBACK_PREFIX_PATTERNS = (
    r"to maximum life",
    r"to maximum energy shield",
    r"increased energy shield",
    r"increased armour",
    r"increased evasion",
    r"to armour",
    r"to evasion",
    r"to maximum mana",
    r"increased spell damage",
    r"increased physical damage",
    r"increased elemental damage",
    r"increased fire damage",
    r"increased cold damage",
    r"increased lightning damage",
    r"increased chaos damage",
    r"adds \d+ to \d+",
    r"movement speed",
    r"to level of all spell skills",
    r"to level of all fire spell",
    r"to level of all cold spell",
    r"to level of all lightning spell",
    r"to level of all chaos spell",
    r"damage as extra",
    r"to spirit",
)

_FALLBACK_SUFFIX_PATTERNS = (
    r"to fire resistance",
    r"to cold resistance",
    r"to lightning resistance",
    r"to chaos resistance",
    r"to all elemental resistances",
    r"to strength",
    r"to dexterity",
    r"to intelligence",
    r"to all attributes",
    r"increased cast speed",
    r"increased attack speed",
    r"critical hit chance",
    r"critical damage bonus",
    r"mana regeneration",
    r"life regeneration",
    r"to accuracy",
    r"rarity of items",
    r"to level of all projectile",
    r"to level of all melee",
    r"reduced attribute requirements",
    r"stun threshold",
    r"light radius",
    r"thorns",
    r"life on kill",
    r"mana on kill",
)

_DEAD_KEYWORDS = (
    "light radius",
    "stun threshold",
    "thorns",
    "reflects",
    "reduced attribute requirements",
    "flask charges gained",
    "charm charges",
    "life regenerated per second",
)


def _detect_slot(item_class: str, full_text: str) -> str:
    cls_l = item_class.lower()
    for kw, slot in _SLOT_KEYWORDS:
        if kw in cls_l:
            return slot
    low = full_text.lower()
    for kw, slot in _SLOT_KEYWORDS:
        if kw in low:
            return slot
    return "Weapon 1"


def _classify_mod_fallback(text: str) -> str:
    low = text.lower()
    for pat in _FALLBACK_PREFIX_PATTERNS:
        if re.search(pat, low):
            return "Prefix"
    for pat in _FALLBACK_SUFFIX_PATTERNS:
        if re.search(pat, low):
            return "Suffix"
    return "Unknown"


def _build_mod_index(affix_data: dict[str, Any] | None) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    """Index compiled PoB2 mods by normalized stat line -> list of matching mod defs."""
    index: dict[str, list[dict[str, Any]]] = {}
    group_max_ilvl: dict[str, int] = {}
    mods = (affix_data or {}).get("mods") or []
    for m in mods:
        if not isinstance(m, dict):
            continue
        grp = str(m.get("group") or m.get("id") or "")
        lvl = int(m.get("level") or 1)
        if grp and lvl > group_max_ilvl.get(grp, 0):
            group_max_ilvl[grp] = lvl
        for ln in m.get("lines") or ():
            key = normalize_stat_template(str(ln))
            if key:
                index.setdefault(key, []).append(m)
    return index, group_max_ilvl


def _tier_label(ilvl_req: int, max_ilvl: int) -> str:
    if max_ilvl >= 60:
        if ilvl_req >= max_ilvl - 6:
            return "T1"
        if ilvl_req >= max_ilvl - 18:
            return "T2"
    if ilvl_req >= 45:
        return "Mid"
    return "Low"


def _estimate_mod_ilvl(text: str) -> int:
    """Rough fallback ilvl estimate from numeric magnitude when exact template misses."""
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
    val = max(nums) if nums else 0.0
    low = text.lower()
    if "movement speed" in low:
        return 82 if val >= 35 else 65 if val >= 30 else 40 if val >= 20 else 15
    if "resistance" in low and "chaos" not in low:
        return 81 if val >= 41 else 65 if val >= 33 else 40 if val >= 21 else 14
    if "chaos resistance" in low:
        return 81 if val >= 24 else 65 if val >= 18 else 35
    if "maximum energy shield" in low:
        return 82 if val >= 110 else 68 if val >= 75 else 42 if val >= 40 else 18
    if "increased energy shield" in low:
        return 81 if val >= 90 else 64 if val >= 60 else 38 if val >= 35 else 15
    if "maximum life" in low:
        return 81 if val >= 95 else 65 if val >= 70 else 40 if val >= 45 else 16
    if "maximum mana" in low:
        return 81 if val >= 135 else 65 if val >= 95 else 38
    if "accuracy" in low:
        return 12 if val <= 35 else 35 if val <= 90 else 62
    if "to level of all" in low:
        return 81 if val >= 4 else 65 if val >= 3 else 45 if val >= 2 else 22
    if "light radius" in low or "thorns" in low or "stun threshold" in low:
        return 10
    return 45


# ---------------------------------------------------------------------------
# 1. Clipboard Item Parser
# ---------------------------------------------------------------------------

def parse_clipboard_item(
    item_text: str,
    affix_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Parse raw PoE 2 Ctrl+C / Trade item text into structured stats & affixes."""
    raw = (item_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw:
        raise ValueError("Item text is empty.")

    sections = [
        [ln.strip() for ln in sec.splitlines() if ln.strip()]
        for sec in raw.split("--------")
    ]
    sections = [s for s in sections if s]

    item_class = ""
    rarity = "Rare"
    name = ""
    base_type = ""
    item_level = 0
    quality = 0
    sockets = 0
    corrupted = False
    mirrored = False
    implicits: list[str] = []
    rune_mods: list[str] = []
    explicit_entries: list[tuple[str, bool]] = []

    if sections:
        header = sections[0]
        non_meta_header: list[str] = []
        for ln in header:
            low = ln.lower()
            if low.startswith("item class:"):
                item_class = ln.split(":", 1)[1].strip()
            elif low.startswith("rarity:"):
                rarity = ln.split(":", 1)[1].strip().title()
            elif not low.startswith(_META_PREFIXES):
                non_meta_header.append(ln)
        if len(non_meta_header) >= 2:
            name, base_type = non_meta_header[0], non_meta_header[1]
        elif len(non_meta_header) == 1:
            name = non_meta_header[0]
            base_type = non_meta_header[0]

    for sec in sections[1:]:
        is_req_sec = False
        for ln in sec:
            low = ln.lower()
            if low == "corrupted":
                corrupted = True
                continue
            if low == "mirrored":
                mirrored = True
                continue
            if low.startswith("item level:"):
                m = re.search(r"\d+", ln)
                if m:
                    item_level = int(m.group(0))
                continue
            if low.startswith("quality:"):
                m = re.search(r"\d+", ln)
                if m:
                    quality = int(m.group(0))
                continue
            if low.startswith("sockets:"):
                sval = ln.split(":", 1)[1]
                sockets = len(re.findall(r"[SRGBW]", sval.upper()))
                continue
            if low.startswith("requirements:"):
                is_req_sec = True
                continue
            if is_req_sec and any(low.startswith(k) for k in ("level:", "str", "dex", "int")):
                continue
            if "(implicit)" in low:
                implicits.append(re.sub(r"\s*\(implicit\)\s*", "", ln, flags=re.I).strip())
                continue
            if "(rune)" in low or "(enchant)" in low or "(desecrated)" in low:
                clean = re.sub(r"\s*\((?:rune|enchant|desecrated)\)\s*", "", ln, flags=re.I).strip()
                rune_mods.append(clean)
                continue
            if low.startswith(_META_PREFIXES) or low.startswith("{"):
                continue
            is_fractured = "(fractured)" in low
            clean = re.sub(r"\s*\((?:fractured|crafted|augmented)\)\s*", "", ln, flags=re.I).strip()
            if clean:
                explicit_entries.append((clean, is_fractured))

    slot = _detect_slot(item_class, raw)
    mod_index, group_max_ilvl = _build_mod_index(affix_data)
    if affix_data:
        legal_pre, legal_suf = get_legal_mods_for_base(
            affix_data, base_type, slot, max_ilvl=max(item_level or 82, 82)
        )
        legal_index, legal_group_max = _build_mod_index({"mods": legal_pre + legal_suf})
    else:
        legal_index, legal_group_max = {}, {}

    analyzed_mods: list[dict[str, Any]] = []
    prefix_count = 0
    suffix_count = 0

    explicit_norm_set = {normalize_stat_template(t) for t, _ in explicit_entries if t}

    for text, fractured in explicit_entries:
        norm = normalize_stat_template(text)
        legal_cands_any = legal_index.get(norm) or []
        legal_cands_ilvl = [
            m for m in legal_cands_any
            if item_level <= 0 or int(m.get("level") or 1) <= item_level
        ]
        global_cands = mod_index.get(norm) or []
        candidates = legal_cands_ilvl or legal_cands_any or global_cands
        use_group_max = legal_group_max if (legal_cands_ilvl or legal_cands_any) else group_max_ilvl
        val_matches = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text)]
        item_val = val_matches[0] if val_matches else None
        if candidates:
            def _line_specificity(cand: dict[str, Any]) -> int:
                clines = [normalize_stat_template(str(cl)) for cl in (cand.get("lines") or ()) if str(cl).strip()]
                if len(clines) == 1:
                    return 2
                if clines and all(cl in explicit_norm_set for cl in clines):
                    return 3
                return 0

            # Prefer candidates whose rolled (min-max) range actually contains the item's numeric value
            range_hits: list[dict[str, Any]] = []
            if item_val is not None:
                for cand in candidates:
                    for cln in cand.get("lines") or ():
                        if normalize_stat_template(str(cln)) != norm:
                            continue
                        rm = re.search(r"\((\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\)", str(cln))
                        if rm:
                            lo, hi = float(rm.group(1)), float(rm.group(2))
                            if lo <= item_val <= hi:
                                range_hits.append(cand)
                                break
                        else:
                            sm = re.search(r"(\d+(?:\.\d+)?)", str(cln))
                            if sm and abs(float(sm.group(1)) - item_val) < 0.01:
                                range_hits.append(cand)
                                break
            pool = range_hits if range_hits else candidates
            if range_hits:
                best = max(pool, key=lambda m: (_line_specificity(m), int(m.get("level") or 1)))
            else:
                # Fallback: prefer exact single-line match, then closest tier matching heuristic ilvl estimate
                est_lvl = _estimate_mod_ilvl(text)
                best = min(pool, key=lambda m: (-_line_specificity(m), abs(int(m.get("level") or 1) - est_lvl)))
            mtype = str(best.get("type") or _classify_mod_fallback(text))
            grp = str(best.get("group") or best.get("id") or "")
            ilvl_req = int(best.get("level") or _estimate_mod_ilvl(text))
            max_ilvl = int(use_group_max.get(grp, group_max_ilvl.get(grp, max(ilvl_req, 81))))
        else:
            mtype = _classify_mod_fallback(text)
            grp = ""
            ilvl_req = _estimate_mod_ilvl(text)
            max_ilvl = 82 if item_level >= 75 else 68

        if mtype == "Prefix" and prefix_count < 3:
            prefix_count += 1
        elif mtype == "Suffix" and suffix_count < 3:
            suffix_count += 1
        elif prefix_count < 3:
            mtype = "Prefix"
            prefix_count += 1
        elif suffix_count < 3:
            mtype = "Suffix"
            suffix_count += 1

        analyzed_mods.append({
            "text": text,
            "mod_type": mtype,
            "group": grp,
            "ilvl_req": ilvl_req,
            "max_ilvl": max_ilvl,
            "tier_label": _tier_label(ilvl_req, max_ilvl),
            "fractured": fractured,
            "quality": "useful",
        })

    non_frac = [m for m in analyzed_mods if not m["fractured"]]
    lowest_ilvl_mod = min(non_frac, key=lambda m: m["ilvl_req"]) if non_frac else None

    return {
        "item_class": item_class or slot,
        "slot": slot,
        "rarity": rarity,
        "name": name,
        "base_type": base_type,
        "item_level": item_level,
        "quality": quality,
        "sockets": sockets,
        "corrupted": corrupted,
        "mirrored": mirrored,
        "implicits": implicits,
        "rune_mods": rune_mods,
        "explicit_mods": [t for t, _ in explicit_entries],
        "analyzed_mods": analyzed_mods,
        "prefix_count": prefix_count,
        "suffix_count": suffix_count,
        "open_prefixes": max(0, 3 - prefix_count),
        "open_suffixes": max(0, 3 - suffix_count),
        "lowest_ilvl_mod": lowest_ilvl_mod,
    }


# ---------------------------------------------------------------------------
# 2. Target Affix Recommendations ("What You Should Have")
# ---------------------------------------------------------------------------

def _infer_archetype(slot: str, base_type: str, archetype: str) -> str:
    if archetype in ("spell_es", "attack_bow", "melee_life", "minion"):
        return archetype
    bt = base_type.lower()
    if any(k in bt for k in ("sceptre", "rattling", "omen sceptre")):
        return "minion"
    if any(k in bt for k in ("bow", "quiver", "crossbow", "trap", "buckler", "targe", "jacket", "leather", "raiment", "boots")):
        return "attack_bow"
    if any(k in bt for k in ("mace", "hammer", "axe", "sword", "spear", "flail", "talisman", "dagger", "claw", "knife", "shield", "cuirass", "plate", "greaves", "greathelm")):
        return "melee_life"
    if any(k in bt for k in ("wand", "staff", "focus", "robe", "mantle", "vestment", "circlet", "tiara", "sandals")):
        return "spell_es"
    if slot == "Weapon 2":
        return "spell_es"
    return "spell_es"


def _finisher_for_slot(slot: str, archetype: str) -> dict[str, str]:
    if slot == "Amulet":
        return {
            "kind": "Catalyst + Anoint",
            "title": "Quality Catalysts + Liquid Emotion Anoint",
            "detail": "Apply matching Catalysts (up to 20% quality), then anoint your best notable with 3× Liquid Emotions.",
        }
    if slot in ("Ring 1", "Belt"):
        return {
            "kind": "Catalyst",
            "title": "Apply 20% Breach Catalysts",
            "detail": "Use Catalysts matching your core mods (e.g., Reaver for Attack, Neural for Mana/Cast, Chayula for Chaos Res).",
        }
    if slot == "Weapon 1":
        rune_hint = "Storm / Iron Rune" if archetype == "spell_es" else "Iron / Storm Rune"
        return {
            "kind": "Socket + Rune",
            "title": f"2× Sockets + {rune_hint}",
            "detail": "Add sockets with Artificer's Orbs, cap 20% Quality, and socket your highest DPS Runes or Soul Cores.",
        }
    return {
        "kind": "Socket + Rune",
        "title": "Add Rune Sockets + Defensive Runes",
        "detail": "Use Artificer's Orbs to open Rune sockets, cap 20% Quality, and socket Iron / Resistance Runes to balance caps.",
    }


def _target_def(stat: str, why: str, min_ilvl: int, essence_hint: str, keywords: list[str]) -> dict[str, Any]:
    return {
        "stat": stat,
        "why": why,
        "min_ilvl": min_ilvl,
        "essence_hint": essence_hint,
        "keywords": keywords,
    }


def recommend_target_affixes(
    slot: str,
    archetype: str = "auto",
    base_type: str = "",
    affix_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return ideal 3P/3S target affixes, recommended ilvl 81+ base, and finisher."""
    arch = _infer_archetype(slot, base_type, archetype)
    is_spell = arch in ("spell_es", "minion")
    is_bow = arch == "attack_bow"

    bt_low = (base_type or "").lower()
    if slot == "Weapon 1":
        if is_spell:
            rec_base = "Dueling Wand" if arch == "spell_es" else "Omen Sceptre"
            prefixes = [
                _target_def("+4/+5 to Level of all Spell Skills", "Largest single multiplier for PoE 2 spells", 81, "Greater Essence of Sorcery", ["level of all", "spell skills"]),
                _target_def("90%+ increased Spell / Elemental Damage", "Core scaling prefix", 75, "Greater Essence of Sorcery", ["spell damage", "elemental damage", "cold damage", "lightning damage", "fire damage", "chaos damage"]),
                _target_def("Gain % of Damage as Extra Element", "Multiplicative endgame DPS", 78, "Omen of Sinistral Necromancy", ["damage as extra"]),
            ]
            suffixes = [
                _target_def("25%+ increased Cast Speed", "Smooth feel & huge DPS gain", 75, "Perfect Essence of Haste", ["cast speed"]),
                _target_def("Increased Spell Crit Chance / Crit Bonus", "Multiplies endgame crit scaling", 78, "Dextral Crystallisation + Essence", ["critical hit chance", "critical damage"]),
                _target_def("Intelligence / Mana or Resist", "Covers attribute & sustain needs", 68, "Exalted Orb", ["intelligence", "mana", "resistance"]),
            ]
        elif any(k in bt_low for k in ("longsword", "primordial blade", "tyrant blade", "two hand sword", "khanda")):
            rec_base = "Balanced Longsword"
            prefixes = [
                _target_def("High % increased Physical Damage (150%+)", "Core PoE 2 1.0 Two-Hand Sword multiplier", 82, "Perfect Essence of Battle", ["increased physical damage"]),
                _target_def("High Flat Physical Damage", "Scales Cyclone/Eviscerate base hits directly", 78, "Sinistral Crystallisation + Perfect Essence", ["adds ", "to physical"]),
                _target_def("Hybrid % Phys / Accuracy (Dictator's)", "Top-end 800+ pDPS prefix", 82, "Omen of Sinistral Necromancy", ["physical damage", "accuracy"]),
            ]
            suffixes = [
                _target_def("20%+ increased Attack Speed", "Mandatory smooth spin/strike scaling", 78, "Perfect Essence of Haste", ["attack speed"]),
                _target_def("+Level of Melee Skills / Crit Chance", "Major Master at Arms DPS spike", 81, "Dextral Crystallisation + Perfect Essence", ["level of all", "melee", "critical"]),
                _target_def("Critical Damage Bonus / Bleed / Strength", "Endgame finisher suffix", 78, "Omen of Dextral Necromancy", ["critical damage", "bleed", "strength"]),
            ]
        elif any(k in bt_low for k in ("dagger", "claw", "knife")):
            rec_base = "Crescent Dagger"
            prefixes = [
                _target_def("High % increased Physical / Chaos Damage", "Core Assassin / Infiltrator scaling prefix", 82, "Perfect Essence of Battle", ["physical damage", "chaos damage"]),
                _target_def("High Flat Physical / Added Element", "Scales Blade of Night / Viper Strike hits", 78, "Sinistral Crystallisation + Perfect Essence", ["adds ", "damage"]),
                _target_def("Hybrid % Phys / Accuracy", "Required for 800+ pDPS daggers", 82, "Omen of Sinistral Necromancy", ["physical damage", "accuracy"]),
            ]
            suffixes = [
                _target_def("Increased Attack Speed", "Direct Shadow clear & poison stack speed", 78, "Perfect Essence of Haste", ["attack speed"]),
                _target_def("Critical Hit Chance / Crit Damage Bonus", "Exploits high base dagger crit (15–17%)", 78, "Dextral Crystallisation + Perfect Essence", ["critical hit chance", "critical damage"]),
                _target_def("+Level of Melee / Chaos Skills", "Top endgame suffix", 81, "Omen of Dextral Necromancy", ["level of all", "melee", "chaos"]),
            ]
        elif "talisman" in bt_low:
            rec_base = "Maji Talisman"
            prefixes = [
                _target_def("High % increased Physical Damage", "Scales Bear/Wolf shapeshift hits", 82, "Perfect Essence of Battle", ["physical damage"]),
                _target_def("High Flat Physical / Elemental Damage", "Boosts Lunar Assault / Furious Slam", 78, "Sinistral Crystallisation + Perfect Essence", ["adds ", "to physical", "to cold", "to fire"]),
                _target_def("Hybrid % Phys / Elemental Scaling", "Top shapeshift prefix", 81, "Omen of Sinistral Necromancy", ["physical damage", "elemental damage", "damage as extra"]),
            ]
            suffixes = [
                _target_def("Increased Attack Speed", "Smooth shapeshift pacing", 78, "Perfect Essence of Haste", ["attack speed"]),
                _target_def("Critical Hit Chance / Crit Bonus", "Talisman high base crit synergy", 78, "Dextral Crystallisation + Perfect Essence", ["critical"]),
                _target_def("+Level of Attack/Melee Skills or STR/INT", "Covers shapeshift gem scaling", 81, "Omen of Dextral Necromancy", ["level of all", "strength", "intelligence"]),
            ]
        elif "trap" in bt_low:
            rec_base = "Mechanised Trap"
            prefixes = [
                _target_def("High % increased Physical / Elemental Damage", "Core Infiltrator trap multiplier", 82, "Perfect Essence of Battle", ["physical damage", "elemental damage", "cold damage", "chaos damage"]),
                _target_def("High Flat Added Damage", "Direct per-trap detonation scaling", 78, "Sinistral Crystallisation + Perfect Essence", ["adds ", "damage"]),
                _target_def("Gain % as Extra Element / Impale", "High-end trap burst prefix", 81, "Omen of Sinistral Necromancy", ["damage as extra", "impale"]),
            ]
            suffixes = [
                _target_def("+Level of Trap / Projectile Skills", "Largest trap DPS suffix", 81, "Dextral Crystallisation + Perfect Essence", ["level of all", "trap", "projectile"]),
                _target_def("Trap Throwing / Attack Speed", "Faster trap bursts & bossing", 78, "Perfect Essence of Haste", ["attack speed", "trap", "cooldown"]),
                _target_def("Critical Hit Chance / Crit Bonus", "Scales Freezing/Poison Trap hits", 78, "Omen of Dextral Necromancy", ["critical"]),
            ]
        else:
            rec_base = "Gemini Bow" if is_bow else "Massive Greathammer"
            prefixes = [
                _target_def("High % increased Physical Damage", "Base weapon DPS multiplier", 78, "Perfect Essence of Battle", ["physical damage"]),
                _target_def("High Flat Physical / Elemental Damage", "Scales every hit directly", 75, "Sinistral Crystallisation + Perfect Essence", ["adds ", "to physical", "to lightning", "to cold", "to fire"]),
                _target_def("Hybrid % Phys / Accuracy or Extra Element", "Top-end prefix slot", 80, "Omen of Sinistral Necromancy", ["damage as extra", "physical damage", "elemental damage"]),
            ]
            suffixes = [
                _target_def("+Level of Projectile / Melee Skills", "Massive skill base damage boost", 81, "Dextral Crystallisation + Perfect Essence", ["level of all", "projectile", "melee"]),
                _target_def("Increased Attack Speed", "Direct DPS & mobility scaling", 75, "Perfect Essence of Haste", ["attack speed"]),
                _target_def("Critical Hit Chance / Crit Damage Bonus", "High endgame ceiling", 78, "Exalted Orb", ["critical hit chance", "critical damage"]),
            ]
    elif slot == "Weapon 2":
        if any(k in bt_low for k in ("shield", "buckler", "targe")):
            rec_base = "Desert Buckler" if "buckler" in bt_low else ("Golden Targe" if "targe" in bt_low else "Tawhoan Tower Shield")
            prefixes = [
                _target_def("+Flat Maximum Life (100+)", "Core Shield/Knight EHP foundation", 78, "Greater Essence of the Body", ["maximum life"]),
                _target_def("% increased Armour / Evasion (90%+)", "Scales Shield Charge & Shield Throw damage directly", 81, "Sinistral Crystallisation + Essence", ["increased armour", "increased evasion"]),
                _target_def("Hybrid Flat Armour / Evasion + Life", "Maximizes local shield defense", 81, "Omen of Sinistral Necromancy", ["to armour", "to evasion", "maximum life"]),
            ]
            suffixes = [
                _target_def("Increased Block Chance / Guard", "Premier Knight tank suffix", 78, "Dextral Exaltation Omen", ["block"]),
                _target_def("High Elemental / Chaos Resistance", "Frees ring/amulet suffixes", 75, "Dextral Crystallisation + Essence", ["resistance"]),
                _target_def("Strength / Dexterity or Life Regen", "Attribute & sustain finish", 72, "Exalted Orb", ["strength", "dexterity", "life"]),
            ]
        else:
            rec_base = "Antler Focus" if is_spell else "Visceral Quiver"
            if is_spell:
                prefixes = [
                    _target_def("+2 to Level of all Spell Skills", "Huge off-hand DPS boost", 78, "Greater Essence of Sorcery", ["level of all", "spell skills"]),
                    _target_def("+Flat Maximum Energy Shield", "Core defensive base", 75, "Greater Essence of Enhancement", ["maximum energy shield"]),
                    _target_def("% increased Spell / Elemental Damage", "Synergizes with main wand", 75, "Sinistral Exaltation Omen", ["spell damage", "elemental damage", "energy shield"]),
                ]
                suffixes = [
                    _target_def("Cast Speed", "Speeds up clear & bossing", 72, "Perfect Essence of Haste", ["cast speed"]),
                    _target_def("Elemental / Chaos Resistance", "Frees suffix space on rings", 68, "Dextral Exaltation Omen", ["resistance"]),
                    _target_def("Critical Chance / Intelligence", "Offense or ES scaling", 72, "Exalted Orb", ["critical", "intelligence"]),
                ]
            else:
                prefixes = [
                    _target_def("High Flat Elemental / Physical Damage", "Directly boosts bow hits", 75, "Greater Essence of Electricity", ["adds ", "damage"]),
                    _target_def("Damage with Bow Skills", "Strong scaling prefix", 75, "Sinistral Exaltation Omen", ["bow skills", "projectile"]),
                    _target_def("Maximum Life / ES", "Defensive comfort", 70, "Greater Essence of the Body", ["maximum life", "maximum energy shield"]),
                ]
                suffixes = [
                    _target_def("+2 to Level of Projectile Skills", "Premier quiver suffix", 81, "Dextral Exaltation Omen", ["level of all", "projectile"]),
                    _target_def("Attack Speed", "DPS multiplier", 72, "Perfect Essence of Haste", ["attack speed"]),
                    _target_def("Crit Chance / Crit Bonus", "Top-end damage", 75, "Exalted Orb", ["critical"]),
                ]
    elif slot == "Boots":
        rec_base = "Sandals" if is_spell else "Sleek Boots" if is_bow else "Greaves"
        prefixes = [
            _target_def("30–35% increased Movement Speed", "Mandatory for clear speed & dodging", 82, "Greater Essence of Haste", ["movement speed"]),
            _target_def("+Flat Maximum ES / Life", "Core survivability roll", 75, "Greater Essence of the Body", ["maximum energy shield", "maximum life"]),
            _target_def("% increased ES / Evasion / Armour", "Multiplies local defense base", 75, "Sinistral Exaltation Omen", ["increased energy shield", "increased evasion", "increased armour"]),
        ]
        suffixes = [
            _target_def("High Fire / Cold / Lightning Res (35%+)", "Caps elemental resistances", 72, "Dextral Exaltation Omen", ["fire resistance", "cold resistance", "lightning resistance", "all elemental"]),
            _target_def("Chaos Resistance (22%+)", "Crucial for T15+ survivability", 75, "Exalted Orb", ["chaos resistance"]),
            _target_def("Attribute (INT / DEX / STR)", "Helps meet gem/gear reqs", 65, "Exalted Orb", ["strength", "dexterity", "intelligence"]),
        ]
    elif slot in ("Body Armour", "Helmet", "Gloves"):
        rec_base = (
            "Vile Robe" if slot == "Body Armour" and is_spell
            else "Sleek Jacket" if slot == "Body Armour" and is_bow
            else "Soldier Cuirass" if slot == "Body Armour"
            else "Kamasa Tiara" if slot == "Helmet" and is_spell
            else "Sirenscale Gloves" if slot == "Gloves" and is_spell
            else base_type or slot
        )
        prefixes = [
            _target_def("+Flat Maximum Energy Shield / Life", "Core EHP foundation", 78, "Greater Essence of the Body", ["maximum energy shield", "maximum life"]),
            _target_def("% increased ES / Armour / Evasion (80%+)", "Scales local base dramatically", 81, "Sinistral Exaltation Omen", ["increased energy shield", "increased armour", "increased evasion"]),
            _target_def("Hybrid Defense / +Spirit / Max Mana", "Bonus survivability or aura room", 75, "Sinistral Exaltation Omen", ["spirit", "maximum mana", "energy shield", "maximum life"]),
        ]
        suffixes = [
            _target_def("High Elemental Resistance (35%+)", "Easy resistance capping", 75, "Dextral Exaltation Omen", ["fire resistance", "cold resistance", "lightning resistance", "all elemental"]),
            _target_def("Second Elemental or Chaos Res", "Prevents suffix pressure elsewhere", 75, "Dextral Exaltation Omen", ["chaos resistance", "fire resistance", "cold resistance", "lightning resistance"]),
            _target_def("Cast/Attack Speed or Crit / Attribute", "Build-specific utility suffix", 72, "Exalted Orb", ["cast speed", "attack speed", "critical", "intelligence", "dexterity", "strength"]),
        ]
    elif slot == "Amulet":
        rec_base = "Solar Amulet" if is_spell else "Stellar Amulet"
        prefixes = [
            _target_def("+2/+3 to Level of Skills / Spell Skills", "BiS amulet prefix", 81, "Sinistral Exaltation Omen", ["level of all"]),
            _target_def("+Spirit (40+)", "Unlocks extra auras & heralds", 78, "Sinistral Exaltation Omen", ["spirit"]),
            _target_def("+Maximum ES / Life / Mana", "Core defensive pool", 75, "Greater Essence of the Body", ["maximum energy shield", "maximum life", "maximum mana"]),
        ]
        suffixes = [
            _target_def("All Attributes / INT / DEX / STR", "Fixes skill & gear requirements", 72, "Dextral Exaltation Omen", ["attributes", "strength", "dexterity", "intelligence"]),
            _target_def("Cast Speed / Critical Bonus", "Strong DPS boost", 75, "Greater Essence of Haste", ["cast speed", "critical"]),
            _target_def("All Elemental / Chaos Resistance", "Smooths endgame gearing", 75, "Exalted Orb", ["resistance"]),
        ]
    elif slot == "Ring 1":
        rec_base = "Breach Ring" if is_spell else "Prismatic Ring"
        prefixes = [
            _target_def("+Maximum Life / Energy Shield", "Core defensive ring roll", 75, "Greater Essence of the Body", ["maximum life", "maximum energy shield"]),
            _target_def("+Maximum Mana (120+)", "Huge for Archmage / spell sustain", 78, "Greater Essence of the Mind", ["maximum mana"]),
            _target_def("Flat Attack / Elemental Damage", "Strong hit DPS prefix", 75, "Sinistral Exaltation Omen", ["adds ", "damage"]),
        ]
        suffixes = [
            _target_def("High Elemental Resistance (35%+)", "Main resist-fixing slot", 75, "Dextral Exaltation Omen", ["fire resistance", "cold resistance", "lightning resistance", "all elemental"]),
            _target_def("Chaos Resistance (22%+)", "T15+ chaos mitigation", 78, "Dextral Exaltation Omen", ["chaos resistance"]),
            _target_def("Cast/Attack Speed or Attribute", "Balanced offensive/stat finish", 72, "Exalted Orb", ["cast speed", "attack speed", "intelligence", "dexterity", "strength", "attributes"]),
        ]
    else:  # Belt
        rec_base = "Heavy Belt"
        prefixes = [
            _target_def("+Maximum Life (90+)", "Highest priority belt prefix", 75, "Greater Essence of the Body", ["maximum life"]),
            _target_def("+Maximum Mana / Armour", "Utility & EHP layer", 72, "Sinistral Exaltation Omen", ["maximum mana", "armour", "energy shield"]),
            _target_def("Flask Recovery / Charm Slots", "Quality-of-life defense", 68, "Exalted Orb", ["flask", "charm"]),
        ]
        suffixes = [
            _target_def("High Elemental Resistance (35%+)", "Core resistance slot", 75, "Dextral Exaltation Omen", ["fire resistance", "cold resistance", "lightning resistance"]),
            _target_def("Chaos Resistance (22%+)", "Valuable endgame defense", 78, "Dextral Exaltation Omen", ["chaos resistance"]),
            _target_def("Strength / Attributes", "Easy STR/gear req fix", 68, "Exalted Orb", ["strength", "attributes"]),
        ]

    return {
        "archetype": arch,
        "recommended_base": rec_base,
        "target_prefixes": prefixes,
        "target_suffixes": suffixes,
        "recommended_finisher": _finisher_for_slot(slot, arch),
    }


# ---------------------------------------------------------------------------
# 3. Sample Presets (One-Click Demo)
# ---------------------------------------------------------------------------

def get_craft_coach_samples() -> list[dict[str, str]]:
    return [
        {
            "id": "white_ilvl82_wand",
            "label": "White ilvl 82 Wand",
            "archetype": "spell_es",
            "item_text": (
                "Item Class: Wands\n"
                "Rarity: Normal\n"
                "Dueling Wand\n"
                "--------\n"
                "Sockets: S S\n"
                "--------\n"
                "Item Level: 82\n"
            ),
        },
        {
            "id": "magic_ms_boots",
            "label": "Magic +30% MS Boots",
            "archetype": "spell_es",
            "item_text": (
                "Item Class: Boots\n"
                "Rarity: Magic\n"
                "Sprinter's Sandals\n"
                "--------\n"
                "Item Level: 80\n"
                "--------\n"
                "30% increased Movement Speed\n"
            ),
        },
        {
            "id": "rare_4mod_es_chest",
            "label": "4-Mod ES Chest (2P/2S)",
            "archetype": "spell_es",
            "item_text": (
                "Item Class: Body Armours\n"
                "Rarity: Rare\n"
                "Soul Mantle\n"
                "Vile Robe\n"
                "--------\n"
                "Quality: +20%\n"
                "Sockets: S S\n"
                "--------\n"
                "Item Level: 82\n"
                "--------\n"
                "+118 to maximum Energy Shield\n"
                "94% increased Energy Shield\n"
                "+41% to Fire Resistance\n"
                "+38% to Cold Resistance\n"
            ),
        },
        {
            "id": "rare_5mod_whittling_ring",
            "label": "5-Mod Whittling Ring",
            "archetype": "spell_es",
            "item_text": (
                "Item Class: Rings\n"
                "Rarity: Rare\n"
                "Entropy Spiral\n"
                "Sapphire Ring\n"
                "--------\n"
                "Item Level: 82\n"
                "--------\n"
                "+28% to Cold Resistance (implicit)\n"
                "--------\n"
                "+82 to maximum Life\n"
                "+148 to maximum Mana\n"
                "+39% to Lightning Resistance\n"
                "+24% to Chaos Resistance\n"
                "+11 to Accuracy Rating\n"
            ),
        },
        {
            "id": "corrupted_brick",
            "label": "Corrupted Brick",
            "archetype": "spell_es",
            "item_text": (
                "Item Class: Wands\n"
                "Rarity: Rare\n"
                "Blight Fang\n"
                "Dueling Wand\n"
                "--------\n"
                "Item Level: 75\n"
                "--------\n"
                "+18% increased Spell Damage\n"
                "+14 to Light Radius\n"
                "+11% to Fire Resistance\n"
                "--------\n"
                "Corrupted\n"
            ),
        },
        {
            "id": "rare_ilvl82_balanced_longsword",
            "label": "ilvl 82 2H Sword (Duelist)",
            "archetype": "melee_life",
            "item_text": (
                "Item Class: Two Hand Swords\n"
                "Rarity: Rare\n"
                "Vengeance Edge\n"
                "Balanced Longsword\n"
                "--------\n"
                "Quality: +20%\n"
                "Sockets: S S\n"
                "--------\n"
                "Item Level: 82\n"
                "--------\n"
                "165% increased Physical Damage\n"
                "Adds 42 to 81 Physical Damage\n"
                "+11 to Light Radius\n"
            ),
        },
        {
            "id": "rare_ilvl82_crescent_dagger",
            "label": "Fractured ilvl 82 Dagger (Shadow)",
            "archetype": "melee_life",
            "item_text": (
                "Item Class: Daggers\n"
                "Rarity: Rare\n"
                "Night Fang\n"
                "Crescent Dagger\n"
                "--------\n"
                "Item Level: 82\n"
                "--------\n"
                "158% increased Physical Damage (fractured)\n"
                "Adds 28 to 52 Physical Damage\n"
                "22% increased Attack Speed\n"
                "+38% to Critical Damage Bonus\n"
                "+14 to Light Radius\n"
            ),
        },
        {
            "id": "rare_ilvl81_maji_talisman",
            "label": "ilvl 81 Maji Talisman (Druid)",
            "archetype": "melee_life",
            "item_text": (
                "Item Class: Talismans\n"
                "Rarity: Rare\n"
                "Primal Fang\n"
                "Maji Talisman\n"
                "--------\n"
                "Item Level: 81\n"
                "--------\n"
                "142% increased Physical Damage\n"
                "Adds 31 to 58 Physical Damage\n"
                "+2 to Level of all Melee Skills\n"
                "+24 to Strength\n"
            ),
        },
    ]


# ---------------------------------------------------------------------------
# 4. Live Pricing & State Machine Coach
# ---------------------------------------------------------------------------

def _get_currency_info(economy_index: Any, name: str, fallback_ex: float = 0.0) -> dict[str, Any]:
    snap = getattr(economy_index, "_snap", None) or {}
    cp = snap.get("currency_prices") or {}
    entry = cp.get(name)
    if isinstance(entry, dict):
        return {
            "price_ex": float(entry.get("price_ex", fallback_ex) or fallback_ex),
            "icon": entry.get("icon"),
        }
    return {"price_ex": fallback_ex, "icon": None}


def _chip(economy_index: Any, name: str, qty: int = 1, fallback_ex: float = 0.0) -> dict[str, Any]:
    info = _get_currency_info(economy_index, name, fallback_ex)
    unit = round(float(info["price_ex"]), 2)
    return {
        "name": name,
        "qty": qty,
        "unit_ex": unit,
        "total_ex": round(unit * qty, 2),
        "icon": info["icon"],
    }


def _grade_mod(mod: dict[str, Any], targets: list[dict[str, Any]], archetype: str) -> str:
    low = str(mod.get("text") or "").lower()
    if any(kw in low for kw in _DEAD_KEYWORDS):
        return "dead"
    if archetype in ("spell_es", "minion") and "accuracy" in low:
        return "dead"
    matched = any(
        any(kw in low for kw in t.get("keywords") or [])
        for t in targets
    )
    if matched and (mod.get("tier_label") in ("T1", "T2") or mod.get("fractured")):
        return "keeper"
    if matched:
        return "useful"
    if any(k in low for k in ("resistance", "maximum life", "maximum energy shield", "maximum mana", "cast speed", "attack speed", "critical", "movement speed", "strength", "dexterity", "intelligence", "spirit")):
        return "useful"
    return "dead"


def _pick_essence_for(slot: str, archetype: str) -> str:
    if slot == "Boots":
        return "Greater Essence of Haste"
    if archetype in ("spell_es", "minion"):
        return "Greater Essence of Sorcery" if slot in ("Weapon 1", "Weapon 2") else "Greater Essence of the Body"
    return "Greater Essence of Battle" if slot in ("Weapon 1", "Weapon 2") else "Greater Essence of the Body"


def analyze_item_craft(
    item_text: str,
    economy_index: Any,
    affix_data: dict[str, Any] | None = None,
    archetype: str = "auto",
    budget_tier: str = "mid",
    build_target: dict[str, Any] | None = None,
    character_level: int | None = None,
    context_mode: str = "endgame_map",
    trade_stats: dict[str, str] | None = None,
    league: str = "Standard",
    previous_item_text: str | None = None,
    build_personalization: dict[str, Any] | None = None,
    atlas_strategies: list[dict[str, Any]] | None = None,
    craft_goal: str = "endgame_bis",
    coach_mode: str = "endgame_trading",
) -> dict[str, Any]:
    goal = (craft_goal or "endgame_bis").strip().lower()
    if goal not in ("quick_upgrade", "endgame_bis", "profit_flip"):
        goal = "endgame_bis"
    mode_norm = (coach_mode or "endgame_trading").strip().lower()
    if mode_norm not in ("character_leveling", "endgame_trading"):
        mode_norm = "endgame_trading"
    eff_char_lvl = int(character_level or (build_personalization or {}).get("level") or 0)
    is_low_level_char = (mode_norm == "character_leveling") and (0 < eff_char_lvl < 65)
    if is_low_level_char:
        goal = "quick_upgrade"
        budget_tier = "budget"
    """Full PoE 2 crafting verdict, 3P/3S matrix, live currency steps & target card."""
    snap = getattr(economy_index, "_snap", None) or {}
    rates = snap.get("rates") or {}
    ex_per_div = float(rates.get("ex_per_div", 360.0) or 360.0)

    parsed = parse_clipboard_item(item_text, affix_data)
    slot = parsed["slot"]
    rarity = parsed["rarity"]
    ilvl = parsed["item_level"]
    target_info = recommend_target_affixes(slot, archetype, parsed["base_type"], affix_data)
    arch = target_info["archetype"]
    t_pre = target_info["target_prefixes"]
    t_suf = target_info["target_suffixes"]
    finisher = target_info["recommended_finisher"]

    # Grade each mod (boost priority mods from active build personalization)
    prio_stats = [
        str(s).lower()
        for s in ((build_personalization or {}).get("priority_stats") or [])
    ]
    for m in parsed["analyzed_mods"]:
        pool = t_pre if m["mod_type"] == "Prefix" else t_suf
        m["quality"] = _grade_mod(m, pool, arch)
        if m["quality"] == "useful" and prio_stats:
            low_txt = str(m.get("text") or "").lower()
            if any(ps in low_txt for ps in prio_stats):
                m["quality"] = "keeper"

    pre_mods = [m for m in parsed["analyzed_mods"] if m["mod_type"] == "Prefix"][:3]
    suf_mods = [m for m in parsed["analyzed_mods"] if m["mod_type"] == "Suffix"][:3]
    whittling_mod = parsed["lowest_ilvl_mod"]

    keeper_count = sum(1 for m in parsed["analyzed_mods"] if m["quality"] == "keeper")
    useful_count = sum(1 for m in parsed["analyzed_mods"] if m["quality"] == "useful")
    dead_count = sum(1 for m in parsed["analyzed_mods"] if m["quality"] == "dead")
    open_p = max(0, 3 - len(pre_mods))
    open_s = max(0, 3 - len(suf_mods))

    # Build 3P / 3S visual matrices
    def _build_slots(mod_list: list[dict[str, Any]], targets: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for idx in range(3):
            hint = targets[idx]["stat"] if idx < len(targets) else "High-tier build stat"
            if idx < len(mod_list):
                m = mod_list[idx]
                is_whittle = bool(
                    not parsed["corrupted"]
                    and whittling_mod is not None
                    and m is whittling_mod
                    and m["quality"] == "dead"
                    and not m["fractured"]
                )
                out.append({
                    "slot_num": idx + 1,
                    "status": m["quality"],
                    "current_mod": m["text"],
                    "tier_label": m["tier_label"],
                    "ilvl_req": m["ilvl_req"],
                    "fractured": m["fractured"],
                    "whittling_target": is_whittle,
                    "target_hint": hint,
                })
            else:
                out.append({
                    "slot_num": idx + 1,
                    "status": "open",
                    "current_mod": None,
                    "tier_label": None,
                    "ilvl_req": None,
                    "fractured": False,
                    "whittling_target": False,
                    "target_hint": hint,
                })
        return out

    prefix_slots = _build_slots(pre_mods, t_pre)
    suffix_slots = _build_slots(suf_mods, t_suf)

    # Identify missing key stats
    all_mod_text = " ".join(m["text"].lower() for m in parsed["analyzed_mods"])
    missing_key_stats: list[str] = []
    for t in t_pre + t_suf:
        if not any(kw in all_mod_text for kw in t.get("keywords") or []):
            missing_key_stats.append(t["stat"])

    # Live value heuristic (conservative PoE 2 estimates)
    est_val_ex = max(15.0, (keeper_count * 420.0 + useful_count * 95.0) * (1.2 if ilvl >= 81 else 0.7))
    if rarity == "Normal" and ilvl >= 81:
        est_val_ex = 580.0
    elif rarity == "Magic" and keeper_count >= 1:
        est_val_ex = 760.0

    # Crafting state machine
    steps: list[dict[str, Any]] = []
    warnings: list[str] = []
    verdict = "CRAFT IT"
    verdict_tone = "emerald"
    summary_reason = ""
    ess_name = _pick_essence_for(slot, arch)

    if parsed["corrupted"]:
        verdict = "CORRUPTED — CANNOT CRAFT"
        verdict_tone = "coral"
        summary_reason = "This item is Corrupted. No currency, Essence, or Omen can modify its affixes."
        warnings.append("Corrupted items cannot be socketed, rerolled, or finished with Omens.")
        steps.append({
            "step_num": 1,
            "phase": "STOP",
            "action_title": "Do Not Spend Currency",
            "currencies": [],
            "instruction": f"Use as-is only if it beats your current slot; otherwise replace with an uncorrupted ilvl 81+ {target_info['recommended_base']}.",
            "stop_rule": "Zero further crafting is possible on Corrupted items.",
        })
        est_cost_ex = 0.0
    elif parsed.get("mirrored"):
        verdict = "MIRRORED — CANNOT CRAFT"
        verdict_tone = "coral"
        summary_reason = "This item is Mirrored. No currency, Essence, or Omen can modify its affixes."
        warnings.append("Mirrored items cannot be socketed, rerolled, or finished with Omens.")
        steps.append({
            "step_num": 1,
            "phase": "STOP",
            "action_title": "Do Not Spend Currency",
            "currencies": [],
            "instruction": f"Use as-is only if it beats your current slot; otherwise replace with a non-Mirrored ilvl 81+ {target_info['recommended_base']}.",
            "stop_rule": "Zero further crafting is possible on Mirrored items.",
        })
        est_cost_ex = 0.0
    elif rarity == "Unique":
        verdict = "UNIQUE — FINISH ONLY"
        verdict_tone = "sky"
        unique_price_ex = 0.0
        for u in snap.get("unique_prices") or []:
            if isinstance(u, dict) and str(u.get("name") or "").strip().lower() == parsed["name"].strip().lower():
                unique_price_ex = float(u.get("price_ex") or 0.0)
                break
        if unique_price_ex > 0:
            est_val_ex = unique_price_ex
        summary_reason = (
            f"Unique items cannot be crafted with Essences or Omens. Live market value: "
            f"~{est_val_ex:,.0f} ex ({est_val_ex / ex_per_div:.2f} div)."
        )
        fin_currs = [_chip(economy_index, "Artificer's Orb", 1, 1.0)] if slot not in ("Ring 1", "Amulet", "Belt") else []
        steps.append({
            "step_num": 1,
            "phase": "FINISH",
            "action_title": finisher["title"],
            "currencies": fin_currs,
            "instruction": finisher["detail"],
            "stop_rule": "Only Vaal-corrupt Uniques you can afford to brick or replace.",
        })
        est_cost_ex = sum(c["total_ex"] for s in steps for c in s["currencies"])
    elif character_level is not None and 0 < character_level < 65 and ilvl < 65:
        # Level-aware Campaign / Leveling crafting mode — cheap orbs ONLY, zero endgame Omens!
        if open_p == 0 and open_s == 0:
            verdict = "USE WHILE LEVELING"
            verdict_tone = "sky"
            summary_reason = (
                f"Lv {character_level} Campaign ({context_mode}): full rare item — use while leveling and save "
                f"Exalts/Omens for ilvl 81+ Endgame bases."
            )
            steps = [
                {
                    "step_num": 1,
                    "phase": "FINISH",
                    "action_title": "Equip & Move On",
                    "currencies": [],
                    "instruction": "No currency needed while leveling. Replace as higher-level bases drop in later Acts.",
                    "stop_rule": "Save all Exalts & Omens until Level 65+ (Endgame).",
                }
            ]
        elif rarity in ("Normal", "Magic") or dead_count < 2:
            verdict = "LEVELING CRAFT"
            verdict_tone = "emerald"
            summary_reason = (
                f"Lv {character_level} Campaign ({context_mode}): use cheap leveling currency only — "
                f"save Exalts/Omens for Endgame (ilvl 81+)."
            )
            steps = [
                {
                    "step_num": 1,
                    "phase": "NOW",
                    "action_title": "Cheap Campaign Roll",
                    "currencies": (
                        [_chip(economy_index, "Orb of Transmutation", 1, 0.26), _chip(economy_index, "Orb of Augmentation", 1, 0.25)]
                        if rarity == "Normal"
                        else [_chip(economy_index, "Orb of Augmentation", 1, 0.25)]
                        if rarity == "Magic"
                        else [_chip(economy_index, "Orb of Alchemy", 1, 1.11)]
                    ),
                    "instruction": f"Roll cheaply for Life, Energy Shield, Resistances, or Movement Speed suitable for Lv {character_level}.",
                    "stop_rule": "Stop as soon as you hit 1–2 useful leveling stats.",
                },
                {
                    "step_num": 2,
                    "phase": "NEXT",
                    "action_title": "Optional Cheap Rare Upgrade",
                    "currencies": [_chip(economy_index, "Regal Orb", 1, 0.85)],
                    "instruction": "Only use a Regal or cheap Essence (< 2 ex) if the base gives a big instant DPS/survival jump.",
                    "stop_rule": "Never spend Omen of Whittling or Fracturing Orbs during Campaign.",
                },
            ]
        else:
            verdict = "DO NOT CRAFT — BUY INSTEAD"
            verdict_tone = "coral"
            summary_reason = f"Lv {character_level} Campaign: too many dead mods on this base — vendor and pick up a cleaner drop."
            steps = [
                {
                    "step_num": 1,
                    "phase": "STOP",
                    "action_title": "Keep Moving / Vendor",
                    "currencies": [],
                    "instruction": "Don't invest currency here; grab a fresh drop in the next zone.",
                    "stop_rule": "Save currency for better bases.",
                }
            ]
        est_cost_ex = sum(c["total_ex"] for s in steps for c in s["currencies"])
    elif 0 < ilvl < 65:
        verdict = "DO NOT CRAFT — BUY INSTEAD"
        verdict_tone = "coral"
        summary_reason = f"Item Level {ilvl} is too low to roll endgame T1 affixes (needs ilvl 81+ for top +Skill Levels, 35% MS, and T1 ES/Res)."
        warnings.append(f"ilvl {ilvl} cannot hit T1 endgame tiers — save your currency for an ilvl 81+ {target_info['recommended_base']}.")
        steps.append({
            "step_num": 1,
            "phase": "STOP",
            "action_title": f"Switch to an ilvl 81+ {target_info['recommended_base']}",
            "currencies": [],
            "instruction": "Use this piece temporarily while leveling, then craft or buy directly on an ilvl 81+ base.",
            "stop_rule": "Never spend Exalts or Omens on sub-65 bases.",
        })
        est_cost_ex = 0.0
    elif rarity == "Normal":
        verdict = "CRAFT IT"
        verdict_tone = "emerald"
        summary_reason = f"Clean ilvl {ilvl} white {parsed['base_type']} base — ideal starting canvas for Transmute → Essence → Omen Exalt crafting."
        steps = [
            {
                "step_num": 1,
                "phase": "NOW",
                "action_title": "Roll First Good Magic Mod",
                "currencies": [_chip(economy_index, "Orb of Transmutation", 1, 0.26), _chip(economy_index, "Orb of Augmentation", 1, 0.25)],
                "instruction": f"Apply Transmutation + Augmentation. Look for '{t_pre[0]['stat']}' or '{t_suf[0]['stat']}'.",
                "stop_rule": "Stop rolling as soon as you hit 1–2 strong T1/T2 mods.",
            },
            {
                "step_num": 2,
                "phase": "NEXT",
                "action_title": "Upgrade to Rare with Targeted Essence",
                "currencies": [_chip(economy_index, ess_name, 1, 0.9)],
                "instruction": f"Apply {ess_name} to promote Magic → Rare while locking a guaranteed synergistic stat.",
                "stop_rule": "If both new mods are dead, start over on another cheap white base.",
            },
            {
                "step_num": 3,
                "phase": "NEXT",
                "action_title": "Fill Open Prefix/Suffix with Omen Control",
                "currencies": [_chip(economy_index, "Omen of Sinistral Exaltation", 1, 16.5), _chip(economy_index, "Exalted Orb", 1, 1.0)],
                "instruction": "Activate Sinistral (Prefix) or Dextral (Suffix) Exaltation before slamming Exalted Orbs so you never pollute the wrong side.",
                "stop_rule": "Stop spending if you brick 2 open slots.",
            },
            {
                "step_num": 4,
                "phase": "FINISH",
                "action_title": finisher["title"],
                "currencies": [_chip(economy_index, "Artificer's Orb", 1, 1.0)] if slot not in ("Ring 1", "Amulet", "Belt") else [],
                "instruction": finisher["detail"],
                "stop_rule": "Lock in 20% quality before equipping or listing.",
            },
        ]
        est_cost_ex = sum(c["total_ex"] for s in steps for c in s["currencies"])
    elif rarity == "Magic":
        verdict = "CRAFT IT"
        verdict_tone = "emerald"
        summary_reason = f"Strong ilvl {ilvl} Magic base ({keeper_count} keeper mod). Promote cleanly to Rare with {ess_name}."
        step_list: list[dict[str, Any]] = []
        snum = 1
        if len(parsed["analyzed_mods"]) < 2:
            step_list.append({
                "step_num": snum,
                "phase": "NOW",
                "action_title": "Add Second Magic Mod",
                "currencies": [_chip(economy_index, "Orb of Augmentation", 1, 0.25)],
                "instruction": "Fill the empty Magic side cheaply before spending an Essence.",
                "stop_rule": "Proceed immediately even if the second mod is just decent.",
            })
            snum += 1
        step_list.append({
            "step_num": snum,
            "phase": "NEXT",
            "action_title": f"Upgrade Magic → Rare via {ess_name}",
            "currencies": [_chip(economy_index, ess_name, 1, 0.9)],
            "instruction": f"Apply {ess_name} to preserve your Magic mod and guarantee a second core stat.",
            "stop_rule": "Abort into a new base if the Rare turns out with 2 dead mods.",
        })
        snum += 1
        step_list.append({
            "step_num": snum,
            "phase": "NEXT",
            "action_title": "Targeted Omen Exalt",
            "currencies": [_chip(economy_index, "Omen of Dextral Exaltation", 1, 11.1), _chip(economy_index, "Exalted Orb", 1, 1.0)],
            "instruction": "Use Sinistral (Prefix) or Dextral (Suffix) Exaltation to fill open slots safely.",
            "stop_rule": "Stop slamming once key stats are met or 2 slots brick.",
        })
        snum += 1
        step_list.append({
            "step_num": snum,
            "phase": "FINISH",
            "action_title": finisher["title"],
            "currencies": [_chip(economy_index, "Artificer's Orb", 1, 1.0)] if slot not in ("Ring 1", "Amulet", "Belt") else [],
            "instruction": finisher["detail"],
            "stop_rule": "Finish sockets/quality before trade listing.",
        })
        steps = step_list
        est_cost_ex = sum(c["total_ex"] for s in steps for c in s["currencies"])
    elif open_p == 0 and open_s == 0:
        if dead_count == 0:
            verdict = "SELL / USE AS-IS"
            verdict_tone = "emerald"
            summary_reason = f"Full 3P/3S Rare with {keeper_count} keeper mods and zero dead affixes — ready to equip or list."
            steps = [
                {
                    "step_num": 1,
                    "phase": "FINISH",
                    "action_title": finisher["title"],
                    "currencies": [_chip(economy_index, "Artificer's Orb", 1, 1.0)] if slot not in ("Ring 1", "Amulet", "Belt") else [],
                    "instruction": finisher["detail"],
                    "stop_rule": "Do NOT reroll a clean 6-mod item.",
                }
            ]
        elif whittling_mod and whittling_mod["quality"] == "dead" and keeper_count >= 3:
            whittle_chip = _chip(economy_index, "Omen of Whittling", 1, 1809.3)
            chaos_chip = _chip(economy_index, "Chaos Orb", 1, 15.7)
            verdict = "ENDGAME OMEN FINISH"
            verdict_tone = "amber"
            summary_reason = (
                f"5 strong mods + 1 low-ilvl dead mod ('{whittling_mod['text']}', ilvl {whittling_mod['ilvl_req']}). "
                f"Omen of Whittling safely removes ONLY that lowest-ilvl mod."
            )
            warnings.append(
                f"Omen of Whittling costs ~{whittle_chip['unit_ex']:,.0f} ex ({whittle_chip['unit_ex'] / ex_per_div:.1f} div) — "
                f"only spend if the finished item is worth >= 8 div!"
            )
            steps = [
                {
                    "step_num": 1,
                    "phase": "FIX",
                    "action_title": "Surgical Reroll Lowest-ilvl Dead Mod",
                    "currencies": [whittle_chip, chaos_chip],
                    "instruction": (
                        f"Activate Omen of Whittling in inventory (red border), then apply 1× Chaos Orb. "
                        f"Guaranteed to remove '{whittling_mod['text']}' (ilvl {whittling_mod['ilvl_req']}) while keeping the other 5 mods."
                    ),
                    "stop_rule": "Stop immediately after hitting a T1/T2 useful stat.",
                },
                {
                    "step_num": 2,
                    "phase": "FINISH",
                    "action_title": finisher["title"],
                    "currencies": [],
                    "instruction": finisher["detail"],
                    "stop_rule": "Apply quality/catalysts/anoint after finalizing affixes.",
                },
            ]
        else:
            verdict = "DO NOT CRAFT — BUY INSTEAD"
            verdict_tone = "coral"
            summary_reason = f"Full 6-mod Rare with {dead_count} dead affixes. Cheaper to buy or recraft on a fresh ilvl 81+ base."
            warnings.append("Targeted Omen rerolls cost ~4.9 div per attempt — do not chase dead-mod items.")
            steps = [
                {
                    "step_num": 1,
                    "phase": "STOP",
                    "action_title": "Sell As-Is or Replace",
                    "currencies": [],
                    "instruction": f"List cheaply or keep temporarily while buying/crafting a clean ilvl 81+ {target_info['recommended_base']}.",
                    "stop_rule": "Never sink Omens into items with 2+ dead mods.",
                }
            ]
        est_cost_ex = sum(c["total_ex"] for s in steps for c in s["currencies"])
    else:
        # Rare with open Prefix or Suffix slots
        if dead_count >= 2:
            verdict = "DO NOT CRAFT — BUY INSTEAD"
            verdict_tone = "coral"
            summary_reason = f"This item already has {dead_count} dead mods — spending Omens here is negative EV."
            warnings.append("Better value to buy or start fresh on a clean ilvl 81+ base.")
            steps = [
                {
                    "step_num": 1,
                    "phase": "STOP",
                    "action_title": "Abort & Replace Base",
                    "currencies": [],
                    "instruction": f"Keep temporarily or vendor/sell; move crafting currency to a clean {target_info['recommended_base']}.",
                    "stop_rule": "Do not slam Omens onto multi-brick items.",
                }
            ]
            est_cost_ex = 0.0
        else:
            if keeper_count >= 2:
                verdict = "FINISH WITH OMENS"
                verdict_tone = "sky"
                summary_reason = (
                    f"Strong ilvl {ilvl} base with {keeper_count} keeper mod(s) and {open_p}P / {open_s}S open. "
                    f"Use directional Exaltation Omens to finish safely."
                )
            else:
                verdict = "CRAFT IT"
                verdict_tone = "emerald"
                summary_reason = f"Playable ilvl {ilvl} Rare with {open_p}P / {open_s}S open slots ready to slam cheaply."

            snum = 1
            if open_p > 0 and open_s > 0 and budget_tier == "endgame":
                steps.append({
                    "step_num": snum,
                    "phase": "NOW",
                    "action_title": "Double-Mod Exalt Slam (Open Prefix + Suffix)",
                    "currencies": [_chip(economy_index, "Omen of Greater Exaltation", 1, 5.1), _chip(economy_index, "Exalted Orb", 1, 1.0)],
                    "instruction": f"Both sides have open space ({open_p}P / {open_s}S). Activate Omen of Greater Exaltation + Exalted Orb to add 2 mods for 1 orb.",
                    "stop_rule": "Check open slots after slamming before applying the final mod.",
                })
                snum += 1
            elif open_p > 0:
                steps.append({
                    "step_num": snum,
                    "phase": "NOW",
                    "action_title": f"Force Prefix ({t_pre[min(len(pre_mods), 2)]['stat']})",
                    "currencies": [_chip(economy_index, "Omen of Sinistral Exaltation", 1, 16.5), _chip(economy_index, "Exalted Orb", 1, 1.0)],
                    "instruction": "Activate Omen of Sinistral Exaltation (red border), then apply 1× Exalted Orb to guarantee a Prefix.",
                    "stop_rule": "Stop if you hit a high-tier target Prefix.",
                })
                snum += 1
            if open_s > 0:
                steps.append({
                    "step_num": snum,
                    "phase": "NEXT" if steps else "NOW",
                    "action_title": f"Force Suffix ({t_suf[min(len(suf_mods), 2)]['stat']})",
                    "currencies": [_chip(economy_index, "Omen of Dextral Exaltation", 1, 11.1), _chip(economy_index, "Exalted Orb", 1, 1.0)],
                    "instruction": "Activate Omen of Dextral Exaltation (red border), then apply 1× Exalted Orb to guarantee a Suffix.",
                    "stop_rule": "Stop if resistances/speed are capped.",
                })
                snum += 1

            # PoE 2 1.0 Crystallisation + Perfect Essence fix (dramatically cheaper than Whittling!)
            if dead_count == 1:
                dead_mod_obj = next((m for m in parsed["analyzed_mods"] if m["quality"] == "dead" and not m["fractured"]), None)
                if dead_mod_obj is not None:
                    d_side = dead_mod_obj.get("mod_type")
                    opp_keepers = sum(
                        1 for m in parsed["analyzed_mods"]
                        if m["mod_type"] != d_side and m["quality"] in ("keeper", "useful")
                    )
                    if d_side in ("Prefix", "Suffix") and opp_keepers >= 2:
                        cryst_omen = "Omen of Sinistral Crystallisation" if d_side == "Prefix" else "Omen of Dextral Crystallisation"
                        cryst_omen_fb = 62.7 if d_side == "Prefix" else 106.2
                        perf_ess = "Perfect Essence of Battle" if d_side == "Prefix" else "Perfect Essence of Haste"
                        perf_ess_fb = 35.2 if d_side == "Prefix" else 30.7
                        cryst_chip = _chip(economy_index, cryst_omen, 1, cryst_omen_fb)
                        ess_chip = _chip(economy_index, perf_ess, 1, perf_ess_fb)
                        steps.append({
                            "step_num": snum,
                            "phase": "FIX",
                            "action_title": f"1.0 Deterministic Swap: {cryst_omen} + {perf_ess}",
                            "currencies": [cryst_chip, ess_chip],
                            "instruction": (
                                f"Much cheaper than Whittling (~{cryst_chip['unit_ex'] + ess_chip['unit_ex']:.0f} ex): "
                                f"activate {cryst_omen} then apply {perf_ess} to replace ONLY a {d_side} "
                                f"(protects your {opp_keepers} good opposite-side mods; PoE 2 1.0 allows max 1 Essence mod per item)."
                            ),
                            "stop_rule": "Respect the 1-Essence limit — do not apply a second Essence afterwards.",
                        })
                        snum += 1

            # Well of Souls Desecration note on ilvl 81+ open-slot endgame items
            if ilvl >= 81 and (open_p > 0 or open_s > 0) and slot in ("Weapon 1", "Weapon 2", "Amulet", "Ring 1"):
                necro_omen = "Omen of Sinistral Necromancy" if open_p > 0 else "Omen of Dextral Necromancy"
                necro_fb = 111.8 if open_p > 0 else 99.8
                steps.append({
                    "step_num": snum,
                    "phase": "NEXT",
                    "action_title": f"Well of Souls Desecration ({necro_omen})",
                    "currencies": [_chip(economy_index, necro_omen, 1, necro_fb)],
                    "instruction": (
                        f"Optional endgame 1.0 step: activate {necro_omen} before unveiling at the Well of Souls "
                        f"to guarantee a targeted {'Prefix' if open_p > 0 else 'Suffix'} desecrated modifier."
                    ),
                    "stop_rule": "Pair with Omen of Abyssal Echoes only on high-value (10+ div) fractured bases.",
                })
                snum += 1

            # Check if there is 1 dead lowest-ilvl mod suitable for optional Whittling FIX
            if dead_count == 1 and whittling_mod and whittling_mod["quality"] == "dead":
                whittle_chip = _chip(economy_index, "Omen of Whittling", 1, 1809.3)
                chaos_chip = _chip(economy_index, "Chaos Orb", 1, 15.7)
                warnings.append(
                    f"Optional FIX: '{whittling_mod['text']}' (ilvl {whittling_mod['ilvl_req']}) is your lowest-ilvl mod — "
                    f"Omen of Whittling (~{whittle_chip['unit_ex'] / ex_per_div:.1f} div) removes ONLY that mod."
                )
                steps.append({
                    "step_num": snum,
                    "phase": "FIX",
                    "action_title": "Optional: Whittle Lowest-ilvl Dead Mod",
                    "currencies": [whittle_chip, chaos_chip],
                    "instruction": f"Only if this item is worth >= 8 div after fixing: activate Omen of Whittling + Chaos Orb to replace '{whittling_mod['text']}'.",
                    "stop_rule": "Skip if a fresh base on Trade2 costs less than Omen of Whittling.",
                })
                snum += 1

            steps.append({
                "step_num": snum,
                "phase": "FINISH",
                "action_title": finisher["title"],
                "currencies": [_chip(economy_index, "Artificer's Orb", 1, 1.0)] if slot not in ("Ring 1", "Amulet", "Belt") else [],
                "instruction": finisher["detail"],
                "stop_rule": "Apply quality/sockets/catalysts only after finalizing affixes.",
            })
            # Exclude optional expensive FIX step from baseline craft cost estimate
            est_cost_ex = sum(
                c["total_ex"] for s in steps if s["phase"] != "FIX" for c in s["currencies"]
            )

    est_cost_ex = round(est_cost_ex, 2)
    est_val_ex = round(est_val_ex, 2)
    profitable = est_val_ex > est_cost_ex * 1.15 and verdict not in ("CORRUPTED — CANNOT CRAFT", "DO NOT CRAFT — BUY INSTEAD")

    # Informative PoE 2 1.0 special base & modifier notes (Verisium / Bloodmarked)
    bt_low_note = str(parsed.get("base_type") or "").lower()
    if "runeforged" in bt_low_note or "runemastered" in bt_low_note:
        warnings.append("Verisium Runeforged/Runemastered base detected — preserves enhanced socket/implicit properties.")
    if "of blood" in item_text.lower() or "bloodmarked" in item_text.lower() or "surpassing chance" in item_text.lower():
        warnings.append("Bloodmarked Conquerors modifier detected — high-value 1.0 league affix; protect with directional Omens.")

    # Phase 1 v2 enrichments: real pool odds, advanced options, step diff, Trade2 link, funding bridge
    from backend.economy_studio.craft_simulator import (
        compute_advanced_options,
        compute_item_diff,
        compute_pool_odds,
    )

    pool_odds = compute_pool_odds(parsed, target_info, affix_data, economy_index)
    advanced_options = compute_advanced_options(parsed, economy_index)

    # Goal-aware step & verdict adaptation (Quick Upgrade / Endgame BiS / Profit Flip)
    if goal == "quick_upgrade" and not parsed["corrupted"] and rarity != "Unique" and not (0 < ilvl < 65):
        expensive_omens = {
            "Omen of Whittling",
            "Omen of Greater Exaltation",
            "Omen of Sinistral Exaltation",
            "Omen of Dextral Exaltation",
            "Omen of Sinistral Crystallisation",
            "Omen of Dextral Crystallisation",
            "Omen of Sinistral Necromancy",
            "Omen of Dextral Necromancy",
            "Omen of Abyssal Echoes",
        }
        adapted_steps: list[dict[str, Any]] = []
        changed_quick = False
        for s in steps:
            currs = list(s.get("currencies") or [])
            has_exp = any(c.get("name") in expensive_omens for c in currs)
            if s.get("phase") == "FIX" and has_exp:
                changed_quick = True
                continue
            if has_exp:
                changed_quick = True
                cheap_currs = [c for c in currs if c.get("name") not in expensive_omens]
                if not cheap_currs:
                    cheap_currs = [_chip(economy_index, "Exalted Orb", 1, 1.0)]
                adapted_steps.append({
                    **s,
                    "action_title": "Budget Exalt Slam (No Expensive Omens)",
                    "currencies": cheap_currs,
                    "instruction": "Skip expensive Omens for a fast upgrade — apply cheap currency directly and equip once you hit 1–2 useful stats.",
                    "stop_rule": "Stop immediately after hitting playable Life/ES/Res or speed.",
                })
            else:
                adapted_steps.append(s)
        if not adapted_steps:
            adapted_steps.append({
                "step_num": 1,
                "phase": "FINISH",
                "action_title": "Equip As-Is & Save Currency",
                "currencies": [],
                "instruction": "Skip expensive Omen crafting for a Quick Upgrade — use this item as-is while farming a cleaner base.",
                "stop_rule": "Save high-value Omens for Endgame BiS crafts.",
            })
        for idx_s, s_obj in enumerate(adapted_steps, start=1):
            s_obj["step_num"] = idx_s
        steps = adapted_steps
        est_cost_ex = round(sum(c["total_ex"] for s in steps for c in s.get("currencies") or []), 2)
        if changed_quick:
            summary_reason = f"Quick Upgrade mode: stripped expensive Omens to keep total step cost low (~{est_cost_ex:,.0f} ex)."
            if verdict in ("ENDGAME OMEN FINISH", "FINISH WITH OMENS"):
                verdict = "QUICK UPGRADE"
                verdict_tone = "emerald"

    elif goal == "profit_flip" and not parsed["corrupted"] and rarity != "Unique":
        all_step_cost_ex = sum(c["total_ex"] for s in steps for c in s.get("currencies") or [])
        ev_cost_check = max(est_cost_ex, all_step_cost_ex, float(pool_odds.get("expected_ev_cost_ex") or 0.0))
        if ev_cost_check > est_val_ex * 0.70 and est_val_ex > 0:
            verdict = "BUY / SELL RAW — LOW MARGIN"
            verdict_tone = "coral"
            warnings.append(
                f"Profit Flip alert: expected cost (~{ev_cost_check / ex_per_div:.2f} div) exceeds 70% of "
                f"estimated sale value (~{est_val_ex / ex_per_div:.2f} div)."
            )
            summary_reason = (
                f"Profit Flip mode: insufficient margin (EV cost ~{ev_cost_check / ex_per_div:.2f} div "
                f"vs ~{est_val_ex / ex_per_div:.2f} div finished value). Sell raw or buy finished instead."
            )

    # Guided UX payload: 4-step progress stepper, DO THIS NEXT card, jargon-buster chips,
    # Craft vs Buy comparison, and PoE 2 visual tooltip lines
    if rarity == "Normal" and not parsed["corrupted"]:
        cur_stage = 0
    elif rarity == "Magic" and not parsed["corrupted"]:
        cur_stage = 1
    elif parsed["corrupted"] or rarity == "Unique" or (open_p == 0 and open_s == 0 and dead_count == 0):
        cur_stage = 3
    else:
        cur_stage = 2
    stage_defs = [
        ("base", "1. Base"),
        ("essence", "2. Essence"),
        ("omens", "3. Omen / Exalt"),
        ("finish", "4. Finish"),
    ]
    stage_progress = [
        {
            "key": k,
            "label": lbl,
            "status": "done" if i < cur_stage else "current" if i == cur_stage else "upcoming",
        }
        for i, (k, lbl) in enumerate(stage_defs)
    ]

    first_step = steps[0] if steps else {
        "phase": "STOP",
        "action_title": "Do Not Spend Currency",
        "instruction": summary_reason,
        "stop_rule": "Compare directly on Trade2 before crafting.",
        "currencies": [],
    }
    f_phase = str(first_step.get("phase") or "NOW").upper()
    f_title = str(first_step.get("action_title") or "Next Step")
    f_instr = str(first_step.get("instruction") or summary_reason)
    f_currs = list(first_step.get("currencies") or [])
    f_blob = " ".join([f_title, f_instr, " ".join(str(c.get("name") or "") for c in f_currs)])
    f_blob_l = f_blob.lower()

    if f_phase in ("STOP", "FINISH"):
        primary_action: str | None = None
    elif "whittling" in f_blob_l:
        primary_action = "whittling"
    elif "sinistral" in f_blob_l:
        primary_action = "sinistral_exalt"
    elif "dextral" in f_blob_l:
        primary_action = "dextral_exalt"
    elif "fractur" in f_blob_l:
        primary_action = "fracture"
    elif "exalted orb" in f_blob_l:
        primary_action = "exalt"
    else:
        primary_action = "exalt" if (open_p > 0 or open_s > 0) else None

    mechanic_tips: list[str] = []
    if "sinistral" in f_blob_l:
        mechanic_tips.append("Sinistral = Prefix (Left side of item mods)")
    if "dextral" in f_blob_l:
        mechanic_tips.append("Dextral = Suffix (Right side of item mods)")
    if "whittling" in f_blob_l:
        wt_txt = f" ({whittling_mod['text']})" if whittling_mod else ""
        mechanic_tips.append(f"Omen of Whittling = Always removes ONLY the lowest-ilvl mod{wt_txt}")
    if "omen of " in f_blob_l:
        mechanic_tips.append("How Omens work: Right-click the Omen in your inventory (red border) BEFORE applying the orb.")
    if "essence" in f_blob_l:
        mechanic_tips.append("Greater Essences upgrade Magic → Rare while locking 1 guaranteed stat.")

    if open_p > 0 and open_s > 0 and f_phase not in ("STOP", "FINISH"):
        why_line = f"You have {open_p} open Prefix and {open_s} open Suffix slots. {f_instr}"
    elif f_phase == "FIX" and whittling_mod:
        why_line = f"Your lowest-ilvl mod is dead ('{whittling_mod['text']}', ilvl {whittling_mod['ilvl_req']}). {f_instr}"
    else:
        why_line = f_instr

    next_move = {
        "headline": f_title,
        "phase": f_phase,
        "why": why_line,
        "stop_if": str(first_step.get("stop_rule") or ""),
        "currencies": f_currs,
        "primary_action": primary_action,
        "mechanic_tips": mechanic_tips,
    }

    cvb_cost_div = round(max(est_cost_ex, float(pool_odds.get("expected_ev_cost_ex") or 0.0)) / ex_per_div, 2) if ex_per_div > 0 else 0.0
    cvb_buy_div = round(est_val_ex / ex_per_div, 2) if ex_per_div > 0 else 0.0
    cvb_savings_div = round(cvb_buy_div - cvb_cost_div, 2)
    if verdict.startswith(("DO NOT CRAFT", "BUY", "CORRUPTED")):
        cvb_rec = "BUY"
        cvb_headline = f"Buying beats crafting here — est. craft EV ~{cvb_cost_div:.2f} div vs ~{cvb_buy_div:.2f} div item value."
    elif verdict.startswith(("SELL", "USE", "UNIQUE")):
        cvb_rec = "USE_AS_IS"
        cvb_headline = f"Already strong (~{cvb_buy_div:.2f} div value) — equip or finish sockets/quality only."
    else:
        cvb_rec = "CRAFT"
        cvb_headline = f"Worth crafting: est. EV ~{cvb_cost_div:.2f} div → ~{cvb_buy_div:.2f} div finished value (delta {cvb_savings_div:+.2f} div)."

    craft_vs_buy = {
        "craft_cost_div": cvb_cost_div,
        "est_buy_div": cvb_buy_div,
        "savings_div": cvb_savings_div,
        "recommendation": cvb_rec,
        "headline": cvb_headline,
    }

    tooltip_lines: list[dict[str, Any]] = []
    for side_label, slot_list, hit_pct in (
        ("Prefix", prefix_slots, float(pool_odds.get("open_prefix_hit_pct") or 0.0)),
        ("Suffix", suffix_slots, float(pool_odds.get("open_suffix_hit_pct") or 0.0)),
    ):
        for sl in slot_list:
            if sl.get("current_mod"):
                st_q = str(sl.get("status") or "useful")
                is_wt = bool(sl.get("whittling_target"))
                badge = "KEEP" if st_q == "keeper" else "OK" if st_q == "useful" else "REMOVE THIS"
                tone = "emerald" if st_q == "keeper" else "sky" if st_q == "useful" else "coral"
                hint = (
                    "Lowest-ilvl mod — Whittling removes ONLY this"
                    if is_wt
                    else "Strong build stat"
                    if st_q == "keeper"
                    else "Playable filler stat"
                    if st_q == "useful"
                    else "Dead mod for this build"
                )
                tooltip_lines.append({
                    "side": side_label,
                    "text": str(sl["current_mod"]),
                    "badge": badge,
                    "tone": tone,
                    "tier_label": sl.get("tier_label"),
                    "ilvl_req": sl.get("ilvl_req"),
                    "fractured": bool(sl.get("fractured")),
                    "whittling_arrow": is_wt,
                    "is_open": False,
                    "hint": hint,
                })
            else:
                tooltip_lines.append({
                    "side": side_label,
                    "text": f"+ Open {side_label} Slot",
                    "badge": "OPEN",
                    "tone": "open",
                    "tier_label": None,
                    "ilvl_req": None,
                    "fractured": False,
                    "whittling_arrow": False,
                    "is_open": True,
                    "target_hint": str(sl.get("target_hint") or ""),
                    "hit_pct": hit_pct,
                    "hint": f"Click to view {hit_pct:.1f}% target roll odds",
                })

    guided = {
        "stage_progress": stage_progress,
        "next_move": next_move,
        "craft_vs_buy": craft_vs_buy,
        "tooltip_lines": tooltip_lines,
    }
    step_diff = (
        compute_item_diff(previous_item_text, item_text, affix_data, arch)
        if previous_item_text and previous_item_text.strip()
        else None
    )

    similar_trade_url: str | None = None
    if trade_stats:
        good_mods = [
            {"lines": [m["text"]]}
            for m in parsed["analyzed_mods"]
            if m.get("quality") in ("keeper", "useful")
        ]
        if good_mods:
            try:
                from backend.trade_links import build_trade_url

                url_res = build_trade_url(
                    league=league or "Standard",
                    slot=slot,
                    target_mods=good_mods,
                    trade_stats=trade_stats,
                    base_type=str(parsed.get("item_class") or slot).rstrip("s") if parsed.get("item_class") else None,
                )
                similar_trade_url = url_res.get("url")
            except Exception:
                similar_trade_url = None

    # Closed-loop Funding Bridge -> Atlas Profit
    funding_bridge: dict[str, Any] | None = None
    try:
        strats = atlas_strategies
        if strats is None:
            from backend.economy_studio.market_service import compute_atlas_profit

            strats = compute_atlas_profit(economy_index).get("strategies") or []
        if strats:
            cost_div_val = round(est_cost_ex / ex_per_div, 3) if ex_per_div > 0 else 0.0
            ev_div_val = float(pool_odds.get("expected_ev_cost_div") or 0.0)
            target_budget_div = max(cost_div_val, ev_div_val)
            fastest = max(strats, key=lambda s: float(s.get("div_per_hour") or 0.0))
            f_dph = max(float(fastest.get("div_per_hour") or 0.1), 0.1)
            minutes_needed = round((target_budget_div / f_dph) * 60.0, 1) if target_budget_div > 0 else 0.0

            # Match needed materials to self-farm strategy
            step_curr_names = [
                str(c.get("name") or "")
                for s in steps
                for c in (s.get("currencies") or [])
            ]
            self_farm: dict[str, Any] | None = None
            match_rules = [
                ("omen", "ritual_omens", "Ritual Altar Omen Hunting"),
                ("essence", "expedition_essence", "Essence & Expedition Mapping"),
                ("catalyst", "breach_juicing", "Breach Density & Splinter Mapping"),
                ("liquid", "delirium_emotions", "Delirium Mirror & Liquid Emotions"),
                ("soul core", "trial_of_chaos", "Trial of Chaos (10-Round Soul Cores)"),
            ]
            for kw, sid, fallback_name in match_rules:
                hit_mat = next((nm for nm in step_curr_names if kw in nm.lower()), None)
                if hit_mat:
                    st_obj = next((s for s in strats if s.get("id") == sid), None)
                    self_farm = {
                        "id": sid,
                        "name": (st_obj or {}).get("name", fallback_name),
                        "material_name": hit_mat,
                        "reason": f"Self-farm {hit_mat} directly in {(st_obj or {}).get('name', fallback_name)}.",
                    }
                    break

            funding_bridge = {
                "craft_cost_div": round(target_budget_div, 2),
                "fastest_strategy": {
                    "id": str(fastest.get("id") or ""),
                    "name": str(fastest.get("name") or ""),
                    "div_per_hour": round(float(fastest.get("div_per_hour") or 0.0), 2),
                    "minutes_needed": minutes_needed,
                },
                "self_farm_strategy": self_farm,
            }
    except Exception:
        funding_bridge = None

    m_req = re.search(r"Level:\s*(\d+)", item_text or "")
    req_level = int(m_req.group(1)) if m_req else 1
    bp_info = pool_odds.get("ilvl_breakpoints") or {}
    character_mode = {
        "character_name": str((build_personalization or {}).get("character_name") or ""),
        "active_build_label": str((build_personalization or {}).get("active_build_label") or ""),
        "character_level": eff_char_lvl,
        "context_mode": str(context_mode or "endgame_map"),
        "item_req_level": req_level,
        "usable_now": (eff_char_lvl == 0) or (req_level <= eff_char_lvl),
        "level_gap": max(0, req_level - eff_char_lvl) if eff_char_lvl > 0 else 0,
        "ilvl": ilvl,
        "locked_t1_count": len(bp_info.get("locked_t1_mods") or []),
        "locked_t1_note": str(bp_info.get("note") or ""),
        "safe_currencies": (
            ["Orb of Transmutation", "Orb of Augmentation", "Regal Orb", "Exalted Orb", "Lesser Essence"]
            if is_low_level_char
            else ["Exalted Orb", "Chaos Orb", "Greater Essence", "Omen of Sinistral/Dextral Exaltation"]
        ),
        "recommended_budget_cap_ex": 15.0 if is_low_level_char else round(max(float(est_cost_ex or 0.0), 50.0), 1),
        "priority_stats": list((build_personalization or {}).get("priority_stats") or []),
        "summary": (
            f"Lv {eff_char_lvl} leveling check: item req Lv {req_level} ({'usable now' if req_level <= eff_char_lvl else f'needs +{req_level - eff_char_lvl} lvls'})."
            if is_low_level_char
            else f"Character check (Lv {eff_char_lvl or 'Endgame'}): ilvl {ilvl} {parsed['base_type']} ({slot})."
        ),
    }

    ev_cost_ex = float(pool_odds.get("expected_ev_cost_ex") or 0.0)
    eff_cost_ex = max(float(est_cost_ex or 0.0), ev_cost_ex)
    net_margin_ex = round(float(est_val_ex or 0.0) - eff_cost_ex, 2)
    roi_pct = round((net_margin_ex / eff_cost_ex) * 100.0, 1) if eff_cost_ex > 0 else 0.0
    trade_verdict = (
        "BUY_ON_TRADE"
        if parsed["corrupted"] or net_margin_ex < -50.0 or (ilvl > 0 and ilvl < 78)
        else ("PROFITABLE_CRAFT" if net_margin_ex > 0.0 and roi_pct >= 15.0 else "CRAFT_FOR_USE")
    )
    endgame_trading_mode = {
        "league": league or "Standard",
        "ilvl": ilvl,
        "ilvl_endgame_ready": ilvl >= 81,
        "craft_cost_ex": round(float(est_cost_ex or 0.0), 2),
        "craft_cost_div": round(float(est_cost_ex or 0.0) / ex_per_div, 3) if ex_per_div > 0 else 0.0,
        "ev_cost_ex": round(ev_cost_ex, 2),
        "ev_cost_div": round(ev_cost_ex / ex_per_div, 3) if ex_per_div > 0 else 0.0,
        "finished_value_ex": round(float(est_val_ex or 0.0), 2),
        "finished_value_div": round(float(est_val_ex or 0.0) / ex_per_div, 2) if ex_per_div > 0 else 0.0,
        "net_margin_ex": net_margin_ex,
        "net_margin_div": round(net_margin_ex / ex_per_div, 2) if ex_per_div > 0 else 0.0,
        "roi_pct": roi_pct,
        "keeper_prefix_hit_pct": float(pool_odds.get("open_prefix_hit_pct") or 0.0),
        "keeper_suffix_hit_pct": float(pool_odds.get("open_suffix_hit_pct") or 0.0),
        "any_tier_prefix_hit_pct": float(pool_odds.get("any_tier_prefix_hit_pct") or 0.0),
        "any_tier_suffix_hit_pct": float(pool_odds.get("any_tier_suffix_hit_pct") or 0.0),
        "fracture_verdict": str(((advanced_options.get("fracture_ev") or {}).get("verdict")) or ((advanced_options.get("fracture_ev") or {}).get("reason")) or "N/A"),
        "similar_trade_url": similar_trade_url,
        "funding_minutes": (funding_bridge.get("fastest_strategy") or {}).get("minutes_needed") if funding_bridge else None,
        "trade_verdict": trade_verdict,
    }

    return {
        "parsed": parsed,
        "archetype": arch,
        "budget_tier": budget_tier,
        "verdict": verdict,
        "verdict_tone": verdict_tone,
        "summary_reason": summary_reason,
        "estimated_craft_cost_ex": est_cost_ex,
        "estimated_craft_cost_div": round(est_cost_ex / ex_per_div, 3) if ex_per_div > 0 else 0.0,
        "estimated_finished_value_ex": est_val_ex,
        "estimated_finished_value_div": round(est_val_ex / ex_per_div, 2) if ex_per_div > 0 else 0.0,
        "profitable_to_craft": profitable,
        "prefix_slots": prefix_slots,
        "suffix_slots": suffix_slots,
        "steps": steps,
        "warnings": warnings,
        "target_upgrade": {
            "recommended_base": target_info["recommended_base"],
            "target_prefixes": t_pre,
            "target_suffixes": t_suf,
            "missing_key_stats": missing_key_stats,
            "finisher": finisher,
            "build_target": build_target,
        },
        "pool_odds": pool_odds,
        "advanced_options": advanced_options,
        "step_diff": step_diff,
        "similar_trade_url": similar_trade_url,
        "build_personalization": build_personalization,
        "funding_bridge": funding_bridge,
        "craft_goal": goal,
        "guided": guided,
        "coach_mode": mode_norm,
        "character_mode": character_mode,
        "endgame_trading_mode": endgame_trading_mode,
        "data_source": "poe.ninja live currency/omen prices + PoB2 item_affixes.json",
    }
