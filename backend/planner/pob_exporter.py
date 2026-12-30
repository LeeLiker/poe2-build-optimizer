"""PoB2 XML/Code exporter, support gem selector, gear blueprint, and full plan orchestrator."""

from __future__ import annotations

import base64
import re
import urllib.parse
import xml.etree.ElementTree as ET
import xml.sax.saxutils as saxutils
import zlib
from typing import Any, Callable

from backend.optimizer.profile import score_stat_lines
from backend.planner.skill_dna import analyze_skill_kit
from backend.planner.tree_router import _node_mismatched_weapon, build_passive_route
from backend.trade_links import build_trade_url
_build_trade_url = build_trade_url

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_STARTER_RARE_WEAPON_MAP: dict[str, str] = {
    "bow": "Gemini Bow",
    "two hand mace": "Massive Greathammer",
    "one hand mace": "Massive Greathammer",
    "mace": "Massive Greathammer",
    "two hand sword": "Balanced Longsword",
    "dual swords": "Molten Shortsword",
    "one hand sword": "Molten Shortsword",
    "sword": "Molten Shortsword",
    "crossbow": "Elegant Crossbow",
    "quarterstaff": "Dreaming Quarterstaff",
    "spear": "Guardian Spear",
    "dagger": "Crescent Dagger",
    "dual daggers": "Crescent Dagger",
    "dagger & parrying shield": "Crescent Dagger",
    "claw": "Talon Claw",
    "flail": "Abyssal Flail",
    "staff": "Chiming Staff",
    "axe": "Massive Greathammer",
    "talisman": "Maji Talisman",
    "trap": "Mechanised Trap",
    "armoured shield": "Molten Shortsword",
    "any shield": "Molten Shortsword",
    "buckler": "Molten Shortsword",
    "targe": "Molten Shortsword",
}

_TWO_HAND_STARTER_BASES: frozenset[str] = frozenset({
    "Massive Greathammer",
    "Balanced Longsword",
    "Primordial Blade",
    "Gemini Bow",
    "Elegant Crossbow",
    "Dreaming Quarterstaff",
    "Maji Talisman",
    "Chiming Staff",
    "Mechanised Trap",
})

_SLOT_ICON_MAP: dict[str, str] = {
    "Weapon 1": "/api/pob-assets/icon_weapon.png",
    "Weapon 2": "/api/pob-assets/icon_shield.png",
    "Helmet": "/api/pob-assets/icon_helmet.png",
    "Body Armour": "/api/pob-assets/icon_body_armour.png",
    "Gloves": "/api/pob-assets/icon_gloves.png",
    "Boots": "/api/pob-assets/icon_boots.png",
    "Amulet": "/api/pob-assets/icon_amulet.png",
    "Ring 1": "/api/pob-assets/icon_ring_left.png",
    "Ring 2": "/api/pob-assets/icon_ring_right.png",
    "Belt": "/api/pob-assets/icon_belt.png",
}

_SLOT_SOCKET_MAP: dict[str, int] = {
    "Weapon 1": 2,
    "Weapon 2": 1,
    "Helmet": 1,
    "Body Armour": 2,
    "Gloves": 1,
    "Boots": 1,
    "Amulet": 0,
    "Ring 1": 0,
    "Ring 2": 0,
    "Belt": 0,
}

_BASE_WEAPON_MAP: dict[str, str] = {
    "bow": "Shortbow",
    "one hand mace": "Wooden Club",
    "two hand mace": "Felled Greatclub",
    "crossbow": "Makeshift Crossbow",
    "quarterstaff": "Wrapped Quarterstaff",
    "spear": "Ironhead Spear",
    "sword": "Broadsword",
    "wand": "Withered Wand",
    "staff": "Ashen Staff",
    "axe": "Rusted Axe",
    "dagger": "Rusted Dagger",
    "claw": "Plain Claw",
    "talisman": "Changeling Talisman",
    "trap": "Heavy Trap",
}

_SYNERGY_KEYWORDS: list[tuple[str, float]] = [
    ("more damage", 3.0),
    ("more spell", 2.5),
    ("more attack", 2.5),
    ("more physical", 2.0),
    ("more elemental", 2.0),
    ("more fire", 2.0),
    ("more cold", 2.0),
    ("more lightning", 2.0),
    ("more chaos", 2.0),
    ("area", 2.0),
    ("projectile", 2.0),
    ("cast speed", 2.5),
    ("attack speed", 2.5),
    ("crit", 2.0),
    ("critical", 2.0),
    ("level", 1.5),
    ("fire", 1.0),
    ("cold", 1.0),
    ("lightning", 1.0),
    ("chaos", 1.0),
    ("ignite", 1.5),
    ("shock", 1.5),
    ("chill", 1.5),
    ("freeze", 1.5),
    ("channelling", 2.0),
    ("exposure", 2.0),
    ("penetration", 2.0),
    ("support", 1.0),
    ("gem", 0.5),
    ("mana", 0.5),
    ("life", 1.0),
    ("energy shield", 1.0),
    ("damage over time", 1.5),
    ("burning", 1.5),
    ("bleeding", 1.5),
    ("poison", 1.5),
    ("warcry", 1.0),
    ("minion", 1.0),
    ("trap", 1.0),
    ("mine", 1.0),
    ("brand", 1.0),
]

_META_TOKENS = {"AND", "OR", "NOT"}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _escape_attr(val: str) -> str:
    """XML-escape an attribute value using quoteattr (adds surrounding quotes)."""
    return saxutils.quoteattr(str(val))


def _build_attr(name: str, value: str) -> str:
    return f'{name}={_escape_attr(value)}'


def _build_attrs(pairs: list[tuple[str, str]]) -> str:
    return " ".join(f'{k}={_escape_attr(v)}' for k, v in pairs)


def _try_trade_url(league: str, slot: str, target_mods: list[dict[str, Any]],
                     trade_stats: dict[str, str] | None = None,
                     base_type: str | None = None) -> str:
    """Attempt to build a trade URL, falling back to a plain search link."""
    if trade_stats and target_mods:
        try:
            result = _build_trade_url(
                league=league,
                slot=slot,
                target_mods=target_mods,
                trade_stats=trade_stats,
                base_type=base_type,
            )
            if isinstance(result, dict) and result.get("url"):
                return str(result["url"])
        except Exception:
            pass
    encoded_league = urllib.parse.quote(league or "Standard", safe="")
    return f"https://www.pathofexile.com/trade2/search/poe2/{encoded_league}"


# ---------------------------------------------------------------------------
# encode_pob2_code
# ---------------------------------------------------------------------------

def encode_pob2_code(xml: str) -> str:
    """Encode a PoB2 XML string into a compact base64+zlib export code."""
    compressed = zlib.compress(xml.encode("utf-8"))
    return base64.urlsafe_b64encode(compressed).decode("ascii")


# ---------------------------------------------------------------------------
# _resolve_class_ids
# ---------------------------------------------------------------------------

def _resolve_class_ids(
    class_name: str,
    ascendancy: str,
    tree_data: dict[str, Any],
) -> tuple[int, str, int, str]:
    """Look up 1-based classId, PoB2 integerId, ascendClassId, and ascendancy internalId."""
    classes: list[dict[str, Any]] = tree_data.get("classes") or []
    class_id = 0
    class_internal_id = ""
    ascend_id = 0
    asc_internal_id = ""

    for idx, cls in enumerate(classes, start=1):
        cls_name = (cls.get("name") or "").strip()
        if cls_name.lower() == class_name.strip().lower():
            class_id = idx
            class_internal_id = str(cls.get("integerId") or class_id)
            ascendancies: list[dict[str, Any]] = cls.get("ascendancies") or []
            for a_idx, asc in enumerate(ascendancies, start=1):
                asc_name = (asc.get("name") or "").strip()
                if asc_name.lower() == ascendancy.strip().lower():
                    ascend_id = a_idx
                    asc_internal_id = str(asc.get("internalId") or f"{cls_name}{ascend_id}")
                    break
            break

    if ascend_id and not asc_internal_id:
        asc_internal_id = f"{class_name}{ascend_id}"
    if not class_internal_id and class_id:
        class_internal_id = str(class_id)

    return (class_id, class_internal_id, ascend_id, asc_internal_id)


# ---------------------------------------------------------------------------
# build_pob2_xml
# ---------------------------------------------------------------------------

def _lookup_rune_stats(
    runes_data: list[dict[str, Any]] | None,
    rune_name: str,
    slot_keys: tuple[str, ...],
) -> list[str]:
    """Return exact verbatim stats for a rune/soul core from compiled runes.json."""
    target_l = rune_name.strip().lower()
    if runes_data:
        for sk in slot_keys:
            for r in runes_data:
                if (
                    str(r.get("name") or "").strip().lower() == target_l
                    and str(r.get("slot") or "").strip().lower() == sk
                ):
                    st = [str(x) for x in (r.get("stats") or []) if str(x).strip()]
                    if st:
                        return st
    _VERBATIM_FALLBACK: dict[tuple[str, str], list[str]] = {
        ("perfect desert rune", "wand"): ["Gain 18% of Damage as Extra Fire Damage"],
        ("perfect glacial rune", "wand"): ["Gain 18% of Damage as Extra Cold Damage"],
        ("perfect storm rune", "wand"): ["Gain 18% of Damage as Extra Lightning Damage"],
        ("perfect iron rune", "wand"): ["60% increased Spell Damage"],
        ("greater desert rune", "wand"): ["Gain 16% of Damage as Extra Fire Damage"],
        ("greater glacial rune", "wand"): ["Gain 16% of Damage as Extra Cold Damage"],
        ("greater storm rune", "wand"): ["Gain 16% of Damage as Extra Lightning Damage"],
        ("greater iron rune", "wand"): ["50% increased Spell Damage"],
        ("desert rune", "wand"): ["Gain 14% of Damage as Extra Fire Damage"],
        ("glacial rune", "wand"): ["Gain 14% of Damage as Extra Cold Damage"],
        ("storm rune", "wand"): ["Gain 14% of Damage as Extra Lightning Damage"],
        ("iron rune", "wand"): ["40% increased Spell Damage"],
        ("lesser iron rune", "wand"): ["25% increased Spell Damage"],
        ("perfect iron rune", "weapon"): ["20% increased Physical Damage"],
        ("greater iron rune", "weapon"): ["18% increased Physical Damage"],
        ("iron rune", "weapon"): ["16% increased Physical Damage"],
        ("lesser iron rune", "weapon"): ["14% increased Physical Damage"],
        ("perfect iron rune", "armour"): ["20% increased Armour, Evasion and Energy Shield"],
        ("greater iron rune", "armour"): ["18% increased Armour, Evasion and Energy Shield"],
        ("iron rune", "armour"): ["16% increased Armour, Evasion and Energy Shield"],
        ("lesser iron rune", "armour"): ["14% increased Armour, Evasion and Energy Shield"],
        ("soul core of tacati", "armour"): ["+13% to Chaos Resistance"],
        ("soul core of citaqualotl", "armour"): ["+6% to all Elemental Resistances"],
        ("atmohua's soul core of retreat", "focus"): ["30% increased Energy Shield from Equipped Body Armour"],
        ("owl idol", "focus"): ["12% increased Cooldown Recovery Rate"],
        ("ancient rune of the horde", "sceptre"): ["Minions have 8% increased Attack and Cast Speed"],
        ("soul core of ticaba", "shield"): ["Hits against you have 50% reduced Critical Damage Bonus"],
    }
    for sk in slot_keys:
        if (target_l, sk) in _VERBATIM_FALLBACK:
            return list(_VERBATIM_FALLBACK[(target_l, sk)])
    return []


