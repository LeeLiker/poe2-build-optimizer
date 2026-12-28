"""Official Path of Exile 2 Trade weighted-sum search URL builder."""

from __future__ import annotations

import json
from typing import Any
import urllib.parse

from backend.pob_data.affix_compiler import normalize_stat_template

_SLOT_TO_CATEGORY: dict[str, str] = {
    "Helmet": "armour.helmet",
    "Body Armour": "armour.chest",
    "Gloves": "armour.gloves",
    "Boots": "armour.boots",
    "Amulet": "accessory.amulet",
    "Ring 1": "accessory.ring",
    "Ring 2": "accessory.ring",
    "Belt": "accessory.belt",
}

_BASE_TYPE_TO_CATEGORY: dict[str, str] = {
    "wand": "weapon.wand",
    "staff": "weapon.staff",
    "sceptre": "weapon.sceptre",
    "bow": "weapon.bow",
    "crossbow": "weapon.crossbow",
    "mace": "weapon.onemace",
    "quarterstaff": "weapon.warstaff",
    "spear": "weapon.spear",
    "flail": "weapon.flail",
    "focus": "armour.focus",
    "shield": "armour.shield",
    "buckler": "armour.buckler",
    "quiver": "armour.quiver",
    "helmet": "armour.helmet",
    "body armour": "armour.chest",
    "gloves": "armour.gloves",
    "boots": "armour.boots",
    "amulet": "accessory.amulet",
    "ring": "accessory.ring",
    "belt": "accessory.belt",
}


def resolve_trade_category(slot: str, base_type: str | None = None) -> str | None:
    if base_type:
        bt = base_type.strip().lower()
        if bt in _BASE_TYPE_TO_CATEGORY:
            return _BASE_TYPE_TO_CATEGORY[bt]
    return _SLOT_TO_CATEGORY.get(slot)


def match_trade_stat_id(line: str, trade_stats: dict[str, str]) -> str | None:
    """Resolve a PoB2 mod line/template to an official PoE 2 trade stat ID."""
    norm = normalize_stat_template(line)
    if norm in trade_stats:
        return trade_stats[norm]
    # Try dropping optional leading `+`
    if norm.startswith("+") and norm[1:] in trade_stats:
        return trade_stats[norm[1:]]
    if not norm.startswith("+") and f"+{norm}" in trade_stats:
        return trade_stats[f"+{norm}"]
    return None


def build_trade_url(
    league: str,
    slot: str,
    target_mods: list[dict[str, Any]],
    trade_stats: dict[str, str],
    max_budget_div: float | None = None,
    base_type: str | None = None,
) -> dict[str, Any]:
    """Build an official PoE 2 Trade2 weighted-sum search URL from target mods."""
    filters: list[dict[str, Any]] = []
    matched_stats: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for mod in target_mods:
        line = str(mod.get("template") or mod.get("line") or "")
        weight = round(float(mod.get("weight", 1.0) or 1.0), 2)
        if weight <= 0 or not line:
            continue
        stat_id = match_trade_stat_id(line, trade_stats)
        if not stat_id or stat_id in seen_ids:
            continue
        seen_ids.add(stat_id)
        filters.append({"id": stat_id, "value": {"weight": weight}})
        matched_stats.append({"id": stat_id, "line": line, "weight": weight})

    type_filters: dict[str, Any] = {}
    category = resolve_trade_category(slot, base_type)
    if category:
        type_filters["category"] = {"option": category}

    trade_filters: dict[str, Any] = {}
    if max_budget_div and max_budget_div > 0:
        trade_filters["price"] = {"max": round(float(max_budget_div), 2), "option": "divine"}

    query_filters: dict[str, Any] = {}
    if type_filters:
        query_filters["type_filters"] = {"filters": type_filters}
    if trade_filters:
        query_filters["trade_filters"] = {"filters": trade_filters}

    query_obj: dict[str, Any] = {
        "query": {
            "status": {"option": "online"},
            "filters": query_filters,
        },
        "sort": {"price": "asc"},
    }
    if filters:
        query_obj["query"]["stats"] = [
            {
                "type": "weight",
                "filters": filters,
                "value": {"min": 1},
            }
        ]
        query_obj["sort"] = {"statgroup.0": "desc"}

    encoded_league = urllib.parse.quote(league or "Standard", safe="")
    encoded_q = urllib.parse.quote(json.dumps(query_obj, separators=(",", ":")), safe="")
    url = f"https://www.pathofexile.com/trade2/search/poe2/{encoded_league}?q={encoded_q}"
    return {
        "url": url,
        "matched_stats": matched_stats,
        "category": category,
        "query": query_obj,
    }
