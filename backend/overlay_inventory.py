"""PoE 2 Obsidian Gold Glass Overlay Inventory builder.

Combines:
1. Active PoB2 XML build items (auto-reloaded on file change via LiveSessionManager)
2. Manual in-game Ctrl+C Sync Gear / Mark Equipped overrides
3. Live poe.ninja artwork & currency strip
4. Upgrade Heatmap scoring (0-100) via Item Craft Coach affix grading
5. 12-slot Loot Tray (recently evaluated drops)
"""

from __future__ import annotations

from typing import Any

from backend.economy_studio.item_craft_coach import (
    _grade_mod,
    parse_clipboard_item,
    recommend_target_affixes,
)
from backend.pob_parser import parse_build

ALL_OVERLAY_SLOTS: tuple[str, ...] = (
    "Weapon 1",
    "Weapon 2",
    "Weapon 1 Swap",
    "Weapon 2 Swap",
    "Helmet",
    "Body Armour",
    "Gloves",
    "Boots",
    "Amulet",
    "Ring 1",
    "Ring 2",
    "Belt",
    "Flask 1",
    "Flask 2",
    "Charm 1",
    "Charm 2",
    "Charm 3",
)

MAIN_SCORED_SLOTS: tuple[str, ...] = (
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

_CHASE_UNIQUES = frozenset({"headhunter", "astramentis", "mageblood", "ingenuity", "kalandra's touch"})

_SLOT_ICONS: dict[str, str | None] = {
    "Weapon 1": "/api/pob-assets/icon_weapon.png",
    "Weapon 2": "/api/pob-assets/icon_shield.png",
    "Weapon 1 Swap": "/api/pob-assets/icon_weapon_swap.png",
    "Weapon 2 Swap": "/api/pob-assets/icon_shield_swap.png",
    "Helmet": "/api/pob-assets/icon_helmet.png",
    "Body Armour": "/api/pob-assets/icon_body_armour.png",
    "Gloves": "/api/pob-assets/icon_gloves.png",
    "Boots": "/api/pob-assets/icon_boots.png",
    "Amulet": "/api/pob-assets/icon_amulet.png",
    "Ring 1": "/api/pob-assets/icon_ring_left.png",
    "Ring 2": "/api/pob-assets/icon_ring_right.png",
    "Belt": "/api/pob-assets/icon_belt.png",
    "Flask 1": None,
    "Flask 2": None,
    "Charm 1": None,
    "Charm 2": None,
    "Charm 3": None,
}

# Lightweight parse cache keyed by (len(xml), hash(xml))
_XML_CACHE: dict[tuple[int, int], dict[str, Any]] = {}


def _parse_xml_cached(raw_xml: str) -> dict[str, Any] | None:
    if not raw_xml or "<PathOfBuilding" not in raw_xml:
        return None
    key = (len(raw_xml), hash(raw_xml))
    if key in _XML_CACHE:
        return _XML_CACHE[key]
    try:
        parsed = parse_build(raw_xml)
    except Exception:
        return None
    if len(_XML_CACHE) > 8:
        _XML_CACHE.clear()
    _XML_CACHE[key] = parsed
    return parsed


def _resolve_icon(slot: str, name: str, base_type: str, rarity: str, economy_index: Any) -> str | None:
    if rarity.lower() == "unique" and name and economy_index is not None:
        try:
            u = economy_index.get_unique_price(name, allow_corrupted=True)
            if u and u.get("icon"):
                return str(u["icon"])
        except Exception:
            pass
    bt_l = (base_type or "").lower()
    if slot in ("Weapon 1", "Weapon 1 Swap") and "bow" in bt_l:
        return "/api/pob-assets/icon_bow.png"
    if slot in ("Weapon 2", "Weapon 2 Swap") and "quiver" in bt_l:
        return "/api/pob-assets/icon_quiver.png"
    return _SLOT_ICONS.get(slot)


def _score_slot_item(
    slot: str,
    name: str,
    base_type: str,
    rarity: str,
    item_level: int,
    socket_count: int,
    explicits: list[str],
    corrupted: bool,
    affix_data: dict[str, Any] | None,
) -> tuple[int, str, bool, int, int, str]:
    """Return (score, band, is_bis, keeper_count, dead_count, upgrade_hint)."""
    if slot.startswith(("Flask", "Charm")):
        sc = 78 if rarity.lower() in ("magic", "unique", "rare") else 55
        band = "high" if sc >= 75 else "mid"
        hint = "Active utility slot" if sc >= 75 else "Upgrade to Magic/Unique utility"
        return (sc, band, False, 0, 0, hint)

    if name.strip().lower() in _CHASE_UNIQUES:
        return (96, "high", True, len(explicits), 0, "BiS chase unique")

    score_slot = "Weapon 1" if slot == "Weapon 1 Swap" else "Weapon 2" if slot == "Weapon 2 Swap" else "Ring 1" if slot == "Ring 2" else slot
    target_info = recommend_target_affixes(score_slot, "auto", base_type, affix_data)
    arch = target_info["archetype"]
    t_all = target_info["target_prefixes"] + target_info["target_suffixes"]

    keepers = 0
    useful = 0
    dead = 0
    for line in explicits:
        fake = {
            "text": line,
            "tier_label": "T1" if item_level >= 80 else "T2" if item_level >= 72 else "Mid",
            "fractured": False,
        }
        q = _grade_mod(fake, t_all, arch)
        if q == "keeper":
            keepers += 1
        elif q == "useful":
            useful += 1
        else:
            dead += 1

    base_score = 42.0 if rarity.lower() in ("rare", "unique") else 28.0
    score = base_score + keepers * 14.0 + useful * 6.0 - dead * 10.0
    if item_level >= 81:
        score += 10.0
    elif 0 < item_level < 65:
        score -= 10.0
    if socket_count >= 2:
        score += 5.0
    if rarity.lower() == "unique":
        score = max(score, 68.0)

    final_score = int(max(15, min(98, round(score))))
    band = "high" if final_score >= 80 else "mid" if final_score >= 50 else "low"
    is_bis = final_score >= 86

    if dead >= 2:
        hint = f"{dead} dead mods — prime upgrade target"
    elif dead == 1 and not corrupted and len(explicits) >= 5:
        hint = "1 dead mod — good Omen of Whittling candidate"
    elif 0 < item_level < 65:
        hint = f"Low base (ilvl {item_level}) — replace at endgame"
    elif final_score >= 82:
        hint = "Strong endgame piece"
    elif len(explicits) < 5 and not corrupted:
        hint = "Open affix slots — craftable with Omens"
    else:
        hint = "Mid-tier piece — room to upgrade"

    return (final_score, band, is_bis, keepers, dead, hint)


def _format_xml_item(
    slot: str,
    item: dict[str, Any],
    economy_index: Any,
    affix_data: dict[str, Any] | None,
) -> dict[str, Any]:
    rarity = str(item.get("rarity") or "RARE").title()
    name = str(item.get("name") or "")
    base_type = str(item.get("base_type") or "")
    ilvl = int(item.get("item_level") or 0)
    quality = int(item.get("quality") or 0)
    sockets = int(item.get("socket_count") or 0)
    runes = list(item.get("socketed_runes") or [])
    implicits = list(item.get("implicits") or [])
    explicits = list(item.get("explicits") or [])
    corrupted = bool(item.get("corrupted"))
    raw_text = str(item.get("raw_text") or "")

    # Convert PoB XML raw_text to clean Ctrl+C format for Craft Coach / Trade2 compatibility
    if raw_text and "Item Class:" not in raw_text:
        item_cls = slot
        hdr = [f"Item Class: {item_cls}", f"Rarity: {rarity}"]
        if name and name != base_type:
            hdr.append(name)
        if base_type:
            hdr.append(base_type)
        secs = ["\n".join(hdr)]
        if ilvl > 0:
            secs.append(f"Item Level: {ilvl}")
        if implicits:
            secs.append("\n".join(f"{ln} (implicit)" for ln in implicits))
        if explicits:
            secs.append("\n".join(explicits))
        if corrupted:
            secs.append("Corrupted")
        raw_text = "\n--------\n".join(secs) + "\n"

    sc, band, is_bis, keepers, dead, hint = _score_slot_item(
        slot, name, base_type, rarity, ilvl, sockets, explicits, corrupted, affix_data
    )
    return {
        "slot": slot,
        "name": name or base_type or slot,
        "base_type": base_type,
        "rarity": rarity,
        "item_level": ilvl,
        "quality": quality,
        "socket_count": sockets,
        "socketed_runes": runes,
        "implicits": implicits,
        "explicits": explicits,
        "corrupted": corrupted,
        "raw_text": raw_text,
        "is_override": False,
        "icon": _resolve_icon(slot, name, base_type, rarity, economy_index),
        "score": sc,
        "band": band,
        "is_bis": is_bis,
        "keeper_count": keepers,
        "dead_mod_count": dead,
        "upgrade_hint": hint,
    }


def _format_override_item(
    slot: str,
    raw_text: str,
    economy_index: Any,
    affix_data: dict[str, Any] | None,
) -> dict[str, Any]:
    parsed = parse_clipboard_item(raw_text, affix_data)
    rarity = str(parsed.get("rarity") or "Rare").title()
    name = str(parsed.get("name") or "")
    base_type = str(parsed.get("base_type") or "")
    ilvl = int(parsed.get("item_level") or 0)
    quality = int(parsed.get("quality") or 0)
    sockets = int(parsed.get("sockets") or 0)
    runes = list(parsed.get("rune_mods") or [])
    implicits = list(parsed.get("implicits") or [])
    explicits = list(parsed.get("explicit_mods") or [])
    corrupted = bool(parsed.get("corrupted"))

    sc, band, is_bis, keepers, dead, hint = _score_slot_item(
        slot, name, base_type, rarity, ilvl, sockets, explicits, corrupted, affix_data
    )
    return {
        "slot": slot,
        "name": name or base_type or slot,
        "base_type": base_type,
        "rarity": rarity,
        "item_level": ilvl,
        "quality": quality,
        "socket_count": sockets,
        "socketed_runes": runes,
        "implicits": implicits,
        "explicits": explicits,
        "corrupted": corrupted,
        "raw_text": raw_text,
        "is_override": True,
        "icon": _resolve_icon(slot, name, base_type, rarity, economy_index),
        "score": sc,
        "band": band,
        "is_bis": is_bis,
        "keeper_count": keepers,
        "dead_mod_count": dead,
        "upgrade_hint": hint,
    }


def build_overlay_inventory(
    live_session: Any,
    economy_index: Any,
    affix_data: dict[str, Any] | None = None,
    trade_stats: dict[str, str] | None = None,
    source: str = "live",
) -> dict[str, Any]:
    """Build 17-slot PoE 2 inventory payload with strict Live Char vs Ref Build separation."""
    inv_source = "build" if str(source or "").strip().lower() == "build" else "live"
    st = live_session.get_status() if live_session is not None else {}
    live_name = str(st.get("character_name") or "").strip()
    live_class = str(st.get("class_name") or "").strip()
    live_level = int(st.get("level") or 0)

    build_input = live_session.get_active_build_input() if live_session is not None else None
    parsed_build = _parse_xml_cached(build_input) if isinstance(build_input, str) else None
    xml_equipped = (parsed_build or {}).get("equipped_items") or {}
    pob_class = str((parsed_build or {}).get("class_name") or "").strip()
    pob_level = int((parsed_build or {}).get("level") or 0)

    if not parsed_build:
        pob_matches_live = False
    elif live_level > 0:
        lvl_ok = abs(pob_level - live_level) <= 15
        cls_ok = (not live_class) or (not pob_class) or (live_class.lower() == pob_class.lower())
        pob_matches_live = bool(lvl_ok and cls_ok)
    else:
        pob_matches_live = True

    is_mismatch = bool(parsed_build) and not pob_matches_live
    build_mismatch = {
        "is_mismatch": is_mismatch,
        "live_level": live_level,
        "live_class": live_class,
        "build_level": pob_level,
        "build_class": pob_class,
        "reason": (
            f"Reference build (Lv {pob_level} {pob_class}) does not match live character "
            f"{live_name or 'Exile'} (Lv {live_level} {live_class}) — kept separate from Live Char inventory."
            if is_mismatch
            else ""
        ),
    }

    if live_session is not None and hasattr(live_session, "get_character_gear"):
        char_gear = live_session.get_character_gear(live_name or None)
    else:
        char_gear = live_session.get_equipped_overrides() if live_session is not None else {}

    slots: dict[str, dict[str, Any] | None] = {}
    reference_targets: dict[str, dict[str, Any]] = {}
    synced_slot_count = 0

    for slot in ALL_OVERLAY_SLOTS:
        if slot in xml_equipped and isinstance(xml_equipped[slot], dict):
            xb = xml_equipped[slot]
            reference_targets[slot] = {
                "name": str(xb.get("name") or xb.get("base_type") or slot),
                "base_type": str(xb.get("base_type") or ""),
                "rarity": str(xb.get("rarity") or "RARE").title(),
                "item_level": int(xb.get("item_level") or 0),
            }

        if inv_source == "build":
            if slot in xml_equipped and isinstance(xml_equipped[slot], dict):
                slots[slot] = _format_xml_item(slot, xml_equipped[slot], economy_index, affix_data)
            else:
                slots[slot] = None
        else:
            # Live Char mode: ONLY show real synced character gear (plus XML ONLY if PoB matches live char!)
            if slot in char_gear and str(char_gear[slot]).strip():
                try:
                    slots[slot] = _format_override_item(slot, char_gear[slot], economy_index, affix_data)
                    if slot in MAIN_SCORED_SLOTS:
                        synced_slot_count += 1
                    continue
                except Exception:
                    pass
            if pob_matches_live and slot in xml_equipped and isinstance(xml_equipped[slot], dict):
                slots[slot] = _format_xml_item(slot, xml_equipped[slot], economy_index, affix_data)
            else:
                slots[slot] = None

    # Weakest slots (top 3 scored main gear slots)
    scored_list: list[dict[str, Any]] = []
    for slot in MAIN_SCORED_SLOTS:
        it = slots.get(slot)
        if it is None:
            scored_list.append({
                "slot": slot,
                "name": "Empty",
                "score": 0,
                "band": "low",
                "upgrade_hint": "Empty gear slot",
            })
        else:
            scored_list.append({
                "slot": slot,
                "name": it["name"],
                "score": it["score"],
                "band": it["band"],
                "upgrade_hint": it["upgrade_hint"],
            })
    scored_list.sort(key=lambda r: r["score"])
    weakest_slots = scored_list[:3]

    # Live currency strip
    currency_strip: list[dict[str, Any]] = []
    if economy_index is not None:
        for nm, short in (
            ("Divine Orb", "Div"),
            ("Exalted Orb", "Ex"),
            ("Chaos Orb", "Chaos"),
            ("Omen of Whittling", "Whittle"),
        ):
            pex = economy_index.get_price_ex(nm)
            pdiv = economy_index.get_price_div(nm)
            icon = economy_index.get_icon(nm)
            if pex is not None:
                currency_strip.append({
                    "name": nm,
                    "short": short,
                    "price_ex": round(float(pex), 1),
                    "price_div": round(float(pdiv or 0.0), 2),
                    "icon": icon,
                })

    has_swap = bool(slots.get("Weapon 1 Swap") or slots.get("Weapon 2 Swap"))
    char_info = {
        "name": str(st.get("character_name") or (parsed_build or {}).get("class_name") or "Exile"),
        "class_name": str(st.get("class_name") or (parsed_build or {}).get("class_name") or ""),
        "ascendancy": str((parsed_build or {}).get("ascendancy") or st.get("plan_ascendancy") or ""),
        "level": int(st.get("level") or (parsed_build or {}).get("level") or 0),
        "zone_name": str(st.get("zone_name") or ""),
        "act_label": str(st.get("act_label") or ""),
        "context_mode": str(st.get("context_mode") or "town_hideout"),
        "build_label": str(st.get("active_build_label") or "No active build"),
        "has_weapon_swap": has_swap,
    }

    return {
        "inventory_source": inv_source,
        "pob_matches_live": pob_matches_live,
        "build_mismatch": build_mismatch,
        "synced_slot_count": synced_slot_count,
        "reference_targets": reference_targets,
        "character": char_info,
        "slots": slots,
        "weakest_slots": weakest_slots,
        "loot_tray": live_session.get_loot_tray() if live_session is not None else [],
        "currency_strip": currency_strip,
        "override_slots": list(char_gear.keys()),
    }