def _pick_slot_runes(
    kind: str,
    count: int,
    target_level: int,
    primary_ele: str,
    runes_data: list[dict[str, Any]] | None,
) -> list[tuple[str, list[str]]]:
    """Select authentic PoE 2 runes/soul cores filling all `count` sockets on an item."""
    if count <= 0:
        return []
    if target_level >= 50:
        tier = "Perfect "
    elif target_level >= 30:
        tier = "Greater "
    elif target_level >= 15:
        tier = ""
    else:
        tier = "Lesser "

    if kind == "wand":
        ele_map = {"fire": "Desert Rune", "cold": "Glacial Rune", "lightning": "Storm Rune"}
        rname = f"{tier}{ele_map[primary_ele]}" if primary_ele in ele_map else f"{tier}Iron Rune"
        slot_keys = ("wand", "staff")
    elif kind == "sceptre":
        rname = "Ancient Rune of the Horde" if target_level >= 30 else f"{tier}Iron Rune"
        slot_keys = ("sceptre", "wand", "weapon")
    elif kind == "attack_weapon":
        rname = f"{tier}Iron Rune"
        slot_keys = ("weapon",)
    elif kind == "focus":
        rname = "Atmohua's Soul Core of Retreat" if target_level >= 50 else "Owl Idol"
        slot_keys = ("focus",)
    elif kind == "shield":
        rname = "Soul Core of Ticaba"
        slot_keys = ("shield", "tower shield", "buckler", "armour")
    elif kind == "body_armour":
        rname = "Soul Core of Tacati"
        slot_keys = ("armour",)
    else:
        rname = f"{tier}Iron Rune"
        slot_keys = ("armour",)

    stats = _lookup_rune_stats(runes_data, rname, slot_keys)
    if not stats:
        return []
    return [(rname, stats) for _ in range(count)]


def _build_starter_gear_xml(
    class_name: str,
    main_skill_entry: dict[str, Any],
    dna: dict[str, Any] | None = None,
    anoint_name: str | None = None,
    target_level: int = 80,
    runes_data: list[dict[str, Any]] | None = None,
) -> tuple[list[str], list[str]]:
    """Build realistic DNA-tailored Lv 78-80 rare starter items across all 9-10 slots."""
    dna_d = dna if isinstance(dna, dict) else {}
    weapon_reqs = main_skill_entry.get("weapon_requirements") or []
    tags_l = {str(t).lower() for t in (main_skill_entry.get("tags") or [])}
    skill_types_l = {str(t).lower() for t in (main_skill_entry.get("skill_types") or [])}
    delivery = str(dna_d.get("delivery") or "").lower()
    if not delivery:
        if "minion" in tags_l:
            delivery = "minion"
        elif ("spell" in tags_l) or ("spell" in skill_types_l) or (str(main_skill_entry.get("gem_type") or "").lower() == "spell"):
            delivery = "spell"
        else:
            delivery = "attack"
    is_spell = delivery == "spell"
    is_minion = delivery == "minion"

    damage_types = [str(d).lower() for d in (dna_d.get("damage_types") or [])]
    primary_ele = next((d for d in damage_types if d in ("fire", "cold", "lightning", "chaos")), "")
    def_arch = str(dna_d.get("defense_archetype") or "").lower()
    cls_l = (class_name or "").lower()
    if not def_arch:
        if cls_l in ("sorceress", "witch"):
            def_arch = "es_ci"
        elif cls_l in ("ranger", "monk", "huntress", "shadow"):
            def_arch = "life_evasion"
        else:
            def_arch = "life_armour"
    is_es = "es" in def_arch
    is_ev = "evasion" in def_arch and not is_es

    reqs_low = " ".join(str(r) for r in weapon_reqs).lower()
    reqs_list_l = [str(r).strip().lower() for r in weapon_reqs]
    is_bow = "bow" in reqs_low and "crossbow" not in reqs_low
    is_spear = "spear" in reqs_low
    skill_name_low = str(main_skill_entry.get("name") or "").lower()
    is_trap = ("trap" in tags_l or "trap" in skill_name_low) and not weapon_reqs
    is_buckler_targe = any(r in ("buckler", "targe") for r in reqs_list_l)
    is_shield_skill = any("shield" in r or r in ("buckler", "targe") for r in reqs_list_l)
    is_dual_sword = (
        any("dual swords" in r for r in reqs_list_l)
        and not any("two hand sword" in r for r in reqs_list_l)
    )
    is_dual_dagger_claw = any(
        k in reqs_low for k in ("dagger", "claw")
    ) and not is_shield_skill
    is_unarmed_only = bool(weapon_reqs) and all(
        "unarmed" in str(r).lower() for r in weapon_reqs
    )
    # Prefer Two Hand Sword when both Dual Swords & Two Hand Sword are allowed (e.g. Cyclone)
    preferred_req = ""
    if is_trap:
        preferred_req = "trap"
    elif any("two hand sword" in str(r).lower() for r in weapon_reqs):
        preferred_req = "two hand sword"
    elif weapon_reqs:
        preferred_req = str(weapon_reqs[0]).lower()
    is_two_handed = is_trap or any(
        k in (preferred_req or reqs_low)
        for k in ("two hand", "quarterstaff", "crossbow", "staff", "greatclub", "talisman", "trap")
    )

    items_parts: list[str] = []
    item_set_slots: list[str] = []
    item_id = 1
    chosen_w1_base = ""

    def _add_slot(slot_name: str, raw_item: str) -> None:
        nonlocal item_id
        items_parts.append(f'<Item id="{item_id}">{saxutils.escape(raw_item)}</Item>')
        item_set_slots.append(f'<Slot itemId="{item_id}" name="{saxutils.escape(slot_name)}"/>')
        item_id += 1

    def _rare(
        name: str,
        base: str,
        lines: list[str],
        sockets: str = "",
        implicits: list[str] | None = None,
        runes: list[tuple[str, list[str]]] | None = None,
    ) -> str:
        imps = implicits or []
        parts = [f"Rarity: RARE", name, base, "Item Level: 78", "Quality: 20"]
        if sockets:
            parts.append(f"Sockets: {sockets}")
        rune_mod_lines: list[str] = []
        if runes:
            for r_name, r_stats in runes:
                parts.append(f"Rune: {r_name}")
                for rs in r_stats:
                    rune_mod_lines.append(f"{{rune}}{rs}")
        parts.append(f"Implicits: {len(imps)}")
        parts.extend(imps)
        parts.extend(rune_mod_lines)
        parts.extend(lines)
        return "\n".join(parts) + "\n"

    # Weapon 1
    if is_unarmed_only:
        item_set_slots.append('<Slot itemId="0" name="Weapon 1"/>')
    elif is_spell:
        chosen_w1_base = "Dueling Wand"
        lvl_line = (
            f"+3 to Level of all {primary_ele.title()} Spell Skills"
            if primary_ele in ("fire", "cold", "lightning", "chaos")
            else "+3 to Level of all Spell Skills"
        )
        _add_slot("Weapon 1", _rare(
            "Starter Spellwand",
            chosen_w1_base,
            [lvl_line, "75% increased Spell Damage", "18% increased Cast Speed", "+24 to Intelligence"],
            sockets="S",
            runes=_pick_slot_runes("wand", 1, target_level, primary_ele, runes_data),
        ))
    elif is_minion:
        chosen_w1_base = "Rattling Sceptre"
        _add_slot("Weapon 1", _rare(
            "Starter Minion Sceptre",
            chosen_w1_base,
            ["+3 to Level of all Minion Skills", "55% increased Spirit", "Allies in your Presence deal 45% increased Damage"],
            sockets="S",
            runes=_pick_slot_runes("sceptre", 1, target_level, primary_ele, runes_data),
        ))
    else:
        base_name = _STARTER_RARE_WEAPON_MAP.get(preferred_req, "Gemini Bow" if is_bow else "Massive Greathammer")
        if base_name == "Warbow":
            base_name = "Gemini Bow"
        chosen_w1_base = base_name
        is_two_handed = is_two_handed or (chosen_w1_base in _TWO_HAND_STARTER_BASES)
        w1_sock_n = 1 if (is_dual_dagger_claw or is_dual_sword or is_shield_skill or is_spear) else 2
        w1_sockets = " ".join(["S"] * w1_sock_n)
        _add_slot("Weapon 1", _rare(
            "Starter Blueprint",
            base_name,
            ["135% increased Physical Damage", "Adds 42 to 78 Physical Damage", "18% increased Attack Speed", "+2.5% to Critical Hit Chance"],
            sockets=w1_sockets,
            runes=_pick_slot_runes("attack_weapon", w1_sock_n, target_level, primary_ele, runes_data),
        ))

    # Re-confirm 2H status from chosen base so a 2H weapon NEVER receives a Shield/Off-hand.
    if chosen_w1_base in _TWO_HAND_STARTER_BASES and not is_bow:
        is_two_handed = True

    # Weapon 2
    if is_unarmed_only:
        item_set_slots.append('<Slot itemId="0" name="Weapon 2"/>')
    elif is_spell:
        _add_slot("Weapon 2", _rare(
            "Starter Focus",
            "Tasalian Focus",
            ["+2 to Level of all Spell Skills", "55% increased Spell Damage", "14% increased Cast Speed", "+75 to maximum Energy Shield", "65% increased Energy Shield", "+24% to Fire Resistance"],
            sockets="S",
            runes=_pick_slot_runes("focus", 1, target_level, primary_ele, runes_data),
        ))
    elif is_minion:
        _add_slot("Weapon 2", _rare(
            "Starter Focus",
            "Antler Focus",
            ["+75 to maximum Energy Shield", "65% increased Energy Shield", "+30 to Spirit", "+24% to Fire Resistance", "+24% to Cold Resistance"],
            sockets="S",
            runes=_pick_slot_runes("focus", 1, target_level, primary_ele, runes_data),
        ))
    elif is_bow:
        _add_slot("Weapon 2", _rare(
            "Starter Quiver",
            "Visceral Quiver",
            ["Adds 18 to 34 Physical Damage to Attacks", "14% increased Attack Speed", "+2 to Level of all Projectile Skills", "+25 to Dexterity", "+28% to Cold Resistance"],
        ))
    elif is_two_handed:
        item_set_slots.append('<Slot itemId="0" name="Weapon 2"/>')
    elif is_dual_dagger_claw or is_dual_sword:
        off_base = chosen_w1_base or "Crescent Dagger"
        _add_slot("Weapon 2", _rare(
            "Starter Offhand Blade",
            off_base,
            ["135% increased Physical Damage", "Adds 36 to 68 Physical Damage", "16% increased Attack Speed", "+2.0% to Critical Hit Chance"],
            sockets="S",
            runes=_pick_slot_runes("attack_weapon", 1, target_level, primary_ele, runes_data),
        ))
    elif is_buckler_targe or (is_spear and is_ev):
        _add_slot("Weapon 2", _rare(
            "Starter Buckler",
            "Desert Buckler",
            ["+75 to maximum Life", "65% increased Evasion Rating", "+22% to all Elemental Resistances", "+25 to Dexterity"],
            sockets="S",
            runes=_pick_slot_runes("shield", 1, target_level, primary_ele, runes_data),
        ))
    else:
        _add_slot("Weapon 2", _rare(
            "Starter Shield",
            "Tawhoan Tower Shield",
            ["+75 to maximum Life", "65% increased Armour", "+22% to all Elemental Resistances", "+25 to Strength"],
            sockets="S",
            runes=_pick_slot_runes("shield", 1, target_level, primary_ele, runes_data),
        ))

    # Armour pieces tailored to defense archetype
    def _def_lines() -> list[str]:
        if is_es:
            return ["+65 to maximum Energy Shield", "75% increased Energy Shield"]
        if is_ev:
            return ["+75 to maximum Life", "75% increased Evasion Rating"]
        return ["+80 to maximum Life", "75% increased Armour"]

    helm_base = "Ancestral Tiara" if is_es else ("Hunter Hood" if is_ev else "Elite Greathelm")
    body_base = "Vile Robe" if is_es else ("Sleek Jacket" if is_ev else "Soldier Cuirass")
    glove_base = "Opulent Gloves" if is_es else ("Sirenscale Gloves" if is_ev else "Moulded Mitts")
    boot_base = "Sekhema Sandals" if is_es else ("Lizardscale Boots" if is_ev else "Tasalian Greaves")

    _add_slot("Helmet", _rare(
        "Starter Crown",
        helm_base,
        _def_lines() + ["+34% to Cold Resistance", "+24 to Intelligence" if is_spell else "+24 to Strength"],
        sockets="S",
        runes=_pick_slot_runes("armour", 1, target_level, primary_ele, runes_data),
    ))
    body_def = (
        ["+95 to maximum Energy Shield", "85% increased Energy Shield"]
        if is_es
        else (["+95 to maximum Life", "85% increased Evasion Rating"] if is_ev else ["+105 to maximum Life", "85% increased Armour"])
    )
    _add_slot("Body Armour", _rare(
        "Starter Vestment",
        body_base,
        body_def + ["+36% to Fire Resistance", "+34% to Cold Resistance"],
        sockets="S S",
        runes=_pick_slot_runes("body_armour", 2, target_level, primary_ele, runes_data),
    ))
    _add_slot("Gloves", _rare(
        "Starter Grips",
        glove_base,
        _def_lines() + [
            "14% increased Cast Speed" if is_spell else "14% increased Attack Speed",
            "+34% to Lightning Resistance",
            "+20 to Dexterity",
        ],
        sockets="S",
        runes=_pick_slot_runes("armour", 1, target_level, primary_ele, runes_data),
    ))
    _add_slot("Boots", _rare(
        "Starter Stride",
        boot_base,
        ["25% increased Movement Speed"] + _def_lines() + ["+32% to Fire Resistance", "+30% to Lightning Resistance"],
        sockets="S",
        runes=_pick_slot_runes("armour", 1, target_level, primary_ele, runes_data),
    ))

    # Jewelry (caps elemental resistances ~75% and provides attributes/spirit)
    amulet_implicits = [f"{{enchant}}Allocates {anoint_name}"] if anoint_name else []
    amulet_lvl = "+2 to Level of all Spell Skills" if is_spell else ("+2 to Level of all Minion Skills" if is_minion else "+2 to Level of all Attack Skills")
    _add_slot("Amulet", _rare(
        "Starter Talisman",
        "Stellar Amulet",
        [
            amulet_lvl,
            "+45 to maximum Energy Shield" if is_es else "+65 to maximum Life",
            "+16% to all Elemental Resistances",
            "+30 to Spirit",
            "+20 to all Attributes",
        ],
        implicits=amulet_implicits,
    ))
    _add_slot("Ring 1", _rare(
        "Starter Band",
        "Prismatic Ring",
        [
            "28% increased Spell Damage" if is_spell else "24% increased Elemental Damage with Attacks",
            "12% increased Cast Speed" if is_spell else "10% increased Attack Speed",
            "+35 to maximum Energy Shield" if is_es else "+55 to maximum Life",
            "+30% to Fire Resistance",
            "+22 to Strength",
        ],
        implicits=["+8% to all Elemental Resistances"],
    ))
    _add_slot("Ring 2", _rare(
        "Starter Loop",
        "Sapphire Ring",
        [
            "26% increased Spell Damage" if is_spell else "24% increased Elemental Damage with Attacks",
            "+35 to maximum Energy Shield" if is_es else "+55 to maximum Life",
            "+30% to Lightning Resistance",
            "+24% to Chaos Resistance",
            "+22 to Dexterity",
        ],
        implicits=["+24% to Cold Resistance"],
    ))
    _add_slot("Belt", _rare(
        "Starter Sash",
        "Heavy Belt",
        [
            "+45 to maximum Energy Shield" if is_es else "+70 to maximum Life",
            "+30% to Cold Resistance",
            "+28% to Lightning Resistance",
            "+24% to Fire Resistance",
            "+25 to Strength",
        ],
        implicits=["+25 to Strength"],
    ))
    return items_parts, item_set_slots


