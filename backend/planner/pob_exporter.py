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
from backend.planner.tree_router import build_passive_route
from backend.trade_links import build_trade_url
_build_trade_url = build_trade_url

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_STARTER_RARE_WEAPON_MAP: dict[str, str] = {
    "bow": "Warbow",
    "two hand mace": "Massive Greathammer",
    "one hand mace": "Massive Greathammer",
    "mace": "Massive Greathammer",
    "crossbow": "Elegant Crossbow",
    "quarterstaff": "Dreaming Quarterstaff",
    "spear": "Guardian Spear",
    "sword": "Broadsword",
    "axe": "Rusted Axe",
    "dagger": "Rusted Dagger",
    "claw": "Plain Claw",
}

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
) -> tuple[int, int, str]:
    """Look up 1-based classId and ascendClassId from tree_data."""
    classes: list[dict[str, Any]] = tree_data.get("classes") or []
    class_id = 0
    ascend_id = 0
    asc_internal_id = ""

    for idx, cls in enumerate(classes, start=1):
        cls_name = (cls.get("name") or "").strip()
        if cls_name.lower() == class_name.strip().lower():
            class_id = idx
            ascendancies: list[dict[str, Any]] = cls.get("ascendancies") or []
            for a_idx, asc in enumerate(ascendancies, start=1):
                asc_name = (asc.get("name") or "").strip()
                if asc_name.lower() == ascendancy.strip().lower():
                    ascend_id = a_idx
                    break
            break

    if ascend_id:
        asc_internal_id = f"{class_name}{ascend_id}"

    return (class_id, ascend_id, asc_internal_id)