def build_pob2_xml(
    class_name: str,
    ascendancy: str,
    level: int,
    main_skill_entry: dict[str, Any],
    support_entries: list[dict[str, Any]],
    secondary_entries: list[dict[str, Any]],
    route: dict[str, Any],
    tree_data: dict[str, Any],
    include_starter_weapon: bool = True,
    dna: dict[str, Any] | None = None,
    anoint_name: str | None = None,
    secondary_support_map: dict[str, list[dict[str, Any]]] | None = None,
    runes_data: list[dict[str, Any]] | None = None,
) -> str:
    """Produce a valid PoB2 XML string compatible with pob_parser and headless PoB2."""
    class_id, class_internal_id, ascend_id, asc_internal_id = _resolve_class_ids(
        class_name, ascendancy, tree_data
    )

    # --- Build element ---
    build_attrs = _build_attrs([
        ("ascendClassName", ascendancy or ""),
        ("characterLevelAutoMode", "false"),
        ("className", class_name or ""),
        ("level", str(level)),
        ("mainSocketGroup", "1"),
        ("targetVersion", "0_1"),
        ("viewMode", "TREE"),
    ])

    # --- Calcs ---
    calcs_xml = (
        '<Calcs>'
        '<Input name="misc_buffMode" string="EFFECTIVE"/>'
        '<Input name="skill_number" number="1"/>'
        '</Calcs>'
    )

    # --- Config ---
    config_xml = (
        '<Config activeConfigSet="1">'
        '<ConfigSet id="1" title="Default"/>'
        '</Config>'
    )

    # --- Items ---
    items_parts: list[str] = []
    item_set_slots: list[str] = []

    if include_starter_weapon:
        items_parts, item_set_slots = _build_starter_gear_xml(
            class_name=class_name,
            main_skill_entry=main_skill_entry,
            dna=dna,
            anoint_name=anoint_name,
            target_level=level,
            runes_data=runes_data,
        )
    else:
        for slot_name in (
            "Weapon 1", "Weapon 2", "Helmet", "Body Armour",
            "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt",
        ):
            item_set_slots.append(f'<Slot itemId="0" name="{saxutils.escape(slot_name)}"/>')

    items_attrs = _build_attrs([
        ("activeItemSet", "1"),
        ("showStatDifferences", "false"),
        ("weaponSet", "1"),
    ])
    item_set_attrs = _build_attrs([
        ("id", "1"),
        ("title", "Default"),
        ("weaponSet", "1"),
    ])
    items_xml = (
        f'<Items {items_attrs}>'
        f'<ItemSet {item_set_attrs}>'
        + "".join(item_set_slots) +
        '</ItemSet>'
        + "".join(items_parts) +
        '</Items>'
    )

    # --- Skills ---
    skills_parts: list[str] = []

    # Main socket group (group 1)
    main_gem_attrs = _build_attrs([
        ("gemId", str(main_skill_entry.get("game_id") or main_skill_entry.get("gem_id") or "")),
        ("variantId", str(main_skill_entry.get("variant_id", ""))),
        ("skillId", str(main_skill_entry.get("granted_effect_id", ""))),
        ("nameSpec", str(main_skill_entry.get("name", ""))),
        ("level", "20"),
        ("quality", "20"),
        ("enabled", "true"),
        ("enableGlobal1", "true"),
        ("enableGlobal2", "true"),
        ("count", "1"),
        ("corrupted", "false"),
        ("statSetIndex", "nil"),
        ("statSetIndexCalcs", "nil"),
    ])
    main_gem_xml = f'<Gem {main_gem_attrs}/>'

    support_gem_xmls: list[str] = []
    for supp in support_entries:
        supp_attrs = _build_attrs([
            ("gemId", str(supp.get("game_id") or supp.get("gem_id") or "")),
            ("variantId", str(supp.get("variant_id", ""))),
            ("skillId", str(supp.get("granted_effect_id", ""))),
            ("nameSpec", str(supp.get("name", ""))),
            ("level", "1"),
            ("quality", "0"),
            ("enabled", "true"),
            ("enableGlobal1", "true"),
            ("enableGlobal2", "true"),
            ("count", "1"),
            ("corrupted", "false"),
            ("statSetIndex", "nil"),
            ("statSetIndexCalcs", "nil"),
        ])
        support_gem_xmls.append(f'<Gem {supp_attrs}/>')

    main_skill_xml = (
        '<Skill enabled="true" includeInFullDPS="true" label="" '
        'mainActiveSkill="1" mainActiveSkillCalcs="1" set1="true" set2="true" set3="true">'
        + main_gem_xml
        + "".join(support_gem_xmls)
        + '</Skill>'
    )
    skills_parts.append(main_skill_xml)

    # Secondary skill groups (include utility supports when provided)
    sec_sup_map = secondary_support_map or {}
    for sec_entry in secondary_entries:
        sec_name_str = str(sec_entry.get("name", ""))
        sec_gem_attrs = _build_attrs([
            ("gemId", str(sec_entry.get("game_id") or sec_entry.get("gem_id") or "")),
            ("variantId", str(sec_entry.get("variant_id", ""))),
            ("skillId", str(sec_entry.get("granted_effect_id", ""))),
            ("nameSpec", sec_name_str),
            ("level", "20"),
            ("quality", "0"),
            ("enabled", "true"),
            ("enableGlobal1", "true"),
            ("enableGlobal2", "true"),
            ("count", "1"),
            ("corrupted", "false"),
            ("statSetIndex", "nil"),
            ("statSetIndexCalcs", "nil"),
        ])
        sec_sup_xmls: list[str] = []
        for ssup in sec_sup_map.get(sec_name_str.strip().lower()) or []:
            ssup_attrs = _build_attrs([
                ("gemId", str(ssup.get("game_id") or ssup.get("gem_id") or "")),
                ("variantId", str(ssup.get("variant_id", ""))),
                ("skillId", str(ssup.get("granted_effect_id", ""))),
                ("nameSpec", str(ssup.get("name", ""))),
                ("level", "1"),
                ("quality", "0"),
                ("enabled", "true"),
                ("enableGlobal1", "true"),
                ("enableGlobal2", "true"),
                ("count", "1"),
                ("corrupted", "false"),
                ("statSetIndex", "nil"),
                ("statSetIndexCalcs", "nil"),
            ])
            sec_sup_xmls.append(f'<Gem {ssup_attrs}/>')
        sec_xml = (
            '<Skill enabled="true" includeInFullDPS="false" label="" '
            'mainActiveSkill="1" mainActiveSkillCalcs="1" set1="true" set2="true" set3="true">'
            f'<Gem {sec_gem_attrs}/>'
            + "".join(sec_sup_xmls) +
            '</Skill>'
        )
        skills_parts.append(sec_xml)

    skills_attrs = _build_attrs([
        ("activeSkillSet", "1"),
        ("defaultGemLevel", "normalMaximum"),
        ("defaultGemQuality", "0"),
        ("showLegacyGems", "false"),
        ("showSupportGemTypes", "ALL"),
    ])
    skills_xml = (
        f'<Skills {skills_attrs}>'
        f'<SkillSet id="1">'
        + "".join(skills_parts) +
        '</SkillSet>'
        '</Skills>'
    )

    # --- Tree ---
    allocated = route.get("allocated_nodes") or []
    ascendancy_nodes = route.get("ascendancy_nodes") or []
    all_nodes_set = set(allocated) | set(ascendancy_nodes)
    all_nodes_sorted = sorted(all_nodes_set)
    nodes_str = ",".join(str(n) for n in all_nodes_sorted)

    attr_overrides = route.get("attribute_overrides") or {}
    str_nodes = ",".join(str(n) for n in (attr_overrides.get("str") or []))
    dex_nodes = ",".join(str(n) for n in (attr_overrides.get("dex") or []))
    int_nodes = ",".join(str(n) for n in (attr_overrides.get("int") or []))

    tree_version = str(
        tree_data.get("version") or tree_data.get("tree_version") or route.get("tree_version") or "1_0"
    )

    spec_attrs = _build_attrs([
        ("ascendClassId", str(ascend_id)),
        ("ascendancyInternalId", asc_internal_id),
        ("classId", str(class_id)),
        ("classInternalId", class_internal_id or (class_name or "")),
        ("masteryEffects", ""),
        ("nodes", nodes_str),
        ("treeVersion", tree_version),
    ])

    overrides_xml = (
        f'<Overrides>'
        f'<AttributeOverride dexNodes="{saxutils.escape(dex_nodes)}" '
        f'intNodes="{saxutils.escape(int_nodes)}" '
        f'strNodes="{saxutils.escape(str_nodes)}"/>'
        f'</Overrides>'
    )

    tree_xml = (
        f'<Tree activeSpec="1">'
        f'<Spec {spec_attrs}>'
        f'{overrides_xml}'
        f'</Spec>'
        f'</Tree>'
    )

    # --- Assemble full XML ---
    xml_str = (
        '<PathOfBuilding2>'
        f'<Build {build_attrs}/>'
        f'{calcs_xml}'
        f'{config_xml}'
        f'{items_xml}'
        f'{skills_xml}'
        f'{tree_xml}'
        '</PathOfBuilding2>'
    )
    return xml_str


# ---------------------------------------------------------------------------
# select_best_supports
# ---------------------------------------------------------------------------

def _compute_synergy_score(
    support: dict[str, Any],
    dna: dict[str, Any],
) -> float:
    """Score a support gem against the build DNA using keyword matching."""
    score = 0.0
    desc = (support.get("description") or "").lower()
    name = (support.get("name") or "").lower()
    text = f"{name} {desc}"

    # Check exclude_skill_types
    exclude_types = set(support.get("exclude_skill_types") or [])
    main_types = set(dna.get("skill_types") or [])
    if exclude_types and exclude_types.intersection(main_types):
        return -999.0

    # Check require_skill_types
    require_types = set(support.get("require_skill_types") or [])
    if require_types:
        real_requires = require_types - _META_TOKENS
        if real_requires and not real_requires.intersection(main_types):
            return -999.0

    # Keyword synergy scoring
    for keyword, weight in _SYNERGY_KEYWORDS:
        if keyword in text:
            score += weight

    # Boost based on DNA mechanics alignment
    mechanics = set(dna.get("mechanics") or [])
    damage_types = set(dna.get("damage_types") or [])
    delivery = dna.get("delivery") or ""

    if "channelling" in mechanics and "channelling" in text:
        score += 3.0
    if "projectile" in mechanics and "projectile" in text:
        score += 2.0
    if "area" in mechanics and "area" in text:
        score += 2.0

    for dt in damage_types:
        if dt in text:
            score += 1.5

    if delivery and delivery.lower() in text:
        score += 1.0

    # Tier bonus
    tier = _safe_int(support.get("tier"), 0)
    if tier > 0:
        score += tier * 0.5

    # Description richness bonus
    if desc:
        score += 0.5

    return score


def _is_disallowed_default_support(
    supp: dict[str, Any],
    defense_archetype: str = "",
    is_poison: bool = False,
) -> bool:
    """Reject solo-only conditionals (e.g. Uhtred's Exodus), lineage boss gems, ES life-sacrifice traps, and Brutality on Poison."""
    name_l = str(supp.get("name") or "").strip().lower()
    desc_l = str(supp.get("description") or "").lower()
    tags_l = {str(t).lower() for t in (supp.get("tags") or [])}

    # Solo-only supports shut off completely inside a real 6-link!
    if "uhtred's exodus" in name_l or "no other support" in desc_l or "only support" in desc_l:
        return True
    # Lineage supports are Pinnacle Boss unique drops — keep out of default starter 6-link
    if "lineage" in tags_l:
        return True
    # Life-sacrifice trap kills ES/CI builds
    if "es" in (defense_archetype or "").lower() and (
        "extraction" == name_l or "sacrifice a portion of your life" in desc_l
    ):
        return True
    # Brutality blocks all Chaos/Elemental damage — destroys Poison builds!
    if is_poison and ("brutality" in name_l or "deal no elemental or chaos" in desc_l):
        return True
    return False


def select_best_supports(
    main_skill_entry: dict[str, Any],
    dna_result: dict[str, Any],
    catalog: dict[str, Any],
    engine: Any = None,
    base_xml_builder: Callable[[list[dict[str, Any]]], str] | None = None,
    top_n: int = 5,
) -> list[dict[str, Any]]:
    """Select the best non-conflicting support gems for a real PoB2 6-link."""
    supports: list[dict[str, Any]] = catalog.get("supports") or []
    main_types = set(main_skill_entry.get("skill_types") or [])
    dna = dna_result.get("dna") or dna_result if isinstance(dna_result, dict) else {}
    def_arch = str(dna.get("defense_archetype") or "")
    main_desc_l = str(main_skill_entry.get("description") or "").lower()
    mechs_l = {str(m).lower() for m in (dna.get("mechanics") or [])}
    is_poison = ("poison" in mechs_l) or ("poison" in main_desc_l)
    dna_with_types = {**dna, "skill_types": list(main_types)}

    # Filter and score
    candidates: list[dict[str, Any]] = []
    seen_families: dict[str, dict[str, Any]] = {}

    for supp in supports:
        if _is_disallowed_default_support(supp, def_arch, is_poison=is_poison):
            continue
        # Check exclude_skill_types
        exclude_types = set(supp.get("exclude_skill_types") or [])
        if exclude_types and exclude_types.intersection(main_types):
            continue

        # Check require_skill_types
        require_types = set(supp.get("require_skill_types") or [])
        real_requires = require_types - _META_TOKENS
        if real_requires and not real_requires.intersection(main_types):
            continue

        # Compute synergy score
        synergy = _compute_synergy_score(supp, dna_with_types)
        if synergy <= -999.0:
            continue

        # Deduplicate by gem_family
        family = supp.get("gem_family") or []
        if isinstance(family, list) and family:
            family_key = str(family[0]).lower()
        else:
            family_key = (supp.get("name") or "").lower()

        existing = seen_families.get(family_key)
        if existing is None:
            seen_families[family_key] = supp
        else:
            # Prefer higher tier or non-empty description
            existing_tier = _safe_int(existing.get("tier"), 0)
            new_tier = _safe_int(supp.get("tier"), 0)
            if new_tier > existing_tier:
                seen_families[family_key] = supp
            elif new_tier == existing_tier and not existing.get("description") and supp.get("description"):
                seen_families[family_key] = supp

    candidates = list(seen_families.values())

    # Score all candidates
    scored: list[tuple[float, dict[str, Any]]] = []
    for supp in candidates:
        synergy = _compute_synergy_score(supp, dna_with_types)
        scored.append((synergy, supp))

    # Sort by synergy score descending, take top 10
    scored.sort(key=lambda x: x[0], reverse=True)
    top_candidates = scored[:10]

    # Try PoB2 native batch support evaluation (evaluates ALL legal supports in ~1.3s!)
    if (
        engine is not None
        and getattr(engine, "available", False)
        and hasattr(engine, "eval_supports")
        and base_xml_builder is not None
    ):
        try:
            base_xml = base_xml_builder([])
            batch = engine.eval_supports(base_xml)
            if isinstance(batch, dict) and batch.get("ok") and batch.get("supports"):
                # Index catalog supports for icon, color, description, gem_family lookup
                cat_by_gid: dict[str, dict[str, Any]] = {}
                cat_by_eff: dict[str, dict[str, Any]] = {}
                cat_by_name: dict[str, dict[str, Any]] = {}
                for cs in supports:
                    if cs.get("game_id"):
                        cat_by_gid[str(cs["game_id"])] = cs
                    if cs.get("granted_effect_id"):
                        cat_by_eff[str(cs["granted_effect_id"])] = cs
                    if cs.get("name"):
                        cat_by_name[str(cs["name"]).strip().lower()] = cs

                verified: list[dict[str, Any]] = []
                verified_lineage_fallback: list[dict[str, Any]] = []
                seen_fam: set[str] = set()
                for row in batch["supports"]:
                    nm = str(row.get("name") or "")
                    gid = str(row.get("game_id") or "")
                    eff = str(row.get("granted_effect_id") or "")
                    cs = (
                        cat_by_gid.get(gid)
                        or cat_by_eff.get(eff)
                        or cat_by_name.get(nm.strip().lower())
                        or {}
                    )
                    fam_list = cs.get("gem_family") or []
                    fam_key = str(fam_list[0]).lower() if fam_list else nm.strip().lower()
                    if fam_key in seen_fam:
                        continue
                    merged = {
                        "name": cs.get("name") or nm,
                        "icon": cs.get("icon"),
                        "color": cs.get("color", 4),
                        "description": cs.get("description", ""),
                        "gem_family": fam_list,
                        "tags": cs.get("tags") or [],
                        "game_id": cs.get("game_id") or gid,
                        "variant_id": cs.get("variant_id", ""),
                        "granted_effect_id": cs.get("granted_effect_id") or eff,
                    }
                    dps_pct = round(_safe_float(row.get("dps_pct"), 0.0), 2)
                    if _is_disallowed_default_support(merged, def_arch, is_poison=is_poison):
                        # Only save non-solo Lineage gems as emergency fallback if < top_n exist
                        m_tags = {str(t).lower() for t in (merged.get("tags") or [])}
                        m_name = str(merged.get("name") or "").lower()
                        m_desc = str(merged.get("description") or "").lower()
                        if (
                            "lineage" in m_tags
                            and "uhtred's exodus" not in m_name
                            and "no other support" not in m_desc
                            and "only support" not in m_desc
                        ):
                            verified_lineage_fallback.append(_make_support_result(merged, dps_pct, dps_pct, True))
                        continue
                    seen_fam.add(fam_key)
                    verified.append(_make_support_result(merged, dps_pct, dps_pct, True))

                strong = [v for v in verified if _safe_float(v.get("dps_pct"), 0.0) > 0.5]
                # If PoB2 returned 0.0% for every legal support (e.g. buff/fuel skills like Eclipse/Incinerate),
                # NEVER return alphabetical 0% supports ("Abiding Hex") — fall back to DNA synergy picks!
                if not strong:
                    raise RuntimeError("No positive PoB2 support deltas; using DNA synergy fallback")
                # Penalize Elemental Focus ranking when build DNA relies on elemental ailments (Freeze/Chill/Shock/Ignite)
                dmg_types_l = {str(d).lower() for d in (dna.get("damage_types") or [])}
                dlv_l = str(dna.get("delivery") or "").lower()
                ailment_reliant = bool(
                    mechs_l.intersection({"freeze", "chill", "shock", "ignite", "ailment", "brittle", "sap", "scorch"})
                    or dmg_types_l.intersection({"fire", "cold", "lightning"})
                ) and dlv_l not in ("dot", "minion")
                if ailment_reliant:
                    strong.sort(
                        key=lambda v: _safe_float(v.get("dps_pct"), 0.0)
                        * (0.88 if str(v.get("name") or "").strip().lower() == "elemental focus" else 1.0),
                        reverse=True,
                    )
                pool = list(strong)
                if len(pool) < top_n:
                    pool.extend(v for v in verified if v not in pool)
                if len(pool) < top_n:
                    pool.extend(verified_lineage_fallback)

                # True 6-link marginal verification: ensure every picked support contributes > 0.5% TOGETHER!
                chosen: list[dict[str, Any]] = []
                idx_p = 0
                while len(chosen) < top_n and idx_p < len(pool):
                    cand = pool[idx_p]
                    idx_p += 1
                    test_group = chosen + [cand]
                    if len(test_group) == 1:
                        chosen.append(cand)
                        continue
                    try:
                        prev_xml = base_xml_builder(chosen)
                        new_xml = base_xml_builder(test_group)
                        prev_ev = engine.evaluate(prev_xml, {})
                        new_ev = engine.evaluate(new_xml, {})
                        prev_dps = float(((prev_ev or {}).get("baseline") or {}).get("dps") or 0.0)
                        new_dps = float(((new_ev or {}).get("baseline") or {}).get("dps") or 0.0)
                        if prev_dps > 0:
                            marg_pct = round(((new_dps - prev_dps) / prev_dps) * 100.0, 2)
                            if marg_pct <= 0.5:
                                continue
                            cand = {**cand, "dps_pct": marg_pct, "synergy_score": marg_pct}
                    except Exception:
                        pass
                    chosen.append(cand)

                if chosen:
                    return chosen
        except Exception:
            pass

    # Fallback: return top_n by synergy score
    results: list[dict[str, Any]] = []
    for synergy, supp in top_candidates[:top_n]:
        results.append(_make_support_result(supp, synergy, None, False))
    return results