# ---------------------------------------------------------------------------
# build_pob2_xml
# ---------------------------------------------------------------------------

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
) -> str:
    """Produce a valid PoB2 XML string compatible with pob_parser and headless PoB2."""
    class_id, ascend_id, asc_internal_id = _resolve_class_ids(class_name, ascendancy, tree_data)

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
    item_id_counter = 1

    if include_starter_weapon:
        weapon_reqs = main_skill_entry.get("weapon_requirements") or []
        tags_l = {str(t).lower() for t in (main_skill_entry.get("tags") or [])}
        skill_types_l = {str(t).lower() for t in (main_skill_entry.get("skill_types") or [])}
        is_spell = ("spell" in tags_l) or ("spell" in skill_types_l) or (
            str(main_skill_entry.get("gem_type") or "").lower() == "spell"
        )
        if weapon_reqs:
            first_req = str(weapon_reqs[0])
            req_low = first_req.lower()
            if req_low in _STARTER_RARE_WEAPON_MAP:
                base_name = _STARTER_RARE_WEAPON_MAP[req_low]
                item_text = (
                    f"Rarity: RARE\n"
                    f"Starter Blueprint\n"
                    f"{base_name}\n"
                    f"Item Level: 75\n"
                    f"Quality: 20\n"
                    f"Sockets: S S\n"
                    f"Implicits: 0\n"
                    f"110% increased Physical Damage\n"
                    f"Adds 35 to 65 Physical Damage\n"
                    f"14% increased Attack Speed\n"
                    f"+2% to Critical Hit Chance\n"
                )
            elif is_spell:
                item_text = (
                    "Rarity: RARE\n"
                    "Starter Spellwand\n"
                    "Dueling Wand\n"
                    "Item Level: 75\n"
                    "Quality: 20\n"
                    "Sockets: S\n"
                    "Implicits: 0\n"
                    "+2 to Level of all Spell Skills\n"
                    "65% increased Spell Damage\n"
                    "14% increased Cast Speed\n"
                )
            else:
                base_name = _BASE_WEAPON_MAP.get(req_low, first_req)
                item_text = (
                    f"Rarity: NORMAL\n"
                    f"{base_name}\n"
                    f"Item Level: 1\n"
                    f"Sockets: S\n"
                )
            items_parts.append(f'<Item id="1">{saxutils.escape(item_text)}</Item>')
            item_set_slots.append('<Slot itemId="1" name="Weapon 1"/>')
            item_id_counter = 2
        elif is_spell:
            # Pure spells like Ice Nova / Spark / Flameblast have empty weapon_requirements!
            wand_text = (
                "Rarity: RARE\n"
                "Starter Spellwand\n"
                "Dueling Wand\n"
                "Item Level: 75\n"
                "Quality: 20\n"
                "Sockets: S\n"
                "Implicits: 0\n"
                "+2 to Level of all Spell Skills\n"
                "65% increased Spell Damage\n"
                "14% increased Cast Speed\n"
            )
            items_parts.append(f'<Item id="1">{saxutils.escape(wand_text)}</Item>')
            item_set_slots.append('<Slot itemId="1" name="Weapon 1"/>')
            item_id_counter = 2

        # Baseline Starter Body Armour so PoB2 computes real EHP / ES / Evasion / Armour deltas
        cls_l = (class_name or "").lower()
        if cls_l in ("sorceress", "witch"):
            arm_base, arm_mod = "Death Mantle", "65% increased Energy Shield\n+45 to maximum Energy Shield"
        elif cls_l in ("ranger", "monk", "huntress", "shadow"):
            arm_base, arm_mod = "Sleek Jacket", "65% increased Evasion Rating\n+65 to maximum Life"
        else:
            arm_base, arm_mod = "Soldier Cuirass", "65% increased Armour\n+75 to maximum Life"
        arm_id = item_id_counter
        arm_text = (
            f"Rarity: RARE\n"
            f"Starter Vestment\n"
            f"{arm_base}\n"
            f"Item Level: 75\n"
            f"Quality: 20\n"
            f"Sockets: S S\n"
            f"Implicits: 0\n"
            f"{arm_mod}\n"
            f"+20% to all Elemental Resistances\n"
        )
        items_parts.append(f'<Item id="{arm_id}">{saxutils.escape(arm_text)}</Item>')
        item_set_slots.append(f'<Slot itemId="{arm_id}" name="Body Armour"/>')

    # Add empty slots for remaining equipment positions
    for slot_name in ("Helmet", "Gloves", "Boots",
                      "Amulet", "Ring 1", "Ring 2", "Belt"):
        item_set_slots.append(
            f'<Slot itemId="0" name="{saxutils.escape(slot_name)}"/>'
        )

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
        '<Skill enabled="true" includeInFullDPS="false" label="" '
        'mainActiveSkill="1" mainActiveSkillCalcs="1" set1="true" set2="true" set3="true">'
        + main_gem_xml
        + "".join(support_gem_xmls)
        + '</Skill>'
    )
    skills_parts.append(main_skill_xml)

    # Secondary skill groups
    for sec_entry in secondary_entries:
        sec_gem_attrs = _build_attrs([
            ("gemId", str(sec_entry.get("game_id") or sec_entry.get("gem_id") or "")),
            ("variantId", str(sec_entry.get("variant_id", ""))),
            ("skillId", str(sec_entry.get("granted_effect_id", ""))),
            ("nameSpec", str(sec_entry.get("name", ""))),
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
        sec_xml = (
            '<Skill enabled="true" includeInFullDPS="false" label="" '
            'mainActiveSkill="1" mainActiveSkillCalcs="1" set1="true" set2="true" set3="true">'
            f'<Gem {sec_gem_attrs}/>'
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

    tree_version = str(tree_data.get("tree_version") or route.get("tree_version") or "1_0")

    spec_attrs = _build_attrs([
        ("ascendClassId", str(ascend_id)),
        ("ascendancyInternalId", asc_internal_id),
        ("classId", str(class_id)),
        ("classInternalId", class_name or ""),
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


def select_best_supports(
    main_skill_entry: dict[str, Any],
    dna_result: dict[str, Any],
    catalog: dict[str, Any],
    engine: Any = None,
    base_xml_builder: Callable[[list[dict[str, Any]]], str] | None = None,
    top_n: int = 5,
) -> list[dict[str, Any]]:
    """Select the best support gems for the main skill."""
    supports: list[dict[str, Any]] = catalog.get("supports") or []
    main_types = set(main_skill_entry.get("skill_types") or [])
    dna = dna_result.get("dna") or dna_result if isinstance(dna_result, dict) else {}
    dna_with_types = {**dna, "skill_types": list(main_types)}

    # Filter and score
    candidates: list[dict[str, Any]] = []
    seen_families: dict[str, dict[str, Any]] = {}

    for supp in supports:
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
                    seen_fam.add(fam_key)
                    merged = {
                        "name": cs.get("name") or nm,
                        "icon": cs.get("icon"),
                        "color": cs.get("color", 4),
                        "description": cs.get("description", ""),
                        "gem_family": fam_list,
                        "game_id": cs.get("game_id") or gid,
                        "variant_id": cs.get("variant_id", ""),
                        "granted_effect_id": cs.get("granted_effect_id") or eff,
                    }
                    dps_pct = round(_safe_float(row.get("dps_pct"), 0.0), 2)
                    verified.append(_make_support_result(merged, dps_pct, dps_pct, True))

                strong = [v for v in verified if _safe_float(v.get("dps_pct"), 0.0) > 0.5]
                chosen = strong[:top_n] if len(strong) >= top_n else verified[:top_n]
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
            picks = ("Magnified Area II", "Elemental Focus", "Lightning Infusion")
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
        base = "bow" if "bow" in reqs_low else ("crossbow" if "crossbow" in reqs_low else ("quarterstaff" if "quarterstaff" in reqs_low else ("spear" if "spear" in reqs_low else "mace")))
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
        if weapon_reqs and any("bow" in r.lower() for r in weapon_reqs):
            return ("quiver", [
                _m("% increased Attack Speed", "#% increased Attack Speed", 2.0),
                _m("+Level of Projectile Skills", "+# to Level of all Projectile Skills", 3.5),
                _m("% Crit Chance", "#% increased Critical Hit Chance", 1.6),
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
        mods = [
            _m("+Level of Spell Skills" if delivery == "spell" else "+Level of Attack Skills", "+# to Level of all Spell Skills" if delivery == "spell" else "# to Level of all Attack Skills", 4.0),
        ]
        if spirit_needed:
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
    league: str = "Conquerors of Wraeclast",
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

    # Synergistic uniques
    uniques: list[dict[str, Any]] = compiled_data.get("uniques") or []
    scored_uniques: list[tuple[float, dict[str, Any]]] = []
    for u in uniques:
        all_lines = list(u.get("implicits") or []) + list(u.get("explicits") or [])
        score = float(score_stat_lines(all_lines, stat_weights)["total"])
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

    # Recommended anoints
    raw_tree_nodes = (compiled_data.get("tree") or {}).get("nodes") or {}
    tree_nodes = list(raw_tree_nodes.values()) if isinstance(raw_tree_nodes, dict) else list(raw_tree_nodes)
    route_node_set = set(route_nodes or [])
    anoint_candidates: list[tuple[float, dict[str, Any]]] = []
    for node in tree_nodes:
        if not isinstance(node, dict):
            continue
        recipe = node.get("recipe")
        node_id = node.get("node_id") or node.get("id")
        if not recipe or node_id in route_node_set:
            continue
        # Check if it's a notable (has recipe)
        stats = node.get("stats") or node.get("mods") or []
        if isinstance(stats, list) and stats:
            score = float(score_stat_lines(stats, stat_weights)["total"])
            if score > 0:
                anoint_candidates.append((score, {
                    "node_id": node_id,
                    "name": node.get("name", node.get("label", "")),
                    "stats": stats,
                    "recipe": recipe,
                    "score": round(score, 2),
                }))

    anoint_candidates.sort(key=lambda x: x[0], reverse=True)
    recommended_anoints = [entry for _, entry in anoint_candidates[:3]]

    # Recommended runes (enriched with real economy icons)
    runes: list[dict[str, Any]] = compiled_data.get("runes") or []
    scored_runes: list[tuple[float, dict[str, Any]]] = []
    seen_rune_names: set[str] = set()
    for r in runes:
        r_name = (r.get("name") or "").strip()
        if r_name.lower() in seen_rune_names:
            continue
        stats = r.get("stats") or []
        score = float(score_stat_lines(stats, stat_weights)["total"])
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

    # 3. Build passive route
    route = build_passive_route(
        dna_result=kit_analysis,
        class_name=resolved_class or "",
        ascendancy=resolved_ascendancy or "",
        tree_data=tree_data,
        target_level=target_level,
        defense_pref=defense_pref,
        pinned_nodes=pinned_nodes,
        excluded_nodes=excluded_nodes,
    )

    # 4. Resolve FULL catalog entries (with skill_types, game_id, variant_id, granted_effect_id)
    by_name = catalog.get("by_name") or {}
    main_summary = kit_analysis.get("main_skill") or {}
    main_skill_entry = by_name.get(str(main_summary.get("name") or main_skill).strip().lower()) or main_summary
    secondary_entries: list[dict[str, Any]] = []
    for sec in kit_analysis.get("secondary_skills") or []:
        sec_name = str(sec.get("name") or "").strip().lower()
        secondary_entries.append(by_name.get(sec_name) or sec)
    dna_result = kit_analysis.get("dna") or kit_analysis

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

    # 5. Build initial XML & run PoB2 auto-optimization loop (eliminates point-neutral swaps!)
    final_xml = build_pob2_xml(
        class_name=resolved_class or "",
        ascendancy=resolved_ascendancy or "",
        level=target_level,
        main_skill_entry=main_skill_entry,
        support_entries=supports,
        secondary_entries=secondary_entries,
        route=route,
        tree_data=tree_data,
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
                )

            opt_mode = "defense" if defense_pref in ("es_ci", "life_armour") else "balanced"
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
                max_rounds=3,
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

    export_code = encode_pob2_code(final_xml)

    # 7. Build gear blueprint & secondary skill utility support links
    league = getattr(economy_index, "league", None) or "Conquerors of Wraeclast"
    route_nodes = route.get("allocated_nodes") or []
    spirit_budget = kit_analysis.get("spirit_budget") or {}
    spirit_needed = bool(
        int(spirit_budget.get("total_reserved") or 0) > 0
        or int(spirit_budget.get("deficit") or 0) > 0
    )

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
    secondary_links = _suggest_secondary_supports(secondary_entries, catalog)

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