def _suggest_secondary_supports(
    secondary_entries: list[dict[str, Any]],
    catalog: dict[str, Any],
) -> list[dict[str, Any]]:
    """Suggest 2-3 utility support gems for each secondary skill in the kit."""
    by_name: dict[str, dict[str, Any]] = {}
    for s in catalog.get("supports") or []:
        nm = str(s.get("name") or "").strip().lower()
        if nm:
            by_name[nm] = s

    out: list[dict[str, Any]] = []
    for sec in secondary_entries:
        name = str(sec.get("name") or "")
        low = name.lower()
        tags = {str(t).lower() for t in (sec.get("tags") or [])}
        picks: tuple[str, ...]
        if "blink" in low or "travel" in tags:
            picks = ("Cooldown Recovery II", "Mobility", "Rapid Casting II")
        elif "blasphemy" in low or "curse" in tags:
            picks = ("Heightened Curse", "Ritualistic Curse", "Magnified Area II")
        elif "archmage" in low:
            picks = ("Clarity I", "Vitality I")
        elif "herald" in low:
            picks = ("Magnified Area II", "Elemental Focus", "Longshot I")
        elif "persistent" in tags or "buff" in tags or "aura" in tags:
            picks = ("Clarity I", "Precision I", "Vitality I")
        else:
            picks = ("Rapid Casting II", "Prolonged Duration II", "Cooldown Recovery II")

        supps: list[dict[str, Any]] = []
        for pname in picks:
            entry = by_name.get(pname.lower())
            if entry:
                supps.append({
                    "name": entry.get("name", pname),
                    "icon": entry.get("icon"),
                    "description": str(entry.get("description") or "")[:120],
                    "game_id": entry.get("game_id") or entry.get("gem_id") or "",
                    "variant_id": entry.get("variant_id", ""),
                    "granted_effect_id": entry.get("granted_effect_id") or entry.get("skill_id") or "",
                })
        out.append({
            "skill_name": name,
            "icon": sec.get("icon"),
            "spirit_cost": int(sec.get("spirit_cost") or 0),
            "supports": supps,
        })
    return out


def _make_support_result(
    supp: dict[str, Any],
    synergy_score: float,
    dps_pct: float | None,
    pob_verified: bool,
) -> dict[str, Any]:
    """Build a standardized support result dict."""
    return {
        "name": supp.get("name", ""),
        "icon": supp.get("icon", ""),
        "color": supp.get("color", ""),
        "description": supp.get("description", ""),
        "gem_family": supp.get("gem_family", []),
        "synergy_score": round(synergy_score, 2),
        "dps_pct": dps_pct,
        "pob_verified": pob_verified,
        "game_id": supp.get("gem_id", supp.get("game_id", "")),
        "variant_id": supp.get("variant_id", ""),
        "granted_effect_id": supp.get("granted_effect_id", supp.get("skill_id", "")),
    }


# ---------------------------------------------------------------------------
# build_gear_blueprint
# ---------------------------------------------------------------------------

def _get_slot_blueprint_mods(
    slot: str,
    dna: dict[str, Any],
    weapon_reqs: list[str] | None = None,
    spirit_needed: bool = False,
) -> tuple[str | None, list[dict[str, Any]]]:
    """Return (recommended_base_type, list[{label, template, weight}]) strictly matching DNA."""
    delivery = str(dna.get("delivery") or "spell").lower()
    damage_types = [str(d).lower() for d in (dna.get("damage_types") or [])]
    primary_ele = next((d for d in damage_types if d in ("fire", "cold", "lightning", "chaos")), None)
    defense_archetype = str(dna.get("defense_archetype") or "es_ci").lower()
    playstyle = str(dna.get("playstyle") or "auto").lower()
    is_es = "es" in defense_archetype

    def _m(label: str, template: str, weight: float = 1.0) -> dict[str, Any]:
        return {"label": label, "template": template, "weight": weight}

    def _ele_label_and_tpl() -> tuple[str, str]:
        if primary_ele:
            return (
                f"+Level of {primary_ele.title()} Spell Skills",
                f"+# to Level of all {primary_ele.title()} Spell Skills",
            )
        return ("+Level of all Spell Skills", "+# to Level of all Spell Skills")

    if slot == "Weapon 1":
        if delivery == "spell":
            lbl, tpl = _ele_label_and_tpl()
            mods = [
                _m(lbl, tpl, 4.0),
                _m("% increased Spell Damage", "#% increased Spell Damage", 1.8),
                _m("% increased Cast Speed", "#% increased Cast Speed", 2.0),
            ]
            if playstyle == "hit_crit":
                mods.append(_m("% Spell Crit Chance", "#% increased Critical Hit Chance for Spells", 1.6))
            elif primary_ele in ("fire", "cold", "lightning"):
                mods.append(_m(f"Extra {primary_ele.title()} Damage", f"Gain #% of Damage as Extra {primary_ele.title()} Damage", 1.8))
            elif playstyle == "mana_stack":
                mods.append(_m("+Maximum Mana", "+# to maximum Mana", 1.5))
            return ("wand", mods)
        if delivery == "minion":
            return ("sceptre", [
                _m("+Level of Minion Skills", "+# to Level of all Minion Skills", 4.0),
                _m("% increased Spirit", "#% increased Spirit", 2.2),
                _m("Minion Damage", "Allies in your Presence deal #% increased Damage", 1.6),
                _m("+Spirit", "+# to Spirit", 2.0),
            ])
        reqs_low = " ".join(weapon_reqs or []).lower()
        mechs_low = {str(m).lower() for m in (dna.get("mechanics") or [])}
        tags_low = {str(t).lower() for t in (dna.get("main_tags") or [])}
        is_trap = ("trap" in mechs_low or "trap" in tags_low or "hazard" in tags_low or "trap" in str(dna.get("main_skill_name") or "").lower()) and not reqs_low
        if is_trap:
            return ("dagger", [
                _m("+Level of Attack Skills", "# to Level of all Attack Skills", 3.0),
                _m("% increased Attack Speed", "#% increased Attack Speed", 1.8),
                _m("+% Critical Hit Chance", "+#% to Critical Hit Chance", 1.8),
                _m("% increased Elemental Damage", "#% increased Elemental Damage with Attacks", 1.6),
            ])
        if "crossbow" in reqs_low:
            base = "crossbow"
        elif "bow" in reqs_low:
            base = "bow"
        elif "quarterstaff" in reqs_low:
            base = "quarterstaff"
        elif "spear" in reqs_low:
            base = "spear"
        elif "dagger" in reqs_low:
            base = "dagger"
        elif "claw" in reqs_low:
            base = "claw"
        elif "talisman" in reqs_low:
            base = "talisman"
        elif "sword" in reqs_low:
            base = "sword"
        elif "axe" in reqs_low:
            base = "axe"
        elif "flail" in reqs_low:
            base = "flail"
        elif "unarmed" in reqs_low:
            base = "unarmed"
        elif any(k in reqs_low for k in ("armoured shield", "buckler", "targe")) and not any(k in reqs_low for k in ("mace", "sword", "spear", "axe")):
            base = "one hand mace"
        else:
            base = "mace"
        return (base, [
            _m("% increased Physical Damage", "#% increased Physical Damage", 2.0),
            _m("% increased Attack Speed", "#% increased Attack Speed", 2.2),
            _m("+% Critical Hit Chance", "+#% to Critical Hit Chance", 1.6),
            _m("+Level of Attack Skills", "# to Level of all Attack Skills", 3.0),
        ])

    if slot == "Weapon 2":
        if delivery == "spell":
            lbl, tpl = _ele_label_and_tpl()
            return ("focus", [
                _m(lbl, tpl, 3.5),
                _m("% increased Spell Damage", "#% increased Spell Damage", 1.6),
                _m("% increased Cast Speed", "#% increased Cast Speed", 1.8),
                _m("+Maximum Energy Shield", "+# total maximum Energy Shield", 1.4),
            ])
        if delivery == "minion":
            return ("focus", [
                _m("+Maximum Energy Shield", "+# total maximum Energy Shield", 1.6),
                _m("+Spirit", "+# to Spirit", 2.0),
                _m("+All Elemental Res", "+#% total to all Elemental Resistances", 1.4),
            ])
        reqs_low = " ".join(weapon_reqs or []).lower()
        mechs_low = {str(m).lower() for m in (dna.get("mechanics") or [])}
        tags_low = {str(t).lower() for t in (dna.get("main_tags") or [])}
        is_trap = ("trap" in mechs_low or "trap" in tags_low or "hazard" in tags_low or "trap" in str(dna.get("main_skill_name") or "").lower()) and not reqs_low
        if is_trap or "unarmed" in reqs_low:
            return (None, [])
        if "crossbow" in reqs_low or "quarterstaff" in reqs_low or "talisman" in reqs_low:
            return (None, [])
        if "two hand" in reqs_low and not any(k in reqs_low for k in ("one hand", "dual", "shield")):
            return (None, [])
        if "bow" in reqs_low:
            return ("quiver", [
                _m("% increased Attack Speed", "#% increased Attack Speed", 2.0),
                _m("+Level of Projectile Skills", "+# to Level of all Projectile Skills", 3.5),
                _m("% Crit Chance", "#% increased Critical Hit Chance", 1.6),
            ])
        if "dagger" in reqs_low or "claw" in reqs_low or ("dual swords" in reqs_low and "shield" not in reqs_low):
            return ("dagger" if "dagger" in reqs_low else ("claw" if "claw" in reqs_low else "sword"), [
                _m("% increased Physical Damage", "#% increased Physical Damage", 2.0),
                _m("% increased Attack Speed", "#% increased Attack Speed", 2.0),
                _m("+% Critical Hit Chance", "+#% to Critical Hit Chance", 1.5),
            ])
        if "buckler" in reqs_low or "targe" in reqs_low or ("spear" in reqs_low and "evasion" in defense_archetype):
            return ("buckler", [
                _m("+Maximum Life", "+# total maximum Life", 1.5),
                _m("+Evasion Rating", "+# to Evasion Rating", 1.2),
                _m("+All Elemental Res", "+#% total to all Elemental Resistances", 1.8),
            ])
        return ("shield", [
            _m("+Maximum Life" if not is_es else "+Maximum Energy Shield", "+# total maximum Life" if not is_es else "+# total maximum Energy Shield", 1.5),
            _m("+All Elemental Res", "+#% total to all Elemental Resistances", 1.8),
            _m("+Armour", "+# to Armour", 1.0),
        ])

    def _def_mods(extra: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if is_es:
            out.append(_m("+Maximum Energy Shield", "+# total maximum Energy Shield", 1.8))
            out.append(_m("% increased Energy Shield", "#% total increased maximum Energy Shield", 1.6))
        elif "evasion" in defense_archetype:
            out.append(_m("+Maximum Life", "+# total maximum Life", 1.8))
            out.append(_m("+Evasion Rating", "+# to Evasion Rating", 1.2))
        else:
            out.append(_m("+Maximum Life", "+# total maximum Life", 1.8))
            out.append(_m("+Armour", "+# to Armour", 1.2))
        if extra:
            out.extend(extra)
        out.append(_m("+All Elemental Res", "+#% total to all Elemental Resistances", 1.6))
        return out[:4]

    if slot == "Helmet":
        return ("helmet", _def_mods([_m("+Intelligence" if delivery == "spell" else "+Attributes", "+# to Intelligence" if delivery == "spell" else "+# to all Attributes", 1.2)]))
    if slot == "Body Armour":
        extra = [_m("+Spirit", "+# to Spirit", 2.5)] if spirit_needed else ([_m("+Maximum Mana", "+# total maximum Mana", 1.5)] if playstyle == "mana_stack" else None)
        return ("body armour", _def_mods(extra))
    if slot == "Gloves":
        off = _m("% increased Cast Speed", "#% increased Cast Speed", 1.8) if delivery == "spell" else _m("% increased Attack Speed", "#% increased Attack Speed", 1.8)
        return ("gloves", _def_mods([off]))
    if slot == "Boots":
        return ("boots", _def_mods([_m("% increased Movement Speed", "#% increased Movement Speed", 2.5)]))
    if slot == "Amulet":
        if delivery == "minion":
            amu_lvl_mod = _m("+Level of Minion Skills", "+# to Level of all Minion Skills", 4.0)
        elif delivery == "spell":
            amu_lvl_mod = _m("+Level of Spell Skills", "+# to Level of all Spell Skills", 4.0)
        else:
            amu_lvl_mod = _m("+Level of Attack Skills", "# to Level of all Attack Skills", 4.0)
        mods = [amu_lvl_mod]
        if spirit_needed or delivery == "minion":
            mods.append(_m("+Spirit", "+# to Spirit", 2.5))
        mods.append(_m("+Maximum Energy Shield" if is_es else "+Maximum Life", "+# total maximum Energy Shield" if is_es else "+# total maximum Life", 1.6))
        mods.append(_m("+All Elemental Res", "+#% total to all Elemental Resistances", 1.5))
        return ("amulet", mods[:4])
    if slot == "Ring 1":
        mods = [
            _m("% increased Cast Speed", "#% increased Cast Speed", 1.8) if delivery == "spell" else _m("% increased Elemental Damage", "#% increased Elemental Damage", 1.5),
            _m("+Maximum Mana", "+# total maximum Mana", 1.6) if playstyle == "mana_stack" else _m("+Maximum Energy Shield" if is_es else "+Maximum Life", "+# total maximum Energy Shield" if is_es else "+# total maximum Life", 1.4),
            _m("+All Elemental Res", "+#% total to all Elemental Resistances", 1.6),
            _m("% Mana Regen", "#% increased Mana Regeneration Rate", 1.3) if delivery == "spell" else _m("+Attributes", "+# to all Attributes", 1.1),
        ]
        return ("ring", mods[:4])
    # Belt
    return ("belt", [
        _m("+Maximum Energy Shield" if is_es else "+Maximum Life", "+# total maximum Energy Shield" if is_es else "+# total maximum Life", 1.6),
        _m("+All Elemental Res", "+#% total to all Elemental Resistances", 1.6),
        _m("+Strength", "+# to Strength", 1.2),
        _m("+Maximum Mana", "+# total maximum Mana", 1.3) if playstyle == "mana_stack" else _m("Reduced Flask Charges Used", "#% reduced Flask Charges used", 1.0),
    ])


def _get_priority_stats_for_slot(slot: str, dna: dict[str, Any]) -> list[str]:
    """Backwards-compatible label list for priority stats of a slot."""
    _, mods = _get_slot_blueprint_mods(slot, dna)
    return [m["label"] for m in mods]


def build_gear_blueprint(
    dna_result: dict[str, Any],
    compiled_data: dict[str, Any],
    economy_index: Any = None,
    route_nodes: list[int] | None = None,
    league: str = "Standard",
    trade_stats: dict[str, str] | None = None,
    weapon_reqs: list[str] | None = None,
    spirit_needed: bool = False,
) -> dict[str, Any]:
    """Build a gear blueprint with DNA-strict affixes, weighted Trade2 URLs, uniques, anoints, and runes."""
    dna = dna_result.get("dna") or dna_result if isinstance(dna_result, dict) else {}
    stat_weights = dna.get("stat_weights") or {}

    slot_names = [
        "Weapon 1", "Weapon 2", "Helmet", "Body Armour",
        "Gloves", "Boots", "Amulet", "Ring 1", "Belt",
    ]

    # Build slots with real weighted-sum PoE 2 Trade2 links when trade_stats available
    slots: list[dict[str, Any]] = []
    for slot_name in slot_names:
        rec_base, target_mods = _get_slot_blueprint_mods(
            slot_name, dna, weapon_reqs=weapon_reqs, spirit_needed=spirit_needed
        )
        priority_stats = [m["label"] for m in target_mods]
        matched_filter_count = 0
        trade_url = f"https://www.pathofexile.com/trade2/search/poe2/{urllib.parse.quote(league)}"
        if trade_stats:
            try:
                t_res = build_trade_url(
                    league=league,
                    slot=slot_name,
                    target_mods=target_mods,
                    trade_stats=trade_stats,
                    base_type=rec_base,
                )
                if isinstance(t_res, dict) and t_res.get("url"):
                    trade_url = str(t_res["url"])
                    matched_filter_count = len(t_res.get("matched_stats") or [])
            except Exception:
                pass
        slots.append({
            "slot": slot_name,
            "recommended_base": rec_base,
            "priority_stats": priority_stats,
            "trade_url": trade_url,
            "matched_filter_count": matched_filter_count,
        })

    # Synergistic uniques (filtered by delivery compatibility)
    delivery_l = str(dna.get("delivery") or "").lower()
    score_arch = "minion" if delivery_l == "minion" else ("totem" if delivery_l == "totem" else "")
    uniques: list[dict[str, Any]] = compiled_data.get("uniques") or []
    scored_uniques: list[tuple[float, dict[str, Any]]] = []
    for u in uniques:
        ubase_l = str(u.get("base_type") or u.get("item_class") or "").lower()
        if delivery_l in ("spell", "minion") and any(k in ubase_l for k in ("bow", "crossbow", "mace", "sword", "axe", "spear", "quarterstaff", "dagger", "claw", "quiver", "talisman")):
            continue
        if delivery_l == "attack" and any(k in ubase_l for k in ("wand", "sceptre", "focus")):
            continue
        all_lines = list(u.get("implicits") or []) + list(u.get("explicits") or [])
        score = float(score_stat_lines(all_lines, stat_weights, archetype=score_arch)["total"])
        if score > 0:
            scored_uniques.append((score, u))

    scored_uniques.sort(key=lambda x: x[0], reverse=True)
    top_uniques: list[dict[str, Any]] = []
    for score, u in scored_uniques[:6]:
        entry: dict[str, Any] = {
            "name": u.get("name", ""),
            "icon": u.get("icon", ""),
            "score": round(score, 2),
            "implicits": u.get("implicits") or [],
            "explicits": u.get("explicits") or [],
        }

        # Try to enrich with economy data
        if economy_index is not None:
            try:
                unique_prices = None
                snap = getattr(economy_index, "_snap", None) or getattr(economy_index, "snap", None)
                if snap is not None:
                    if isinstance(snap, dict):
                        unique_prices = snap.get("unique_prices")
                    else:
                        unique_prices = getattr(snap, "unique_prices", None)

                if unique_prices:
                    lookup_key = (u.get("name") or "").split(",")[0].strip().lower()
                    price_data = None
                    if isinstance(unique_prices, dict):
                        price_data = unique_prices.get(lookup_key)
                    elif isinstance(unique_prices, list):
                        for up in unique_prices:
                            if isinstance(up, dict) and (up.get("name") or "").split(",")[0].strip().lower() == lookup_key:
                                price_data = up
                                break
                    if price_data:
                        if isinstance(price_data, dict):
                            entry["price_div"] = price_data.get("div", price_data.get("price_div", price_data.get("chaos", None)))
                            entry["price_ex"] = price_data.get("ex", price_data.get("price_ex", None))
                            if price_data.get("icon"):
                                entry["icon"] = price_data["icon"]
                        elif isinstance(price_data, (int, float)):
                            entry["price_div"] = price_data
            except Exception:
                pass

        top_uniques.append(entry)

    # Recommended anoints (strictly filtered for weapon/delivery compatibility!)
    raw_tree_nodes = (compiled_data.get("tree") or {}).get("nodes") or {}
    tree_nodes = list(raw_tree_nodes.values()) if isinstance(raw_tree_nodes, dict) else list(raw_tree_nodes)
    route_node_set = {int(x) for x in (route_nodes or [])}
    anoint_delivery = str(dna.get("delivery") or "").lower()
    anoint_wreqs = list(weapon_reqs if weapon_reqs is not None else (dna.get("weapon_requirements") or []))
    anoint_mechs = {str(m).lower() for m in (dna.get("mechanics") or [])}
    anoint_candidates: list[tuple[float, dict[str, Any]]] = []
    for node in tree_nodes:
        if not isinstance(node, dict):
            continue
        recipe = node.get("recipe")
        node_id = node.get("node_id") or node.get("id")
        if not recipe or (node_id is not None and int(node_id) in route_node_set):
            continue
        n_name = str(node.get("name", node.get("label", "")) or "")
        stats = node.get("stats") or node.get("mods") or []
        if isinstance(stats, list) and stats:
            stats_low = " ".join(str(s) for s in stats).lower()
            if _node_mismatched_weapon(n_name.lower(), stats_low, anoint_delivery, anoint_wreqs, mechanics=anoint_mechs):
                continue
            score = float(score_stat_lines(stats, stat_weights, archetype=score_arch)["total"])
            if score > 0:
                anoint_candidates.append((score, {
                    "node_id": node_id,
                    "name": n_name,
                    "stats": stats,
                    "recipe": recipe,
                    "score": round(score, 2),
                }))

    anoint_candidates.sort(key=lambda x: x[0], reverse=True)
    recommended_anoints = [entry for _, entry in anoint_candidates[:16]]

    # Recommended runes (enriched with real economy icons)
    runes: list[dict[str, Any]] = compiled_data.get("runes") or []
    scored_runes: list[tuple[float, dict[str, Any]]] = []
    seen_rune_names: set[str] = set()
    for r in runes:
        r_name = (r.get("name") or "").strip()
        if r_name.lower() in seen_rune_names:
            continue
        stats = r.get("stats") or []
        score = float(score_stat_lines(stats, stat_weights, archetype=score_arch)["total"])
        if score > 0:
            seen_rune_names.add(r_name.lower())
            r_icon = None
            if economy_index is not None and hasattr(economy_index, "get_icon"):
                try:
                    r_icon = economy_index.get_icon(r_name)
                except Exception:
                    r_icon = None
            scored_runes.append((score, {
                "name": r_name,
                "slot": r.get("slot", ""),
                "stats": stats,
                "score": round(score, 2),
                "icon": r_icon,
            }))

    scored_runes.sort(key=lambda x: x[0], reverse=True)
    recommended_runes = [entry for _, entry in scored_runes[:4]]

    # Enrich anoints with emotion icons
    for an in recommended_anoints:
        em_icons: list[str | None] = []
        for em in (an.get("recipe") or []):
            em_ic = None
            if economy_index is not None and hasattr(economy_index, "get_icon"):
                try:
                    em_ic = economy_index.get_icon(str(em))
                except Exception:
                    em_ic = None
            em_icons.append(em_ic)
        an["emotion_icons"] = em_icons

    # Enrich slots with PoB2 asset icons, socket counts, and recommended rune
    top_rune_ref = (
        {
            "name": recommended_runes[0]["name"],
            "icon": recommended_runes[0].get("icon"),
            "stat": (recommended_runes[0].get("stats") or [""])[0],
        }
        if recommended_runes
        else None
    )
    for sl in slots:
        sname = sl["slot"]
        rec_base_l = str(sl.get("recommended_base") or "").lower()
        if sname == "Weapon 1" and "bow" in rec_base_l:
            sl["icon"] = "/api/pob-assets/icon_bow.png"
        elif sname == "Weapon 2" and "quiver" in rec_base_l:
            sl["icon"] = "/api/pob-assets/icon_quiver.png"
        else:
            sl["icon"] = _SLOT_ICON_MAP.get(sname, "/api/pob-assets/icon_weapon.png")
        sock_n = _SLOT_SOCKET_MAP.get(sname, 0)
        if sname == "Weapon 2" and "quiver" in rec_base_l:
            sock_n = 0
        sl["sockets"] = sock_n
        sl["recommended_rune"] = top_rune_ref if sock_n > 0 else None

    return {
        "slots": slots,
        "synergistic_uniques": top_uniques,
        "recommended_anoints": recommended_anoints,
        "recommended_runes": recommended_runes,
    }


# ---------------------------------------------------------------------------
# generate_full_plan
# ---------------------------------------------------------------------------

def generate_full_plan(
    main_skill: str,
    secondary_skills: list[str],
    catalog: dict[str, Any],
    compiled_data: dict[str, Any],
    economy_index: Any = None,
    engine: Any = None,
    class_name: str | None = None,
    ascendancy: str | None = None,
    target_level: int = 95,
    defense_pref: str = "auto",
    playstyle: str = "auto",
    pinned_nodes: list[int] | None = None,
    excluded_nodes: list[int] | None = None,
    use_pob_engine: bool = True,
    trade_stats: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Generate a complete build plan with tree route, supports, gear, and PoB export."""
    # 1. Analyze skill kit
    tree_data = compiled_data.get("tree") or {}
    try:
        kit_analysis = analyze_skill_kit(
            main_skill,
            secondary_skills,
            catalog,
            tree_data,
            defense_pref=defense_pref,
            playstyle=playstyle,
        )
    except TypeError:
        kit_analysis = analyze_skill_kit(
            main_skill,
            secondary_skills,
            catalog,
            tree_data,
            defense_pref=defense_pref,
        )

    # 2. Resolve class/ascendancy
    classes: list[dict[str, Any]] = tree_data.get("classes") or []

    resolved_class = class_name
    resolved_ascendancy = ascendancy

    if not resolved_class and kit_analysis.get("recommended_ascendancies"):
        rec = kit_analysis["recommended_ascendancies"][0]
        if isinstance(rec, dict):
            resolved_class = rec.get("class_name") or rec.get("class", "")
            resolved_ascendancy = rec.get("ascendancy") or rec.get("ascendancy_name", "")
        elif isinstance(rec, str):
            resolved_class = rec
            resolved_ascendancy = ""

    if not resolved_class and classes:
        resolved_class = (classes[0].get("name") or "").strip()

    # Validate class_name against tree_data
    matched_cls: dict[str, Any] | None = None
    if resolved_class and classes:
        for cls in classes:
            if (cls.get("name") or "").strip().lower() == resolved_class.strip().lower():
                matched_cls = cls
                resolved_class = (cls.get("name") or "").strip()
                break
        if matched_cls is None:
            matched_cls = classes[0]
            resolved_class = (matched_cls.get("name") or "").strip()
    if matched_cls and not resolved_ascendancy:
        ascs = matched_cls.get("ascendancies") or []
        if ascs:
            resolved_ascendancy = (ascs[0].get("name") or "").strip()

    # 3. Override Blood Mage to Life-based defense archetype when user leaves defense_pref on "auto"
    if (
        defense_pref == "auto"
        and (resolved_ascendancy or "").strip().lower() == "blood mage"
        and isinstance(kit_analysis.get("dna"), dict)
    ):
        kit_analysis = {
            **kit_analysis,
            "dna": {**kit_analysis["dna"], "defense_archetype": "life_armour"},
        }
        sw = dict(kit_analysis["dna"].get("stat_weights") or {})
        sw["life"] = 0.28
        sw["energy_shield"] = 0.08
        kit_analysis["dna"]["stat_weights"] = sw

    # 3b. Build passive route
    route = build_passive_route(
        dna_result=kit_analysis,
        class_name=resolved_class or "",
        ascendancy=resolved_ascendancy or "",
        tree_data=tree_data,
        target_level=target_level,
        defense_pref=(
            "life_armour"
            if defense_pref == "auto" and (resolved_ascendancy or "").strip().lower() == "blood mage"
            else defense_pref
        ),
        pinned_nodes=pinned_nodes,
        excluded_nodes=excluded_nodes,
    )

    # 4. Resolve FULL catalog entries (with skill_types, game_id, variant_id, granted_effect_id)
    by_name = catalog.get("by_name") or {}
    main_summary = kit_analysis.get("main_skill") or {}
    main_skill_entry = by_name.get(str(main_summary.get("name") or main_skill).strip().lower()) or main_summary
    secondary_entries: list[dict[str, Any]] = []
    seen_sec_names: set[str] = {str(main_skill_entry.get("name") or main_skill).strip().lower()}
    for sec in kit_analysis.get("secondary_skills") or []:
        sec_name = str(sec.get("name") or "").strip().lower()
        if sec_name and sec_name not in seen_sec_names:
            seen_sec_names.add(sec_name)
            secondary_entries.append(by_name.get(sec_name) or sec)
    # Auto-populate synergistic secondary skills from missing_links respecting base 100 Spirit cap
    existing_reserved = sum(int(s.get("spirit_cost") or 0) for s in secondary_entries) + int(main_skill_entry.get("spirit_cost") or 0)
    if not secondary_entries:
        for ml in kit_analysis.get("missing_links") or []:
            if len(secondary_entries) >= 3:
                break
            ml_name = str(ml.get("skill_name") or "").strip()
            ml_low = ml_name.lower()
            if not ml_low or ml_low in seen_sec_names:
                continue
            cat_entry = by_name.get(ml_low)
            if cat_entry:
                cost = int(cat_entry.get("spirit_cost") or 0)
                if cost > 0 and existing_reserved + cost > 100:
                    continue
                seen_sec_names.add(ml_low)
                secondary_entries.append(cat_entry)
                existing_reserved += cost
    # Recompute spirit_budget accurately after auto-populated secondary skills
    sp_items = [
        {"name": e.get("name"), "cost": int(e.get("spirit_cost") or 0), "icon": e.get("icon")}
        for e in ([main_skill_entry] + secondary_entries)
        if int(e.get("spirit_cost") or 0) > 0
    ]
    sp_total = sum(i["cost"] for i in sp_items)
    sp_deficit = max(0, sp_total - 100)
    kit_analysis = {
        **kit_analysis,
        "spirit_budget": {
            "base_spirit": 100,
            "total_reserved": sp_total,
            "deficit": sp_deficit,
            "items": sp_items,
            "warning": f"Selected skills reserve {sp_total} Spirit, exceeding the base 100 by {sp_deficit}." if sp_deficit else None,
        },
    }
    dna_result = kit_analysis.get("dna") or kit_analysis
    secondary_links = _suggest_secondary_supports(secondary_entries, catalog)
    sec_support_map = {
        str(sl.get("skill_name") or "").strip().lower(): list(sl.get("supports") or [])
        for sl in secondary_links
    }

    runes_data = compiled_data.get("runes") or []
    base_xml_builder = None
    if use_pob_engine and engine is not None and getattr(engine, "available", False):
        def _base_xml_builder(supps: list[dict[str, Any]]) -> str:
            return build_pob2_xml(
                class_name=resolved_class or "",
                ascendancy=resolved_ascendancy or "",
                level=target_level,
                main_skill_entry=main_skill_entry,
                support_entries=supps,
                secondary_entries=secondary_entries,
                route=route,
                tree_data=tree_data,
                dna=dna_result,
                secondary_support_map=sec_support_map,
                runes_data=runes_data,
            )
        base_xml_builder = _base_xml_builder

    supports = select_best_supports(
        main_skill_entry=main_skill_entry,
        dna_result=dna_result,
        catalog=catalog,
        engine=engine if use_pob_engine else None,
        base_xml_builder=base_xml_builder,
        top_n=5,
    )

    # 5. Build initial gear blueprint (to pick top Anoint before final PoB2 eval) & XML
    league = getattr(economy_index, "league", None) or "Standard"
    spirit_budget = kit_analysis.get("spirit_budget") or {}
    spirit_needed = bool(
        int(spirit_budget.get("total_reserved") or 0) > 0
        or int(spirit_budget.get("deficit") or 0) > 0
    )
    pre_blueprint = build_gear_blueprint(
        dna_result=dna_result,
        compiled_data=compiled_data,
        economy_index=economy_index,
        route_nodes=route.get("allocated_nodes") or [],
        league=league,
        trade_stats=trade_stats,
        weapon_reqs=main_skill_entry.get("weapon_requirements") or [],
        spirit_needed=spirit_needed,
    )
    top_anoint_name = (
        str(pre_blueprint["recommended_anoints"][0].get("name") or "")
        if pre_blueprint.get("recommended_anoints")
        else None
    )

    final_xml = build_pob2_xml(
        class_name=resolved_class or "",
        ascendancy=resolved_ascendancy or "",
        level=target_level,
        main_skill_entry=main_skill_entry,
        support_entries=supports,
        secondary_entries=secondary_entries,
        route=route,
        tree_data=tree_data,
        dna=dna_result,
        anoint_name=top_anoint_name,
        secondary_support_map=sec_support_map,
        runes_data=runes_data,
    )

    pob_baseline: dict[str, Any] | None = None
    optimization_summary: dict[str, Any] | None = None
    if use_pob_engine and engine is not None and getattr(engine, "available", False):
        try:
            from backend.planner.route_optimizer import refine_route_with_pob2

            def _route_xml_builder(rt: dict[str, Any]) -> str:
                return build_pob2_xml(
                    class_name=resolved_class or "",
                    ascendancy=resolved_ascendancy or "",
                    level=target_level,
                    main_skill_entry=main_skill_entry,
                    support_entries=supports,
                    secondary_entries=secondary_entries,
                    route=rt,
                    tree_data=tree_data,
                    dna=dna_result,
                    anoint_name=top_anoint_name,
                    secondary_support_map=sec_support_map,
                    runes_data=runes_data,
                )

            opt_mode = "balanced"
            refined = refine_route_with_pob2(
                main_skill_entry=main_skill_entry,
                support_entries=supports,
                secondary_entries=secondary_entries,
                dna_result=kit_analysis,
                route=route,
                compiled_data=compiled_data,
                economy_index=economy_index,
                engine=engine,
                xml_builder=_route_xml_builder,
                mode=opt_mode,
                max_rounds=10,
            )
            route = refined["route"]
            final_xml = refined["xml"]
            pob_baseline = refined["pob_baseline"]
            optimization_summary = refined["optimization_summary"]
        except Exception:
            try:
                res = engine.evaluate(final_xml, {})
                pob_baseline = (res or {}).get("baseline")
            except Exception:
                pob_baseline = None

    # 6. Refresh gear blueprint against final route nodes & PoB2-verify top Amulet Anoint
    route_nodes = route.get("allocated_nodes") or []
    gear_blueprint = build_gear_blueprint(
        dna_result=dna_result,
        compiled_data=compiled_data,
        economy_index=economy_index,
        route_nodes=route_nodes,
        league=league,
        trade_stats=trade_stats,
        weapon_reqs=main_skill_entry.get("weapon_requirements") or [],
        spirit_needed=spirit_needed,
    )

    if use_pob_engine and engine is not None and getattr(engine, "available", False):
        try:
            from backend.optimizer.recommender import recommend_upgrades
            from backend.pob_parser import parse_build

            xml_no_anoint = build_pob2_xml(
                class_name=resolved_class or "",
                ascendancy=resolved_ascendancy or "",
                level=target_level,
                main_skill_entry=main_skill_entry,
                support_entries=supports,
                secondary_entries=secondary_entries,
                route=route,
                tree_data=tree_data,
                dna=dna_result,
                anoint_name=None,
                secondary_support_map=sec_support_map,
                runes_data=runes_data,
            )
            # Combine top blueprint candidates + ALL Optimizer anoint candidates for 100% alignment
            cand_by_id: dict[int, dict[str, Any]] = {}
            an_dlv = str((dna_result.get("dna") or dna_result).get("delivery") or "").lower()
            an_wreqs = list(main_skill_entry.get("weapon_requirements") or [])
            an_mechs = {str(m).lower() for m in ((dna_result.get("dna") or dna_result).get("mechanics") or [])}
            for an in (gear_blueprint.get("recommended_anoints") or [])[:24]:
                if an.get("node_id") is not None:
                    cand_by_id[int(an["node_id"])] = dict(an)
            parsed_no_an = parse_build(xml_no_anoint)
            opt_an_raw = recommend_upgrades(parsed_no_an, compiled_data, economy_index, mode="balanced", max_budget_div=None, max_hops=3)
            for an in (opt_an_raw.get("anoint_recommendations") or []):
                nid = an.get("node_id")
                if nid is None or int(nid) in cand_by_id:
                    continue
                nd_meta = ((compiled_data.get("tree") or {}).get("nodes") or {}).get(str(int(nid))) or {}
                if not nd_meta.get("recipe"):
                    continue
                an_name = str(an.get("name") or nd_meta.get("name", ""))
                an_stats = nd_meta.get("stats") or []
                if _node_mismatched_weapon(
                    an_name.lower(), " ".join(str(s) for s in an_stats).lower(),
                    an_dlv, an_wreqs, mechanics=an_mechs,
                ):
                    continue
                cand_by_id[int(nid)] = {
                    "node_id": int(nid),
                    "name": an_name,
                    "stats": an_stats,
                    "recipe": nd_meta.get("recipe") or [],
                    "score": float(an.get("score") or 0.0),
                }

            cand_list = list(cand_by_id.values())
            if cand_list:
                ev_an = engine.evaluate(
                    xml_no_anoint,
                    {"anoints": [{"key": str(i), "node_id": int(c["node_id"])} for i, c in enumerate(cand_list)]},
                ) or {}
                an_res = (ev_an.get("results") or {}).get("anoints") or {}
                scored_an: list[tuple[float, dict[str, Any]]] = []
                for i, c in enumerate(cand_list):
                    r = an_res.get(str(i)) or {}
                    d_pct = round(float(r.get("dps_pct") or 0.0), 2)
                    e_pct = round(float(r.get("ehp_pct") or 0.0), 2)
                    comp = d_pct + 0.8 * e_pct
                    if d_pct > 0.0 or e_pct > 0.0:
                        c_upd = {**c, "dps_pct": d_pct, "ehp_pct": e_pct, "pob_verified": True}
                        scored_an.append((comp, c_upd))
                if scored_an:
                    scored_an.sort(key=lambda x: x[0], reverse=True)
                    best_an = scored_an[0][1]
                    top_anoint_name = str(best_an["name"])
                    # Rebuild final XML with PoB2-verified best anoint and re-evaluate baseline
                    final_xml = build_pob2_xml(
                        class_name=resolved_class or "",
                        ascendancy=resolved_ascendancy or "",
                        level=target_level,
                        main_skill_entry=main_skill_entry,
                        support_entries=supports,
                        secondary_entries=secondary_entries,
                        route=route,
                        tree_data=tree_data,
                        dna=dna_result,
                        anoint_name=top_anoint_name,
                        secondary_support_map=sec_support_map,
                        runes_data=runes_data,
                    )
                    re_ev = engine.evaluate(final_xml, {})
                    if isinstance(re_ev, dict) and isinstance(re_ev.get("baseline"), dict):
                        pob_baseline = re_ev["baseline"]
                        if isinstance(optimization_summary, dict):
                            optimization_summary["final_dps"] = round(float(pob_baseline.get("dps") or 0.0), 1)
                            optimization_summary["final_ehp"] = round(float(pob_baseline.get("ehp") or 0.0), 1)
                    # Promote PoB2-verified top anoints (with emotion icons)
                    promoted = [x[1] for x in scored_an[:3]]
                    for an in promoted:
                        em_icons: list[str | None] = []
                        for em in (an.get("recipe") or []):
                            em_ic = None
                            if economy_index is not None and hasattr(economy_index, "get_icon"):
                                try:
                                    em_ic = economy_index.get_icon(str(em))
                                except Exception:
                                    em_ic = None
                            em_icons.append(em_ic)
                        an["emotion_icons"] = em_icons
                    gear_blueprint["recommended_anoints"] = promoted
        except Exception:
            pass
    else:
        gear_blueprint["recommended_anoints"] = (gear_blueprint.get("recommended_anoints") or [])[:3]

    export_code = encode_pob2_code(final_xml)

    return {
        "kit_analysis": kit_analysis,
        "route": route,
        "supports": supports,
        "secondary_links": secondary_links,
        "gear_blueprint": gear_blueprint,
        "pob_baseline": pob_baseline,
        "optimization_summary": optimization_summary,
        "export_code": export_code,
    }
