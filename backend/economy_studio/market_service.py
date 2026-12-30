"""
backend/economy_studio/market_service.py

Live Economy Market browser, Dynamic Craft Scanner, and Atlas Profit Planner.
Stdlib only — no external dependencies.
"""

from __future__ import annotations

from typing import Any

from backend.economy_studio.craft_ev import calc_craft_ev


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_snap(economy_index: Any) -> dict[str, Any]:
    """Safely extract the _snap dict from economy_index."""
    if economy_index is None:
        return {}
    snap = getattr(economy_index, "_snap", None)
    if isinstance(snap, dict):
        return snap
    return {}


def _get_rates(snap: dict[str, Any]) -> dict[str, float]:
    rates = snap.get("rates")
    if isinstance(rates, dict):
        return {
            "ex_per_div": float(rates.get("ex_per_div", 360.0) or 360.0),
            "chaos_per_div": float(rates.get("chaos_per_div", 1.0) or 1.0),
            "ex_per_chaos": float(rates.get("ex_per_chaos", 1.0) or 1.0),
        }
    return {"ex_per_div": 360.0, "chaos_per_div": 1.0, "ex_per_chaos": 1.0}


def _get_currency_prices(snap: dict[str, Any]) -> dict[str, dict[str, Any]]:
    cp = snap.get("currency_prices")
    if isinstance(cp, dict):
        return cp
    return {}


def _get_unique_prices(snap: dict[str, Any]) -> list[dict[str, Any]]:
    up = snap.get("unique_prices")
    if isinstance(up, list):
        return up
    return []


def _safe_price_ex(entry: Any, fallback: float = 0.0) -> float:
    """Extract price_ex from a currency_prices entry."""
    if isinstance(entry, dict):
        try:
            return float(entry.get("price_ex", entry.get("ex", fallback)) or fallback)
        except (TypeError, ValueError):
            return fallback
    try:
        return float(entry) if entry is not None else fallback
    except (TypeError, ValueError):
        return fallback


def _safe_price_div(entry: Any, fallback: float = 0.0) -> float:
    if isinstance(entry, dict):
        try:
            return float(entry.get("price_div", 0.0) or 0.0)
        except (TypeError, ValueError):
            return fallback
    return fallback


def _lookup_currency(
    currency_prices: dict[str, dict[str, Any]],
    names: tuple[str, ...],
    fallback: float = 0.0,
) -> tuple[str, float, float, str | None]:
    """
    Look up a currency item by trying multiple name variants.
    Returns (matched_name, price_ex, price_div, icon).
    """
    for name in names:
        entry = currency_prices.get(name)
        if entry is not None:
            pex = _safe_price_ex(entry, fallback)
            pdiv = _safe_price_div(entry, 0.0)
            icon = None
            if isinstance(entry, dict):
                icon = entry.get("icon")
            if pex > 0:
                return (name, pex, pdiv, icon)
    return (names[0], fallback, 0.0, None)


def _lookup_unique(
    unique_prices: list[dict[str, Any]],
    category: str = "",
    name_contains: str = "",
) -> list[dict[str, Any]]:
    """Filter unique_prices by category and/or name substring."""
    results: list[dict[str, Any]] = []
    for item in unique_prices:
        if not isinstance(item, dict):
            continue
        if category and item.get("category", "") != category:
            continue
        if name_contains and name_contains.lower() not in item.get("name", "").lower():
            continue
        results.append(item)
    return results


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


# ---------------------------------------------------------------------------
# 1. get_studio_overview
# ---------------------------------------------------------------------------

def get_studio_overview(economy_index: Any) -> dict[str, Any]:
    """
    Compute a high-level overview of the economy snapshot.

    Returns
    -------
    dict with league, rates, counts, category_summary, highlights.
    """
    snap = _get_snap(economy_index)
    rates = _get_rates(snap)
    currency_prices = _get_currency_prices(snap)
    unique_prices = _get_unique_prices(snap)

    # --- counts ---
    materials_count = len(currency_prices)
    uniques_count = len(unique_prices)

    # --- category summary from currency_prices ---
    cat_counts: dict[str, list[str]] = {}
    for name, entry in currency_prices.items():
        cat = "Unknown"
        if isinstance(entry, dict):
            cat = entry.get("category", "Unknown") or "Unknown"
        cat_counts.setdefault(cat, []).append(name)

    category_summary: list[dict[str, Any]] = []
    for cat, names in cat_counts.items():
        # Find top item by price_ex
        top_name = ""
        top_price = 0.0
        top_icon: str | None = None
        for n in names:
            entry = currency_prices.get(n, {})
            pex = _safe_price_ex(entry, 0.0)
            if pex > top_price:
                top_price = pex
                top_name = n
                if isinstance(entry, dict):
                    top_icon = entry.get("icon")
        category_summary.append({
            "category": cat,
            "count": len(names),
            "top_item": top_name,
            "top_price_ex": round(top_price, 2),
            "icon": top_icon,
        })

    category_summary.sort(key=lambda x: x["count"], reverse=True)

    # --- highlights ---
    highlight_names = [
        "Divine Orb",
        "Chaos Orb",
        "Mirror of Kalandra",
        "Hinekora's Lock",
        "Breachstone",
        "Concentrated Liquid Isolation",
        "Essence of Horror",
        "Uncut Skill Gem (Level 20)",
    ]

    highlights: list[dict[str, Any]] = []
    for hname in highlight_names:
        entry = currency_prices.get(hname)
        if entry is not None:
            pex = _safe_price_ex(entry, 0.0)
            pdiv = _safe_price_div(entry, 0.0)
            icon = None
            cat = ""
            if isinstance(entry, dict):
                icon = entry.get("icon")
                cat = entry.get("category", "")
            highlights.append({
                "name": hname,
                "category": cat,
                "price_ex": round(pex, 2),
                "price_div": round(pdiv, 4),
                "icon": icon,
            })

    return {
        "league": snap.get("league", ""),
        "rates": rates,
        "counts": {
            "materials": materials_count,
            "uniques": uniques_count,
            "categories": len(cat_counts),
        },
        "category_summary": category_summary,
        "highlights": highlights,
    }


# ---------------------------------------------------------------------------
# 2. list_materials
# ---------------------------------------------------------------------------

def list_materials(
    economy_index: Any,
    category: str = "all",
    query: str = "",
    sort_by: str = "price_desc",
    limit: int = 120,
) -> dict[str, Any]:
    """
    Browse and filter currency / material items from the economy snapshot.

    Returns
    -------
    dict with total, categories, items.
    """
    snap = _get_snap(economy_index)
    currency_prices = _get_currency_prices(snap)

    limit = max(1, min(int(limit), 300))
    query_lower = query.strip().lower()
    category_lower = category.strip().lower()

    # Collect all category names
    all_categories: set[str] = set()
    for name, entry in currency_prices.items():
        if isinstance(entry, dict):
            cat = entry.get("category", "")
            if cat:
                all_categories.add(cat)

    categories_list = sorted(all_categories)

    # Filter
    filtered: list[dict[str, Any]] = []
    for name, entry in currency_prices.items():
        if not isinstance(entry, dict):
            continue

        # Category filter
        if category_lower != "all":
            item_cat = entry.get("category", "").lower()
            if item_cat != category_lower:
                continue

        # Query filter
        if query_lower and query_lower not in name.lower():
            continue

        pex = _safe_price_ex(entry, 0.0)
        pdiv = _safe_price_div(entry, 0.0)
        volume_ex = 0.0
        if isinstance(entry, dict):
            try:
                volume_ex = float(entry.get("volume_ex", 0) or 0)
            except (TypeError, ValueError):
                volume_ex = 0.0

        filtered.append({
            "name": name,
            "category": entry.get("category", ""),
            "price_ex": round(pex, 2),
            "price_div": round(pdiv, 4),
            "volume_ex": round(volume_ex, 2),
            "icon": entry.get("icon"),
        })

    total_matching = len(filtered)

    # Sort
    sort_by_lower = sort_by.strip().lower()
    if sort_by_lower == "price_asc":
        filtered.sort(key=lambda x: x["price_ex"])
    elif sort_by_lower == "name":
        filtered.sort(key=lambda x: x["name"].lower())
    elif sort_by_lower == "volume_desc":
        filtered.sort(key=lambda x: x["volume_ex"], reverse=True)
    else:
        # Default: price_desc
        filtered.sort(key=lambda x: x["price_ex"], reverse=True)

    # Limit
    items = filtered[:limit]

    return {
        "total": total_matching,
        "categories": categories_list,
        "items": items,
    }


# ---------------------------------------------------------------------------
# 3. list_uniques
# ---------------------------------------------------------------------------

def list_uniques(
    economy_index: Any,
    category: str = "all",
    query: str = "",
    min_div: float = 0.0,
    max_div: float | None = None,
    sort_by: str = "price_desc",
    limit: int = 120,
) -> dict[str, Any]:
    """
    Browse and filter unique items from the economy snapshot.

    Returns
    -------
    dict with total, categories, items.
    """
    snap = _get_snap(economy_index)
    unique_prices = _get_unique_prices(snap)

    limit = max(1, min(int(limit), 300))
    query_lower = query.strip().lower()
    category_lower = category.strip().lower()

    # Collect categories
    all_categories: set[str] = set()
    for item in unique_prices:
        if isinstance(item, dict):
            cat = item.get("category", "")
            if cat:
                all_categories.add(cat)

    categories_list = sorted(all_categories)

    # Filter
    filtered: list[dict[str, Any]] = []
    for item in unique_prices:
        if not isinstance(item, dict):
            continue

        # Category filter
        if category_lower != "all":
            item_cat = item.get("category", "").lower()
            if item_cat != category_lower:
                continue

        # Query filter
        if query_lower and query_lower not in item.get("name", "").lower():
            continue

        pex = 0.0
        try:
            pex = float(item.get("price_ex", 0) or 0)
        except (TypeError, ValueError):
            pex = 0.0

        ex_per_div = float(_get_rates(snap).get("ex_per_div") or 0.0)
        pdiv = 0.0
        if pex > 0 and ex_per_div > 0:
            pdiv = pex / ex_per_div
        else:
            try:
                pdiv = float(item.get("price_div", 0) or 0)
            except (TypeError, ValueError):
                pdiv = 0.0

        # min_div filter
        if pdiv < min_div:
            continue

        # max_div filter
        if max_div is not None and pdiv > max_div:
            continue

        listing_count = 0
        try:
            listing_count = int(item.get("listing_count", 0) or 0)
        except (TypeError, ValueError):
            listing_count = 0

        change_pct = 0.0
        try:
            change_pct = float(item.get("change_pct", 0) or 0)
        except (TypeError, ValueError):
            change_pct = 0.0

        filtered.append({
            "name": item.get("name", ""),
            "base_type": item.get("base_type", ""),
            "category": item.get("category", ""),
            "price_ex": round(pex, 2),
            "price_div": round(pdiv, 4),
            "listing_count": listing_count,
            "corrupted": bool(item.get("corrupted", False)),
            "change_pct": round(change_pct, 2),
            "icon": item.get("icon"),
        })

    total_matching = len(filtered)

    # Sort
    sort_by_lower = sort_by.strip().lower()
    if sort_by_lower == "price_asc":
        filtered.sort(key=lambda x: x["price_ex"])
    elif sort_by_lower == "listings_desc":
        filtered.sort(key=lambda x: x["listing_count"], reverse=True)
    elif sort_by_lower == "change_desc":
        filtered.sort(key=lambda x: x["change_pct"], reverse=True)
    else:
        # Default: price_desc
        filtered.sort(key=lambda x: x["price_ex"], reverse=True)

    items = filtered[:limit]

    return {
        "total": total_matching,
        "categories": categories_list,
        "items": items,
    }


# ---------------------------------------------------------------------------
# 4. scan_profitable_crafts
# ---------------------------------------------------------------------------

def scan_profitable_crafts(
    economy_index: Any,
    fee_rate: float = 0.02,
    sort_by: str = "profit_desc",
    spread_rate: float = 0.0,
    batch_size: int = 1,
    budget_div: float = 0.0,
    custom_recipes: list[dict[str, Any]] | None = None,
    watchlist: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """
    Dynamically construct authentic PoE 2 crafting / reforging / arbitrage routes
    priced from live economy data, with liquidity, div/hr, Alva limits, batch risk,
    custom user recipes, watchlist status, and closed-loop bridges.
    """
    snap = _get_snap(economy_index)
    currency_prices = _get_currency_prices(snap)
    unique_prices = _get_unique_prices(snap)
    rates = _get_rates(snap)
    ex_per_div = rates.get("ex_per_div", 360.0)
    eff_fee = min(0.5, max(0.0, float(fee_rate or 0.0) + max(0.0, float(spread_rate or 0.0))))
    wl_map = watchlist or {}

    _ATLAS_CAT_MAP: dict[str, tuple[str, str]] = {
        "Breach": ("breach_juicing", "Self-Farm in Breach"),
        "Delirium": ("delirium_emotions", "Self-Farm in Delirium"),
        "Ritual": ("ritual_omens", "Self-Farm in Ritual"),
        "Essences": ("expedition_essence", "Self-Farm in Essence/Exp."),
        "UncutGems": ("citadel_boss_rush", "Self-Farm in Citadel Rush"),
    }

    def _cp(name: str, fallback: float = 0.0) -> float:
        entry = currency_prices.get(name)
        if entry is not None:
            p = _safe_price_ex(entry, fallback)
            if p > 0:
                return p
        return fallback

    unique_icon_map: dict[str, str] = {}
    unique_by_name: dict[str, dict[str, Any]] = {}
    for item in unique_prices:
        if not isinstance(item, dict):
            continue
        nm = str(item.get("name") or "").strip().lower()
        if not nm:
            continue
        if item.get("icon") and nm not in unique_icon_map:
            unique_icon_map[nm] = str(item["icon"])
        # Keep highest-priced non-corrupted listing if available
        prev = unique_by_name.get(nm)
        if prev is None or (prev.get("corrupted") and not item.get("corrupted")):
            unique_by_name[nm] = item

    def _icon_of(name: str, fallback: str | None = None) -> str | None:
        entry = currency_prices.get(name)
        if isinstance(entry, dict) and entry.get("icon"):
            return str(entry["icon"])
        low = name.strip().lower()
        if low in unique_icon_map:
            return unique_icon_map[low]
        if fallback:
            return fallback
        if "belt" in low:
            return "/api/pob-assets/icon_belt.png"
        if "amulet" in low:
            return "/api/pob-assets/icon_amulet.png"
        if "ring" in low:
            return "/api/pob-assets/icon_ring_left.png"
        if "body" in low or "helm" in low or "caster" in low:
            return "/api/pob-assets/icon_body_armour.png"
        if "weapon" in low or "rare" in low:
            return "/api/pob-assets/icon_weapon.png"
        return None

    def _append_route(
        route_id: str,
        name: str,
        category: str,
        risk_level: str,
        inputs: list[dict[str, Any]],
        outcomes: list[dict[str, Any]],
        steps: list[str],
        math_note: str,
        verification_tier: str = "estimate",
        data_source: str = "poe.ninja live + market estimate",
        expected_attempts: float | None = None,
        break_even_ex: float | None = None,
        cycle_sec: float = 10.0,
        atlas_farm_id: str | None = None,
        coach_sample_id: str | None = None,
        is_custom: bool = False,
    ) -> None:
        ev = calc_craft_ev(inputs, outcomes, fee_rate=eff_fee)
        roi_pct = float(ev["roi_pct"])
        if break_even_ex is None:
            be_ex = round(ev["total_cost_ex"] / max(1e-6, 1.0 - eff_fee), 2)
        else:
            be_ex = round(float(break_even_ex), 2)
        be_div = round(be_ex / ex_per_div, 4) if ex_per_div > 0 else 0.0
        total_inv_ex = (
            round(ev["total_cost_ex"] * expected_attempts, 2)
            if expected_attempts and expected_attempts > 1.0
            else ev["total_cost_ex"]
        )
        if roi_pct >= 3.0:
            verdict = "PROFITABLE"
        elif roi_pct >= -3.0:
            verdict = "BREAK-EVEN"
        else:
            verdict = "LOSS — BUY INSTEAD"

        # Liquidity from live currency_prices volume_ex / unique listing_count
        vol_candidates: list[float] = []
        listing_candidates: list[int] = []
        for entry_io in list(inputs) + list(outcomes):
            io_nm = str(entry_io.get("name") or "")
            cp_entry = currency_prices.get(io_nm)
            if isinstance(cp_entry, dict):
                v = float(cp_entry.get("volume_ex") or 0.0)
                if v > 0:
                    vol_candidates.append(v)
            u_entry = unique_by_name.get(io_nm.strip().lower())
            if isinstance(u_entry, dict):
                listing_candidates.append(int(u_entry.get("listing_count") or 0))
        min_vol_ex = round(min(vol_candidates), 0) if vol_candidates else 0.0
        min_listings = min(listing_candidates) if listing_candidates else 0
        if min_vol_ex >= 50_000 or min_listings >= 50:
            liquidity_tier = "High"
        elif min_vol_ex >= 5_000 or min_listings >= 15:
            liquidity_tier = "Medium"
        else:
            liquidity_tier = "Thin"

        # Time-adjusted Div/hr
        eff_cycle = max(2.0, float(cycle_sec or 10.0))
        crafts_per_hour = min(900.0, round(3600.0 / eff_cycle, 1))
        div_per_hour = round((ev["net_profit_ex"] * crafts_per_hour) / ex_per_div, 2) if ex_per_div > 0 else 0.0

        # Alva Exchange Limits (Max Buy unit price for inputs[0], Min Sell break-even)
        max_buy_ex = 0.0
        if inputs:
            in0 = inputs[0]
            q0 = float(in0.get("qty") or 1.0)
            other_cost = max(0.0, ev["total_cost_ex"] - q0 * float(in0.get("price_ex") or 0.0))
            if q0 > 0:
                max_buy_ex = round(max(0.0, (ev["expected_value_ex"] * (1.0 - eff_fee) - other_cost) / q0), 2)
        min_sell_ex = be_ex

        # Capital / Batch & Binomial 0-hit ruin risk
        if budget_div and budget_div > 0 and ev["total_cost_ex"] > 0:
            b_runs = max(1, int((float(budget_div) * ex_per_div) // ev["total_cost_ex"]))
        else:
            b_runs = max(1, min(1000, int(batch_size or 1)))
        batch_cost_div = round((ev["total_cost_ex"] * b_runs) / ex_per_div, 2) if ex_per_div > 0 else 0.0
        batch_net_profit_div = round((ev["net_profit_ex"] * b_runs) / ex_per_div, 2) if ex_per_div > 0 else 0.0
        batch_minutes = round((b_runs * eff_cycle) / 60.0, 1)
        if expected_attempts and expected_attempts > 1.0:
            p_hit = min(1.0, max(0.0, 1.0 / float(expected_attempts)))
            raw_zhr = ((1.0 - p_hit) ** b_runs) * 100.0
            zero_hit_risk_pct = min(99.99, round(raw_zhr, 2)) if p_hit > 0 else 100.0
        else:
            zero_hit_risk_pct = 0.0

        # Closed-loop links
        if atlas_farm_id:
            atlas_link = {"strategy_id": atlas_farm_id, "label": "Self-Farm in Atlas"}
        elif category in _ATLAS_CAT_MAP:
            sid, slbl = _ATLAS_CAT_MAP[category]
            atlas_link = {"strategy_id": sid, "label": slbl}
        else:
            atlas_link = None

        c_sample = coach_sample_id
        if c_sample is None:
            if route_id == "ritual_omen_whittling_craft":
                c_sample = "rare_5mod_whittling_ring"
            elif route_id == "essence_horror_slam":
                c_sample = "rare_4mod_es_chest"

        routes.append({
            "id": route_id,
            "name": name,
            "category": category,
            "risk_level": risk_level,
            "verification_tier": verification_tier,
            "verdict": verdict,
            "break_even_ex": be_ex,
            "break_even_div": be_div,
            "expected_attempts": round(float(expected_attempts), 1) if expected_attempts is not None else 1.0,
            "total_investment_ex": total_inv_ex,
            "data_source": data_source,
            "liquidity_tier": liquidity_tier,
            "min_volume_ex": min_vol_ex,
            "cycle_sec": eff_cycle,
            "crafts_per_hour": crafts_per_hour,
            "div_per_hour": div_per_hour,
            "max_buy_ex": max_buy_ex,
            "min_sell_ex": min_sell_ex,
            "batch_runs": b_runs,
            "batch_cost_div": batch_cost_div,
            "batch_net_profit_div": batch_net_profit_div,
            "batch_minutes": batch_minutes,
            "zero_hit_risk_pct": zero_hit_risk_pct,
            "atlas_farm_link": atlas_link,
            "coach_sample_id": c_sample,
            "is_custom": is_custom,
            "watched": route_id in wl_map,
            "total_cost_ex": ev["total_cost_ex"],
            "expected_value_ex": ev["expected_value_ex"],
            "net_profit_ex": ev["net_profit_ex"],
            "warnings": ev["warnings"],
            "total_cost_div": round(ev["total_cost_ex"] / ex_per_div, 4) if ex_per_div > 0 else 0.0,
            "net_profit_div": round(ev["net_profit_ex"] / ex_per_div, 4) if ex_per_div > 0 else 0.0,
            "roi_pct": ev["roi_pct"],
            "inputs": inputs,
            "outcomes": outcomes,
            "steps": steps,
            "math_note": math_note,
            "ev": ev,
        })

    def _bucket_outcomes(
        items: list[tuple[str, float]],
        high_thresh: float,
        mid_thresh: float,
        high_label: str,
        mid_label: str,
        low_label: str,
        fallback_icon: str | None,
        tier_weights: tuple[float, float, float] | None = None,
    ) -> tuple[list[dict[str, Any]], float]:
        """Build 1-3 exact bucket outcomes whose probs sum to exactly 1.0."""
        n_total = len(items)
        if n_total == 0:
            return ([], 0.0)
        high = [(n, p) for n, p in items if p >= high_thresh]
        mid = [(n, p) for n, p in items if mid_thresh <= p < high_thresh]
        low = [(n, p) for n, p in items if p < mid_thresh]
        w_high, w_mid, w_low = tier_weights if tier_weights else (len(high), len(mid), len(low))
        raw_buckets = [
            (high_label, high, float(w_high)),
            (mid_label, mid, float(w_mid)),
            (low_label, low, float(w_low)),
        ]
        non_empty = [(lbl, b, w) for lbl, b, w in raw_buckets if b and w > 0]
        total_w = sum(w for _, _, w in non_empty)
        outcomes_out: list[dict[str, Any]] = []
        running_prob = 0.0
        weighted_ev = 0.0
        for idx, (lbl, b, w) in enumerate(non_empty):
            avg_p = sum(p for _, p in b) / len(b)
            rep_name = max(b, key=lambda t: t[1])[0]
            if idx == len(non_empty) - 1:
                prob = round(max(0.0, 1.0 - running_prob), 6)
            else:
                prob = round(w / total_w, 6)
                running_prob += prob
            weighted_ev += prob * avg_p
            outcomes_out.append({
                "name": f"{lbl} ({len(b)}/{n_total})",
                "prob": prob,
                "value_ex": round(avg_p, 2),
                "icon": _icon_of(rep_name, fallback_icon),
            })
        return (outcomes_out, weighted_ev)

    # Live prices
    breach_splinter = _cp("Breach Splinter", 0.0)
    breachstone_price = _cp("Breachstone", 0.0)

    uncut_gem20 = _cp("Uncut Skill Gem (Level 20)", 0.0)
    uncut_spirit_gem = _cp("Uncut Spirit Gem (Level 20)", 0.0)
    gemcutter_prism = _cp("Gemcutter's Prism", 4.0)
    vaal_orb = _cp("Vaal Orb", 4.5)

    essence_horror = _cp("Essence of Horror", 0.0)
    exalted_orb = _cp("Exalted Orb", 1.0)
    chaos_orb = _cp("Chaos Orb", 15.5)
    orb_of_chance = _cp("Orb of Chance", 0.0)

    # Real PoE 2 item-crafting Omens (NEVER Waystone/Map omens like Omen of Chaotic Rarity)
    omen_whittling = _cp("Omen of Whittling", 0.0)
    omen_dextral = _cp("Omen of Dextral Exaltation", 0.0)

    routes: list[dict[str, Any]] = []

    # =======================================================================
    # GROUP A — 100% Deterministic Market Arbitrage
    # =======================================================================

    # --- Routes 1 & 2: Deterministic PoE 2 Reforging Bench (3-to-1 Liquid Emotions) ---
    emotion_ladder = [
        "Diluted Liquid Ire",
        "Diluted Liquid Guilt",
        "Diluted Liquid Greed",
        "Liquid Paranoia",
        "Liquid Envy",
        "Liquid Disgust",
        "Liquid Despair",
        "Concentrated Liquid Fear",
        "Concentrated Liquid Suffering",
        "Concentrated Liquid Isolation",
    ]
    ladder_pairs: list[tuple[str, float, str, float, float]] = []
    for i in range(len(emotion_ladder) - 1):
        low_n, high_n = emotion_ladder[i], emotion_ladder[i + 1]
        low_p, high_p = _cp(low_n, 0.0), _cp(high_n, 0.0)
        if low_p > 0 and high_p > 0:
            roi = (high_p * (1.0 - fee_rate) - 3.0 * low_p) / (3.0 * low_p)
            ladder_pairs.append((low_n, low_p, high_n, high_p, roi))
    ladder_pairs.sort(key=lambda t: t[4], reverse=True)
    for idx, (low_n, low_p, high_n, high_p, _) in enumerate(ladder_pairs[:2]):
        _append_route(
            route_id=f"delirium_reforge_3to1_{idx + 1}",
            name=f"Reforge 3× {low_n} → {high_n}",
            category="Delirium",
            risk_level="Low",
            inputs=[{"name": low_n, "qty": 3, "price_ex": low_p, "icon": _icon_of(low_n)}],
            outcomes=[{"name": high_n, "prob": 1.0, "value_ex": high_p, "icon": _icon_of(high_n)}],
            steps=[
                f"Buy 3× {low_n} ({low_p:.2f} ex each) from the Currency Exchange.",
                f"Combine all 3 in the Reforging Bench for a guaranteed 1× {high_n}.",
                f"List {high_n} for ~{high_p:.1f} ex (net of {fee_rate * 100:.1f}% exchange fee).",
            ],
            math_note=(
                f"100% deterministic 3:1 Reforging Bench: EV = 1.0 × {high_p:.2f} ex "
                f"vs Cost = 3 × {low_p:.2f} ex = {3.0 * low_p:.2f} ex."
            ),
            verification_tier="deterministic",
            data_source="poe.ninja live (100% deterministic)",
            expected_attempts=1.0,
        )

    # --- Route 3: Breach Splinter → Breachstone (300:1 deterministic) ---
    if breach_splinter > 0 and breachstone_price > 0:
        _append_route(
            route_id="breach_splinter_to_stone",
            name="Assemble Breachstone (300× Splinters)",
            category="Breach",
            risk_level="Low",
            inputs=[{"name": "Breach Splinter", "qty": 300, "price_ex": breach_splinter, "icon": _icon_of("Breach Splinter")}],
            outcomes=[{"name": "Breachstone", "prob": 1.0, "value_ex": breachstone_price, "icon": _icon_of("Breachstone")}],
            steps=[
                f"Accumulate 300× Breach Splinter (~{breach_splinter:.2f} ex each) via drops or bulk buy.",
                "Right-click the full stack to assemble 1× Breachstone (100% deterministic).",
                f"Sell the Breachstone (~{breachstone_price:.1f} ex) or run Xesht.",
            ],
            math_note=(
                f"100% deterministic 300:1 stack assembly: EV = {breachstone_price:.2f} ex "
                f"vs Cost = 300 × {breach_splinter:.2f} ex = {300.0 * breach_splinter:.2f} ex."
            ),
            verification_tier="deterministic",
            data_source="poe.ninja live (100% deterministic)",
            expected_attempts=1.0,
        )

    # --- Route 4: Best Live 3:1 Rune Reforging Bench Pair (Lesser → Normal) ---
    rune_pairs: list[tuple[str, float, str, float, float]] = []
    for r_name, r_entry in currency_prices.items():
        if not isinstance(r_entry, dict) or r_entry.get("category") != "Runes":
            continue
        if r_name.startswith(("Lesser ", "Greater ", "Perfect ")):
            continue
        lesser_name = f"Lesser {r_name}"
        low_p = _cp(lesser_name, 0.0)
        high_p = _cp(r_name, 0.0)
        if low_p > 0 and high_p > 0:
            roi = (high_p * (1.0 - fee_rate) - 3.0 * low_p) / (3.0 * low_p)
            rune_pairs.append((lesser_name, low_p, r_name, high_p, roi))
    if rune_pairs:
        rune_pairs.sort(key=lambda t: t[4], reverse=True)
        low_n, low_p, high_n, high_p, _ = rune_pairs[0]
        _append_route(
            route_id="rune_reforge_3to1_best",
            name=f"Reforge 3× {low_n} → {high_n}",
            category="Runes",
            risk_level="Low",
            inputs=[{"name": low_n, "qty": 3, "price_ex": low_p, "icon": _icon_of(low_n)}],
            outcomes=[{"name": high_n, "prob": 1.0, "value_ex": high_p, "icon": _icon_of(high_n)}],
            steps=[
                f"Buy 3× {low_n} ({low_p:.2f} ex each) from the Currency Exchange.",
                f"Combine all 3 in the Reforging Bench for a guaranteed 1× {high_n}.",
                f"Sell {high_n} (~{high_p:.2f} ex). Scanned across {len(rune_pairs)} live Lesser→Normal Rune pairs.",
            ],
            math_note=(
                f"100% deterministic 3:1 Reforging Bench (best of {len(rune_pairs)} live Rune pairs): "
                f"EV = {high_p:.2f} ex vs Cost = 3 × {low_p:.2f} ex = {3.0 * low_p:.2f} ex. "
                "Note: Greater→Perfect Runes are NOT 3:1 in PoE 2."
            ),
            verification_tier="deterministic",
            data_source="poe.ninja live (100% deterministic)",
            expected_attempts=1.0,
        )

    # =======================================================================
    # GROUP B — Empirical PoE 2 Mechanics & Community Odds
    # =======================================================================

    # --- Route 5: 3:1 Catalyst Reroll (Real PoE 2 Reforging Bench mechanic!) ---
    non_refined_catalysts = sorted(
        (
            (n, _safe_price_ex(e, 0.0))
            for n, e in currency_prices.items()
            if isinstance(e, dict)
            and "catalyst" in n.lower()
            and "refined" not in n.lower()
            and _safe_price_ex(e, 0.0) > 0
        ),
        key=lambda t: t[1],
    )
    if len(non_refined_catalysts) >= 4:
        cheapest_cat, cheapest_cat_p = non_refined_catalysts[0]
        other_cats = non_refined_catalysts[1:]
        cat_outcomes, cat_weighted_ev = _bucket_outcomes(
            other_cats,
            high_thresh=28.0,
            mid_thresh=12.0,
            high_label="Top Catalysts (Reaver/Sibilant)",
            mid_label="Mid Catalysts",
            low_label="Low Catalysts",
            fallback_icon=_icon_of(cheapest_cat),
            tier_weights=(0.10, 0.30, 0.60),
        )
        if cat_outcomes:
            _append_route(
                route_id="breach_catalyst_reroll_3to1",
                name=f"Reforge 3× {cheapest_cat} → Random Catalyst",
                category="Breach",
                risk_level="Medium",
                inputs=[{"name": cheapest_cat, "qty": 3, "price_ex": cheapest_cat_p, "icon": _icon_of(cheapest_cat)}],
                outcomes=cat_outcomes,
                steps=[
                    f"Buy 3× cheapest non-Refined Catalyst ({cheapest_cat} at {cheapest_cat_p:.2f} ex each).",
                    "Combine all 3 in the Reforging Bench to roll 1× random OTHER non-Refined Catalyst.",
                    "Keep/sell high-tier hits (Reaver, Sibilant, Xoph's); recycle cheaper hits back in.",
                ],
                math_note=(
                    f"Real PoE 2 3:1 Catalyst mechanic (NOT Refined upgrade!): conservative rarity-weighted EV "
                    f"(10% top / 30% mid / 60% low) across {len(other_cats)} live catalysts = {cat_weighted_ev:.2f} ex "
                    f"vs Cost = {3.0 * cheapest_cat_p:.2f} ex."
                ),
                verification_tier="empirical",
                data_source="poe.ninja live + PoE2Wiki 3:1 mechanic (rarity-weighted)",
                expected_attempts=10.0,
            )

    # --- Route 6: 3:1 Lesser Essence Reroll (Real PoE 2 Reforging Bench mechanic!) ---
    lesser_essences = sorted(
        (
            (n, _safe_price_ex(e, 0.0))
            for n, e in currency_prices.items()
            if isinstance(e, dict)
            and e.get("category") == "Essences"
            and n.startswith("Lesser Essence of ")
            and _safe_price_ex(e, 0.0) > 0
        ),
        key=lambda t: t[1],
    )
    if len(lesser_essences) >= 4:
        cheapest_ess, cheapest_ess_p = lesser_essences[0]
        other_ess = lesser_essences[1:]
        ess_prices_sorted = sorted(p for _, p in other_ess)
        p_high = ess_prices_sorted[max(0, int(len(ess_prices_sorted) * 0.75))]
        p_mid = ess_prices_sorted[max(0, int(len(ess_prices_sorted) * 0.35))]
        ess_outcomes, ess_weighted_ev = _bucket_outcomes(
            other_ess,
            high_thresh=max(p_high, 1.0),
            mid_thresh=max(p_mid, 0.5),
            high_label="High Lesser Essences",
            mid_label="Mid Lesser Essences",
            low_label="Low Lesser Essences",
            fallback_icon=_icon_of(cheapest_ess),
            tier_weights=(0.03, 0.22, 0.75),
        )
        if ess_outcomes:
            _append_route(
                route_id="essence_lesser_reroll_3to1",
                name=f"Reforge 3× {cheapest_ess} → Random Essence",
                category="Essences",
                risk_level="Medium",
                inputs=[{"name": cheapest_ess, "qty": 3, "price_ex": cheapest_ess_p, "icon": _icon_of(cheapest_ess)}],
                outcomes=ess_outcomes,
                steps=[
                    f"Buy 3× cheapest Lesser Essence ({cheapest_ess} at {cheapest_ess_p:.2f} ex each).",
                    "Combine all 3 in the Reforging Bench for 1× random same-tier Lesser Essence (with rare tier upgrade chance).",
                    "Sell high-demand hits and recycle low rolls.",
                ],
                math_note=(
                    f"Real PoE 2 3:1 Essence reroll across {len(other_ess)} live Lesser Essences: "
                    f"honest rarity-weighted EV (3% rare / 22% mid / 75% common) = {ess_weighted_ev:.2f} ex "
                    f"vs Cost = {3.0 * cheapest_ess_p:.2f} ex."
                ),
                verification_tier="empirical",
                data_source="poe.ninja live + PoE2Wiki 3:1 mechanic (rarity-weighted)",
                expected_attempts=33.33,
            )

    # --- Route 7: Uncut Skill Gem Lv20 Quality + Vaal Orb (NO fake +1 socket!) ---
    if uncut_gem20 > 0:
        gem_icon = _icon_of("Uncut Skill Gem (Level 20)")
        skill_inputs = [
            {"name": "Uncut Skill Gem (Level 20)", "qty": 1, "price_ex": uncut_gem20, "icon": gem_icon},
            {"name": "Gemcutter's Prism", "qty": 4, "price_ex": gemcutter_prism, "icon": _icon_of("Gemcutter's Prism")},
            {"name": "Vaal Orb", "qty": 1, "price_ex": vaal_orb, "icon": _icon_of("Vaal Orb")},
        ]
        skill_cost = uncut_gem20 + 4.0 * gemcutter_prism + vaal_orb
        skill_outcomes = [
            {"name": "Lv21 (+1 Level)", "prob": 0.125, "value_ex": round(uncut_gem20 * 2.25, 2), "icon": gem_icon},
            {"name": "23% Quality (+Q)", "prob": 0.125, "value_ex": round(uncut_gem20 * 1.15, 2), "icon": gem_icon},
            {"name": "No Change (Corrupted Lv20)", "prob": 0.50, "value_ex": round(uncut_gem20 * 0.78, 2), "icon": gem_icon},
            {"name": "Lv19 / -Quality Brick", "prob": 0.25, "value_ex": round(uncut_gem20 * 0.35, 2), "icon": gem_icon},
        ]
        other_ev = sum(o["prob"] * o["value_ex"] for o in skill_outcomes[1:])
        be_lv21 = max(0.0, (skill_cost / max(1e-6, 1.0 - fee_rate) - other_ev) / 0.125)
        _append_route(
            route_id="uncut_gem20_vaal_gamble",
            name="Lv20 Skill Gem: 20% Quality + Vaal Orb",
            category="UncutGems",
            risk_level="High",
            inputs=skill_inputs,
            outcomes=skill_outcomes,
            steps=[
                "Cut a high-demand meta skill (e.g. Lightning Arrow, Spark, Ice Nova) from Uncut Skill Gem Lv20.",
                "Apply 4× Gemcutter's Prism to reach 20% Quality (+5% each in PoE 2).",
                "Apply 1× Vaal Orb targeting +1 Level (Lv21) or +Quality (up to 23%). Gems use Jeweller's Orbs for sockets — NOT Vaal Orbs.",
            ],
            math_note=(
                f"Real PoE 2 Vaal Gem odds (Maxroll/PoE2Wiki): 12.5% Lv21, 12.5% +Quality, 50% unchanged, 25% Lv19/-Q brick. "
                f"Break-even requires Lv21 skill gem to sell for >= {be_lv21:,.0f} ex ({be_lv21 / ex_per_div:.2f} div)."
            ),
            verification_tier="empirical",
            data_source="poe.ninja live + Maxroll/PoE2Wiki Vaal odds",
            expected_attempts=8.0,
            break_even_ex=be_lv21,
        )

    # --- Route 8: Uncut Spirit Gem Lv20 Corruption (NO fake +1 socket!) ---
    if uncut_spirit_gem > 0:
        sp_icon = _icon_of("Uncut Spirit Gem (Level 20)")
        sp_inputs = [
            {"name": "Uncut Spirit Gem (Level 20)", "qty": 1, "price_ex": uncut_spirit_gem, "icon": sp_icon},
            {"name": "Gemcutter's Prism", "qty": 4, "price_ex": gemcutter_prism, "icon": _icon_of("Gemcutter's Prism")},
            {"name": "Vaal Orb", "qty": 1, "price_ex": vaal_orb, "icon": _icon_of("Vaal Orb")},
        ]
        sp_cost = uncut_spirit_gem + 4.0 * gemcutter_prism + vaal_orb
        sp_outcomes = [
            {"name": "Lv21 (+1 Level)", "prob": 0.125, "value_ex": round(uncut_spirit_gem * 2.15, 2), "icon": sp_icon},
            {"name": "23% Quality (+Q)", "prob": 0.125, "value_ex": round(uncut_spirit_gem * 1.12, 2), "icon": sp_icon},
            {"name": "No Change (Corrupted Lv20)", "prob": 0.50, "value_ex": round(uncut_spirit_gem * 0.75, 2), "icon": sp_icon},
            {"name": "Lv19 / -Quality Brick", "prob": 0.25, "value_ex": round(uncut_spirit_gem * 0.32, 2), "icon": sp_icon},
        ]
        sp_other_ev = sum(o["prob"] * o["value_ex"] for o in sp_outcomes[1:])
        be_sp_lv21 = max(0.0, (sp_cost / max(1e-6, 1.0 - fee_rate) - sp_other_ev) / 0.125)
        _append_route(
            route_id="uncut_spirit_gem_corruption",
            name="Lv20 Spirit Gem: 20% Quality + Vaal Orb",
            category="UncutGems",
            risk_level="High",
            inputs=sp_inputs,
            outcomes=sp_outcomes,
            steps=[
                "Cut a popular Spirit skill (Archmage, Cast on Freeze, Herald of Thunder) from Lv20.",
                "Apply 4× Gemcutter's Prism for 20% Quality.",
                "Corrupt with 1× Vaal Orb aiming for Lv21 or 23% Quality (support sockets come from Jeweller's Orbs).",
            ],
            math_note=(
                f"Real PoE 2 Vaal Gem odds: 12.5% Lv21, 12.5% +Quality, 50% unchanged, 25% Lv19/-Q brick. "
                f"Break-even requires Lv21 Spirit gem to sell for >= {be_sp_lv21:,.0f} ex ({be_sp_lv21 / ex_per_div:.2f} div)."
            ),
            verification_tier="empirical",
            data_source="poe.ninja live + Maxroll/PoE2Wiki Vaal odds",
            expected_attempts=8.0,
            break_even_ex=be_sp_lv21,
        )

    # --- Route 9: Orb of Chance — Headhunter (Heavy Belt) ---
    if orb_of_chance > 0:
        hh_entry = unique_by_name.get("headhunter")
        wg_entry = None
        for item in unique_prices:
            if (
                isinstance(item, dict)
                and str(item.get("name") or "").strip().lower() == "waistgate"
                and str(item.get("base_type") or "").strip().lower() == "heavy belt"
            ):
                wg_entry = item
                break
        if hh_entry and float(hh_entry.get("price_ex", 0.0) or 0.0) > 0:
            hh_price = float(hh_entry["price_ex"])
            wg_price = float((wg_entry or {}).get("price_ex", 1.0) or 1.0)
            base_cost = 5.0
            hh_prob = 0.0002  # 1 in 5,000 calibrated PoE 2 v1.0 community T0 estimate
            wg_prob = 0.005
            miss_prob = round(1.0 - hh_prob - wg_prob, 6)
            attempt_cost = orb_of_chance + base_cost
            be_odds_pct = (attempt_cost / max(1e-6, hh_price * (1.0 - fee_rate))) * 100.0
            _append_route(
                route_id="chance_orb_headhunter",
                name="Chance Orb Chase: Headhunter (Heavy Belt)",
                category="UniqueChase",
                risk_level="High",
                inputs=[
                    {"name": "Orb of Chance", "qty": 1, "price_ex": orb_of_chance, "icon": _icon_of("Orb of Chance")},
                    {"name": "Normal Heavy Belt", "qty": 1, "price_ex": base_cost, "icon": _icon_of("Heavy Belt")},
                ],
                outcomes=[
                    {"name": "Headhunter", "prob": hh_prob, "value_ex": round(hh_price, 2), "icon": hh_entry.get("icon") or _icon_of("headhunter")},
                    {"name": "Waistgate (Heavy Belt)", "prob": wg_prob, "value_ex": round(wg_price, 2), "icon": (wg_entry or {}).get("icon") or _icon_of("Heavy Belt")},
                    {"name": "Base Destroyed", "prob": miss_prob, "value_ex": 0.0, "icon": _icon_of("Heavy Belt")},
                ],
                steps=[
                    "Acquire a Normal (white, uncorrupted) Heavy Belt base (~5 ex).",
                    "Apply 1× Orb of Chance directly. On miss, PoE 2 destroys the belt.",
                    f"Calibrated PoE 2 v1.0 T0 odds are ~0.02% (1 in 5,000). High bankroll required (~{attempt_cost * 5000 / ex_per_div:.1f} div avg).",
                ],
                math_note=(
                    f"Live Headhunter = {hh_price:,.0f} ex ({hh_price / ex_per_div:.1f} div). "
                    f"Break-even requires hit odds >= {be_odds_pct:.3f}% (1 in {100.0 / max(be_odds_pct, 1e-6):,.0f}). "
                    "At 0.02% (1/5,000), extreme variance applies — verify current T0 odds before committing."
                ),
                verification_tier="empirical",
                data_source="poe.ninja live + community T0 odds (0.02%)",
                expected_attempts=5000.0,
            )

        # --- Route 10: Orb of Chance — Astramentis (Stellar Amulet, honest negative-EV control!) ---
        as_entry = unique_by_name.get("astramentis")
        if as_entry and float(as_entry.get("price_ex", 0.0) or 0.0) > 0:
            as_price = float(as_entry["price_ex"])
            base_cost = 8.0
            as_prob = 0.0002  # 1 in 5,000 calibrated PoE 2 v1.0 community T0 estimate
            miss_prob = round(1.0 - as_prob, 6)
            attempt_cost = orb_of_chance + base_cost
            be_odds_pct = (attempt_cost / max(1e-6, as_price * (1.0 - fee_rate))) * 100.0
            _append_route(
                route_id="chance_orb_astramentis",
                name="Chance Orb Chase: Astramentis (Stellar Amulet)",
                category="UniqueChase",
                risk_level="High",
                inputs=[
                    {"name": "Orb of Chance", "qty": 1, "price_ex": orb_of_chance, "icon": _icon_of("Orb of Chance")},
                    {"name": "Normal Stellar Amulet", "qty": 1, "price_ex": base_cost, "icon": _icon_of("Stellar Amulet")},
                ],
                outcomes=[
                    {"name": "Astramentis", "prob": as_prob, "value_ex": round(as_price, 2), "icon": as_entry.get("icon") or _icon_of("astramentis")},
                    {"name": "Base Destroyed", "prob": miss_prob, "value_ex": 0.0, "icon": _icon_of("Stellar Amulet")},
                ],
                steps=[
                    "Check live Astramentis price before ever spending Orbs of Chance!",
                    f"At {as_price:,.0f} ex ({as_price / ex_per_div:.2f} div), buying directly is vastly cheaper than ~5,000 attempts.",
                ],
                math_note=(
                    f"Negative-EV control: Astramentis = {as_price:,.0f} ex ({as_price / ex_per_div:.2f} div), "
                    f"while 5,000 attempts cost ~{attempt_cost * 5000:,.0f} ex ({attempt_cost * 5000 / ex_per_div:.1f} div). "
                    f"Break-even requires >= {be_odds_pct:.2f}% hit odds (physically impossible for T0)."
                ),
                verification_tier="empirical",
                data_source="poe.ninja live + community T0 odds (0.02%)",
                expected_attempts=5000.0,
            )

    # =======================================================================
    # GROUP C — Endgame Rare Craft Estimates (Outcome value depends on roll)
    # =======================================================================

    # --- Route 11: Authentic Ritual Item-Crafting Omen (Omen of Whittling) ---
    if omen_whittling > 0:
        _append_route(
            route_id="ritual_omen_whittling_craft",
            name="Omen of Whittling Targeted Reroll",
            category="Ritual",
            risk_level="Medium",
            inputs=[
                {"name": "Omen of Whittling", "qty": 1, "price_ex": omen_whittling, "icon": _icon_of("Omen of Whittling")},
                {"name": "Chaos Orb", "qty": 1, "price_ex": chaos_orb, "icon": _icon_of("Chaos Orb")},
            ],
            outcomes=[
                {"name": "Upgraded T1/T2 Suffix/Prefix", "prob": 0.18, "value_ex": round(omen_whittling * 2.35, 2), "icon": "/api/pob-assets/icon_weapon.png"},
                {"name": "Neutral Lateral Roll", "prob": 0.37, "value_ex": round(omen_whittling * 1.0, 2), "icon": "/api/pob-assets/icon_weapon.png"},
                {"name": "Missed Tier Roll", "prob": 0.45, "value_ex": round(omen_whittling * 0.55, 2), "icon": "/api/pob-assets/icon_weapon.png"},
            ],
            steps=[
                "Select a 5-mod endgame rare whose lowest-level affix is the only dead mod.",
                "Activate Omen of Whittling in inventory, then apply 1× Chaos Orb.",
                "Only the lowest-ilvl affix is rerolled while keeping the other 5 mods intact.",
            ],
            math_note=(
                f"Material cost is 100% live ({omen_whittling + chaos_orb:,.0f} ex). "
                "Outcome value depends on your base item's existing 5 mods (Market Estimate)."
            ),
            verification_tier="estimate",
            data_source="poe.ninja live costs + market estimate",
            expected_attempts=5.56,
        )
    elif omen_dextral > 0:
        _append_route(
            route_id="ritual_omen_dextral_exalt",
            name="Omen of Dextral Exaltation Suffix Slam",
            category="Ritual",
            risk_level="Low",
            inputs=[
                {"name": "Omen of Dextral Exaltation", "qty": 1, "price_ex": omen_dextral, "icon": _icon_of("Omen of Dextral Exaltation")},
                {"name": "Exalted Orb", "qty": 1, "price_ex": exalted_orb, "icon": _icon_of("Exalted Orb")},
            ],
            outcomes=[
                {"name": "High Res / Crit Suffix", "prob": 0.22, "value_ex": round(omen_dextral * 2.2, 2), "icon": "/api/pob-assets/icon_ring_left.png"},
                {"name": "Useful Suffix", "prob": 0.38, "value_ex": round(omen_dextral * 1.15, 2), "icon": "/api/pob-assets/icon_ring_left.png"},
                {"name": "Low Tier Suffix", "prob": 0.40, "value_ex": round(omen_dextral * 0.5, 2), "icon": "/api/pob-assets/icon_ring_left.png"},
            ],
            steps=[
                "Pick a strong rare item with an open suffix slot.",
                "Activate Omen of Dextral Exaltation, then apply 1× Exalted Orb to force a suffix.",
            ],
            math_note="Live Ritual crafting omen cost; outcome value depends on target rare base (Market Estimate).",
            verification_tier="estimate",
            data_source="poe.ninja live costs + market estimate",
            expected_attempts=4.55,
        )

    # --- Route 12: Essence of Horror Weapon/Ring Craft ---
    if essence_horror > 0:
        _append_route(
            route_id="essence_horror_slam",
            name="Essence of Horror Weapon/Ring Craft",
            category="Essences",
            risk_level="Medium",
            inputs=[
                {"name": "Essence of Horror", "qty": 1, "price_ex": essence_horror, "icon": _icon_of("Essence of Horror")},
                {"name": "Exalted Orb", "qty": 3, "price_ex": exalted_orb, "icon": _icon_of("Exalted Orb")},
                {"name": "Chaos Orb", "qty": 4, "price_ex": chaos_orb, "icon": _icon_of("Chaos Orb")},
            ],
            outcomes=[
                {"name": "High-Tier Rare Hit", "prob": 0.12, "value_ex": round(essence_horror * 2.6, 2), "icon": "/api/pob-assets/icon_weapon.png"},
                {"name": "Sellable Mid Rare", "prob": 0.33, "value_ex": round(essence_horror * 1.3, 2), "icon": "/api/pob-assets/icon_weapon.png"},
                {"name": "Brick / Recover", "prob": 0.55, "value_ex": round(essence_horror * 0.55, 2), "icon": "/api/pob-assets/icon_weapon.png"},
            ],
            steps=[
                "Acquire an ilvl 81+ meta base (Wand, Bow, or Ring).",
                "Apply Essence of Horror to lock its signature mod.",
                "Finish open affixes with Exalted/Chaos Orbs; sell high-synergy rolls.",
            ],
            math_note=(
                f"Material cost is 100% live ({essence_horror + 3 * exalted_orb + 4 * chaos_orb:,.0f} ex). "
                "Outcome tiers are conservative Market Estimates (12% hit / 33% mid / 55% recover)."
            ),
            verification_tier="estimate",
            data_source="poe.ninja live costs + market estimate",
            expected_attempts=8.33,
        )

    # =======================================================================
    # GROUP D — Dynamic Multi-Step Arbitrage, Simulacrum, Unique Vaal & Custom
    # =======================================================================

    # --- Multi-step 2-tier Delirium Chain (9× A → 1× C) ---
    chain_pairs: list[tuple[str, float, str, float, float]] = []
    for i in range(len(emotion_ladder) - 2):
        low_n, high_n = emotion_ladder[i], emotion_ladder[i + 2]
        low_p, high_p = _cp(low_n, 0.0), _cp(high_n, 0.0)
        if low_p > 0 and high_p > 0:
            roi_c = (high_p * (1.0 - eff_fee) - 9.0 * low_p) / (9.0 * low_p)
            chain_pairs.append((low_n, low_p, high_n, high_p, roi_c))
    if chain_pairs:
        chain_pairs.sort(key=lambda t: t[4], reverse=True)
        low_n, low_p, high_n, high_p, _ = chain_pairs[0]
        _append_route(
            route_id="delirium_chain_9to1_best",
            name=f"2-Step Chain: 9× {low_n} → {high_n}",
            category="Delirium",
            risk_level="Low",
            inputs=[{"name": low_n, "qty": 9, "price_ex": low_p, "icon": _icon_of(low_n)}],
            outcomes=[{"name": high_n, "prob": 1.0, "value_ex": high_p, "icon": _icon_of(high_n)}],
            steps=[
                f"Buy 9× {low_n} ({low_p:.2f} ex each) from Currency Exchange.",
                "Reforge 3× → 1× mid-tier (3 times), then combine 3× mid-tier → 1× target.",
                f"Sell {high_n} for ~{high_p:.1f} ex net of fees/spread.",
            ],
            math_note=f"100% deterministic 2-step 9:1 Reforge ladder: EV = {high_p:.2f} ex vs Cost = {9.0 * low_p:.2f} ex.",
            verification_tier="deterministic",
            data_source="poe.ninja live (100% deterministic 9:1 chain)",
            expected_attempts=1.0,
            cycle_sec=12.0,
        )

    # --- Top 2 additional Rune pairs (2nd & 3rd best) ---
    for r_idx, (low_n, low_p, high_n, high_p, _) in enumerate(rune_pairs[1:3], start=2):
        _append_route(
            route_id=f"rune_reforge_3to1_{r_idx}",
            name=f"Reforge 3× {low_n} → {high_n}",
            category="Runes",
            risk_level="Low",
            inputs=[{"name": low_n, "qty": 3, "price_ex": low_p, "icon": _icon_of(low_n)}],
            outcomes=[{"name": high_n, "prob": 1.0, "value_ex": high_p, "icon": _icon_of(high_n)}],
            steps=[
                f"Buy 3× {low_n} ({low_p:.2f} ex each).",
                f"Combine in Reforging Bench for guaranteed 1× {high_n} (~{high_p:.2f} ex).",
            ],
            math_note=f"100% deterministic 3:1 Rune reforge (#{r_idx} of {len(rune_pairs)} live pairs).",
            verification_tier="deterministic",
            data_source="poe.ninja live (100% deterministic)",
            expected_attempts=1.0,
            cycle_sec=5.0,
        )

    # --- Simulacrum Splinter Assembly (300:1 deterministic when Fragments loaded) ---
    sim_splinter = _cp("Simulacrum Splinter", 0.0)
    sim_key = _cp("Simulacrum", 0.0)
    if sim_splinter > 0 and sim_key > 0:
        _append_route(
            route_id="delirium_simulacrum_300to1",
            name="Assemble Simulacrum (300× Splinters)",
            category="Delirium",
            risk_level="Low",
            inputs=[{"name": "Simulacrum Splinter", "qty": 300, "price_ex": sim_splinter, "icon": _icon_of("Simulacrum Splinter")}],
            outcomes=[{"name": "Simulacrum", "prob": 1.0, "value_ex": sim_key, "icon": _icon_of("Simulacrum")}],
            steps=[
                f"Buy or farm 300× Simulacrum Splinter (~{sim_splinter:.2f} ex each).",
                "Assemble into 1× Simulacrum key (100% deterministic) and sell.",
            ],
            math_note=f"100% deterministic 300:1 stack assembly: EV = {sim_key:.2f} ex vs Cost = {300.0 * sim_splinter:.2f} ex.",
            verification_tier="deterministic",
            data_source="poe.ninja live (100% deterministic)",
            expected_attempts=1.0,
            cycle_sec=14.0,
        )

    # --- Unique Vaal Corruption Spread Scanner ---
    u_groups: dict[str, list[dict[str, Any]]] = {}
    for u in unique_prices:
        if isinstance(u, dict) and u.get("name"):
            u_groups.setdefault(str(u["name"]), []).append(u)
    best_vaal: tuple[str, dict[str, Any], dict[str, Any], float] | None = None
    for nm, lst in u_groups.items():
        unc = [x for x in lst if not x.get("corrupted") and int(x.get("listing_count") or 0) >= 10 and float(x.get("price_ex") or 0) >= 25.0]
        cor = [x for x in lst if x.get("corrupted") and int(x.get("listing_count") or 0) >= 5]
        if unc and cor:
            u0 = max(unc, key=lambda x: int(x.get("listing_count") or 0))
            c0 = max(cor, key=lambda x: int(x.get("listing_count") or 0))
            spread = float(c0.get("price_ex") or 0) - float(u0.get("price_ex") or 0)
            if spread > 0 and (best_vaal is None or spread > best_vaal[3]):
                best_vaal = (nm, u0, c0, spread)
    if best_vaal is not None:
        nm, u0, c0, _spread = best_vaal
        u_p = float(u0["price_ex"])
        c_p = float(c0["price_ex"])
        _append_route(
            route_id="unique_vaal_spread_1",
            name=f"Vaal Corrupt Spread: {nm}",
            category="UniqueChase",
            risk_level="High",
            inputs=[
                {"name": nm, "qty": 1, "price_ex": u_p, "icon": u0.get("icon")},
                {"name": "Vaal Orb", "qty": 1, "price_ex": vaal_orb, "icon": _icon_of("Vaal Orb")},
            ],
            outcomes=[
                {"name": f"Corrupted Hit ({nm})", "prob": 0.25, "value_ex": round(c_p, 2), "icon": c0.get("icon")},
                {"name": "Unchanged Corrupted", "prob": 0.50, "value_ex": round(u_p * 0.85, 2), "icon": u0.get("icon")},
                {"name": "Brick / Downgrade", "prob": 0.25, "value_ex": round(u_p * 0.35, 2), "icon": u0.get("icon")},
            ],
            steps=[
                f"Buy uncorrupted {nm} (~{u_p:.0f} ex) with high rolls.",
                f"Apply 1× Vaal Orb targeting corrupted implicit/enchant (~{c_p:.0f} ex).",
            ],
            math_note="Empirical Vaal spread scanner (25% hit / 50% unchanged / 25% brick).",
            verification_tier="empirical",
            data_source="poe.ninja live unique corrupted vs uncorrupted spread",
            expected_attempts=4.0,
            cycle_sec=12.0,
        )

    # =======================================================================
    # GROUP E — PoE 2 1.0 (Conquerors of Wraeclast) Meta Crafting Recipes
    # =======================================================================
    sin_cryst = _cp("Omen of Sinistral Crystallisation", 62.7)
    dex_cryst = _cp("Omen of Dextral Crystallisation", 106.2)
    sin_necro = _cp("Omen of Sinistral Necromancy", 111.8)
    dex_necro = _cp("Omen of Dextral Necromancy", 99.8)
    abyss_echo = _cp("Omen of Abyssal Echoes", 830.4)
    perf_battle = _cp("Perfect Essence of Battle", 35.2)
    perf_haste = _cp("Perfect Essence of Haste", 30.7)
    fract_orb = _cp("Fracturing Orb", 1120.2)

    if sin_cryst > 0 and perf_battle > 0:
        cryst_cost = sin_cryst + perf_battle + 120.0
        _append_route(
            route_id="omen_crystallisation_perfect_essence",
            name="1.0 Perfect Essence + Crystallisation Swap",
            category="Omens",
            risk_level="Medium",
            inputs=[
                {"name": "ilvl 81+ 3-Good Base", "qty": 1, "price_ex": 120.0, "icon": _icon_of("Exalted Orb")},
                {"name": "Omen of Sinistral Crystallisation", "qty": 1, "price_ex": sin_cryst, "icon": _icon_of("Omen of Sinistral Crystallisation")},
                {"name": "Perfect Essence of Battle", "qty": 1, "price_ex": perf_battle, "icon": _icon_of("Perfect Essence of Battle")},
            ],
            outcomes=[
                {"name": "Clean High-Tier Hit (3–4 div)", "prob": 0.25, "value_ex": round(ex_per_div * 3.0, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Solid Mid Flip (1.1 div)", "prob": 0.40, "value_ex": round(ex_per_div * 1.1, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Recovery / Recraft (0.25 div)", "prob": 0.35, "value_ex": round(ex_per_div * 0.25, 2), "icon": _icon_of("Chaos Orb")},
            ],
            steps=[
                "Buy a cheap ilvl 81+ rare with 2–3 strong suffixes/prefixes and 1 dead mod on the opposite side.",
                "Activate Omen of Sinistral (Prefix) or Dextral (Suffix) Crystallisation.",
                "Apply Perfect Essence of Battle/Haste (max 1 Essence mod per item in 1.0) to replace safely.",
            ],
            math_note=(
                f"Live 1.0 Crystallisation cost ({cryst_cost:,.0f} ex) vs conservative trade flip estimate "
                "(25% high / 40% mid / 35% recover)."
            ),
            verification_tier="estimate",
            data_source="poe.ninja live + Mobalytics 1.0 Omen/Essence guide",
            expected_attempts=4.0,
            cycle_sec=45.0,
        )

    if dex_necro > 0 and sin_necro > 0:
        _append_route(
            route_id="well_of_souls_desecration_craft",
            name="1.0 Well of Souls Desecration (Necromancy + Echoes)",
            category="Omens",
            risk_level="High",
            inputs=[
                {"name": "Open-Slot ilvl 82 Rare", "qty": 1, "price_ex": round(ex_per_div * 2.0, 2), "icon": _icon_of("Exalted Orb")},
                {"name": "Omen of Dextral Necromancy", "qty": 1, "price_ex": dex_necro, "icon": _icon_of("Omen of Dextral Necromancy")},
                {"name": "Omen of Abyssal Echoes", "qty": 1, "price_ex": abyss_echo, "icon": _icon_of("Omen of Abyssal Echoes")},
            ],
            outcomes=[
                {"name": "Premium Unveiled Hit (14 div)", "prob": 0.20, "value_ex": round(ex_per_div * 14.0, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Solid Upgrade (6.5 div)", "prob": 0.40, "value_ex": round(ex_per_div * 6.5, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Brick / Recover (1.5 div)", "prob": 0.40, "value_ex": round(ex_per_div * 1.5, 2), "icon": _icon_of("Chaos Orb")},
            ],
            steps=[
                "Start with a 4–5 mod ilvl 82 weapon/ring with one open Suffix (or Prefix for Sinistral).",
                "Activate Omen of Dextral/Sinistral Necromancy + Omen of Abyssal Echoes before unveiling at Well of Souls.",
                "Reroll weak unveils once with Abyssal Echoes and list the finished 6-mod item.",
            ],
            math_note="Live 1.0 Desecration Omen + Abyssal Echoes cost vs conservative trade unveil exit tiers.",
            verification_tier="estimate",
            data_source="poe.ninja live + 1.0 Well of Souls crafting guides",
            expected_attempts=5.0,
            cycle_sec=90.0,
        )

    if fract_orb > 0 and perf_battle > 0 and dex_cryst > 0:
        dex_exalt = _cp("Omen of Dextral Exaltation", 23.1)
        _append_route(
            route_id="meta_2h_sword_craft",
            name="1.0 Two-Hand Sword Profit Craft (Balanced Longsword)",
            category="MetaWeapons",
            risk_level="High",
            inputs=[
                {"name": "ilvl 82 Balanced Longsword", "qty": 1, "price_ex": round(ex_per_div * 1.5, 2), "icon": _icon_of("Exalted Orb")},
                {"name": "Fracturing Orb", "qty": 1, "price_ex": fract_orb, "icon": _icon_of("Fracturing Orb")},
                {"name": "Perfect Essence of Battle", "qty": 1, "price_ex": perf_battle, "icon": _icon_of("Perfect Essence of Battle")},
                {"name": "Omen of Dextral Exaltation", "qty": 1, "price_ex": dex_exalt, "icon": _icon_of("Omen of Dextral Exaltation")},
                {"name": "Exalted Orb", "qty": 1, "price_ex": exalted_orb, "icon": _icon_of("Exalted Orb")},
                {"name": "Omen of Dextral Necromancy", "qty": 1, "price_ex": dex_necro, "icon": _icon_of("Omen of Dextral Necromancy")},
            ],
            outcomes=[
                {"name": "800+ pDPS 2H Sword (22 div)", "prob": 0.18, "value_ex": round(ex_per_div * 22.0, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Playable 650 pDPS Sword (9.5 div)", "prob": 0.42, "value_ex": round(ex_per_div * 9.5, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Miss Fracture / Recover (1.5 div)", "prob": 0.40, "value_ex": round(ex_per_div * 1.5, 2), "icon": _icon_of("Chaos Orb")},
            ],
            steps=[
                "Fracture a T1 % Phys or Flat Phys ilvl 82 Balanced Longsword (Master at Arms #1 meta weapon).",
                "Apply strictly 1 Essence (Perfect Essence of Battle) to guarantee core phys scaling (1-Essence limit in PoE 2 1.0).",
                "Slam suffix via Omen of Dextral Exaltation + Exalted Orb, then finish at Well of Souls with Omen of Dextral Necromancy.",
            ],
            math_note="Live PoE 2 1.0 Two-Hand Sword crafting chain (EODGamer / poe.ninja #1 ladder meta, 1-Essence legal).",
            verification_tier="estimate",
            data_source="poe.ninja live + 1.0 Two-Hand Sword crafting guide",
            expected_attempts=5.56,
            cycle_sec=120.0,
        )

    if fract_orb > 0 and perf_battle > 0 and dex_cryst > 0:
        _append_route(
            route_id="meta_dagger_phys_craft",
            name="1.0 High-Phys Dagger Profit Craft (Crescent Dagger)",
            category="MetaWeapons",
            risk_level="High",
            inputs=[
                {"name": "ilvl 82 Crescent Dagger", "qty": 1, "price_ex": round(ex_per_div * 1.0, 2), "icon": _icon_of("Exalted Orb")},
                {"name": "Fracturing Orb", "qty": 1, "price_ex": fract_orb, "icon": _icon_of("Fracturing Orb")},
                {"name": "Perfect Essence of Battle", "qty": 1, "price_ex": perf_battle, "icon": _icon_of("Perfect Essence of Battle")},
                {"name": "Omen of Dextral Crystallisation", "qty": 1, "price_ex": dex_cryst, "icon": _icon_of("Omen of Dextral Crystallisation")},
                {"name": "Omen of Dextral Necromancy", "qty": 1, "price_ex": dex_necro, "icon": _icon_of("Omen of Dextral Necromancy")},
            ],
            outcomes=[
                {"name": "High-pDPS Shadow Dagger (18 div)", "prob": 0.20, "value_ex": round(ex_per_div * 18.0, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Mid Crit/AS Dagger (8.0 div)", "prob": 0.40, "value_ex": round(ex_per_div * 8.0, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Miss Fracture / Recover (1.2 div)", "prob": 0.40, "value_ex": round(ex_per_div * 1.2, 2), "icon": _icon_of("Chaos Orb")},
            ],
            steps=[
                "Start on ilvl 82 Crescent Dagger (high base crit) and Fracture T1 % Phys or Flat Phys.",
                "Lock second phys prefix via Chaos/Essence, then swap dead suffix with Dextral Crystallisation.",
                "Finish with Omen of Dextral Necromancy targeting Attack Speed / Crit / +Melee Levels.",
            ],
            math_note="Live PoE 2 1.0 Shadow Assassin / Infiltrator Dagger crafting route (Diztoh guide).",
            verification_tier="estimate",
            data_source="poe.ninja live + 1.0 Dagger crafting guide",
            expected_attempts=5.0,
            cycle_sec=110.0,
        )

    if perf_battle > 0 and dex_cryst > 0:
        sin_exalt = _cp("Omen of Sinistral Exaltation", 23.1)
        dex_exalt = _cp("Omen of Dextral Exaltation", 23.1)
        _append_route(
            route_id="meta_talisman_shapeshift_craft",
            name="1.0 Talisman Shapeshift Craft (Maji Talisman)",
            category="MetaWeapons",
            risk_level="Medium",
            inputs=[
                {"name": "ilvl 81+ Maji Talisman", "qty": 1, "price_ex": round(ex_per_div * 0.5, 2), "icon": _icon_of("Exalted Orb")},
                {"name": "Perfect Essence of Battle", "qty": 1, "price_ex": perf_battle, "icon": _icon_of("Perfect Essence of Battle")},
                {"name": "Omen of Sinistral Exaltation", "qty": 1, "price_ex": sin_exalt, "icon": _icon_of("Omen of Sinistral Exaltation")},
                {"name": "Omen of Dextral Exaltation", "qty": 1, "price_ex": dex_exalt, "icon": _icon_of("Omen of Dextral Exaltation")},
                {"name": "Exalted Orb", "qty": 2, "price_ex": exalted_orb, "icon": _icon_of("Exalted Orb")},
            ],
            outcomes=[
                {"name": "Endgame Shapeshift Talisman (6.5 div)", "prob": 0.12, "value_ex": round(ex_per_div * 6.5, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Mid Druid Talisman (2.2 div)", "prob": 0.33, "value_ex": round(ex_per_div * 2.2, 2), "icon": _icon_of("Divine Orb")},
                {"name": "Miss / Recover (0.4 div)", "prob": 0.55, "value_ex": round(ex_per_div * 0.4, 2), "icon": _icon_of("Chaos Orb")},
            ],
            steps=[
                "Start on ilvl 81+ Maji Talisman (Druid Bear/Wolf shapeshift weapon).",
                "Build Phys prefixes with strictly 1 Essence (Perfect Essence of Battle) + Omen of Sinistral Exaltation (1-Essence limit in PoE 2 1.0).",
                "Finish open suffixes via Omen of Dextral Exaltation + Exalted Orbs targeting Attack Speed/Crit.",
            ],
            math_note="Live PoE 2 1.0 Druid Talisman low-to-mid budget crafting route (1-Essence legal, conservative Exalt odds).",
            verification_tier="estimate",
            data_source="poe.ninja live + 1.0 Talisman crafting guide",
            expected_attempts=8.33,
            cycle_sec=75.0,
        )

    # --- Custom User Recipes (re-priced live against currency_prices) ---
    for crecipe in custom_recipes or []:
        if not isinstance(crecipe, dict):
            continue
        c_inputs: list[dict[str, Any]] = []
        for inp in crecipe.get("inputs") or []:
            nm = str(inp.get("name") or "")
            live_p = _cp(nm, float(inp.get("price_ex") or 0.0))
            c_inputs.append({
                "name": nm,
                "qty": float(inp.get("qty") or 1.0),
                "price_ex": live_p,
                "icon": _icon_of(nm),
            })
        c_outcomes: list[dict[str, Any]] = []
        for out in crecipe.get("outcomes") or []:
            nm = str(out.get("name") or "")
            c_outcomes.append({
                "name": nm,
                "prob": float(out.get("prob") or 0.0),
                "value_ex": float(out.get("value_ex") or 0.0),
                "icon": _icon_of(nm),
            })
        if c_inputs and c_outcomes:
            _append_route(
                route_id=str(crecipe.get("id") or "custom"),
                name=str(crecipe.get("name") or "Custom Recipe"),
                category=str(crecipe.get("category") or "Custom"),
                risk_level="Medium",
                inputs=c_inputs,
                outcomes=c_outcomes,
                steps=[str(crecipe.get("notes") or "Custom user-defined recipe — inputs auto-priced live from poe.ninja.")],
                math_note="User custom recipe evaluated with live currency prices & fee/spread.",
                verification_tier="estimate",
                data_source="Custom recipe + poe.ninja live prices",
                expected_attempts=1.0,
                cycle_sec=float(crecipe.get("cycle_sec") or 15.0),
                is_custom=True,
            )

    sort_by_lower = sort_by.strip().lower()
    if sort_by_lower == "roi_desc":
        routes.sort(key=lambda x: x.get("roi_pct", 0), reverse=True)
    elif sort_by_lower == "cost_asc":
        routes.sort(key=lambda x: x.get("total_cost_div", 0))
    elif sort_by_lower == "div_hr_desc":
        routes.sort(key=lambda x: x.get("div_per_hour", 0), reverse=True)
    else:
        routes.sort(key=lambda x: x.get("net_profit_div", 0), reverse=True)

    return routes


# ---------------------------------------------------------------------------
# 5. compute_atlas_profit
# ---------------------------------------------------------------------------

def compute_atlas_profit(
    economy_index: Any,
    maps_per_hour: float = 12.0,
    tablet_tier: str = "mid",
    completion_rate_pct: float = 100.0,
    starting_budget_div: float = 0.0,
    live_status: dict[str, Any] | None = None,
    build_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Compute transparent, calibrated Atlas profit planning for 7 real PoE 2
    endgame strategies using itemized live poe.ninja prices and 100-map /
    100-run community averages.
    """
    snap = _get_snap(economy_index)
    currency_prices = _get_currency_prices(snap)
    unique_prices = _get_unique_prices(snap)
    rates = _get_rates(snap)
    ex_per_div = rates.get("ex_per_div", 360.0)

    maps_per_hour = _clamp(float(maps_per_hour), 4.0, 30.0)
    completion_rate_pct = _clamp(float(completion_rate_pct), 50.0, 100.0)
    starting_budget_div = max(0.0, float(starting_budget_div or 0.0))

    tier = tablet_tier.strip().lower()
    if tier not in ("alch_go", "mid", "juiced"):
        tier = "mid"

    tier_multipliers: dict[str, tuple[float, float, str]] = {
        "alch_go": (1.0, 0.70, "Alch & Go"),
        "mid": (2.0, 1.25, "Mid Juice"),
        "juiced": (3.8, 2.15, "Juiced"),
    }
    cost_mult, drop_mult, tier_label = tier_multipliers[tier]

    def _cp(name: str, fallback: float = 0.0) -> tuple[float, str | None]:
        entry = currency_prices.get(name)
        if isinstance(entry, dict):
            pex = _safe_price_ex(entry, fallback)
            icon = entry.get("icon")
            if pex > 0:
                return (pex, str(icon) if icon else None)
        return (fallback, None)

    def _up(name: str, fallback: float = 0.0) -> tuple[float, str | None]:
        target = name.strip().lower()
        best: dict[str, Any] | None = None
        for item in unique_prices:
            if not isinstance(item, dict):
                continue
            if str(item.get("name") or "").strip().lower() != target:
                continue
            if best is None or (best.get("corrupted") and not item.get("corrupted")):
                best = item
        if best is not None:
            pex = float(best.get("price_ex", 0.0) or 0.0)
            icon = best.get("icon")
            if pex > 0:
                return (pex, str(icon) if icon else None)
        return (fallback, None)

    # Median common Soul Core price + real icon (fixes missing "Soul Core" lookup)
    common_cores = sorted(
        (
            (n, _safe_price_ex(e, 0.0), e.get("icon"))
            for n, e in currency_prices.items()
            if isinstance(e, dict)
            and e.get("category") == "SoulCores"
            and "soul core of " in n.lower()
            and 0 < _safe_price_ex(e, 0.0) <= 40.0
        ),
        key=lambda t: t[1],
    )
    if common_cores:
        mid_core = common_cores[len(common_cores) // 2]
        common_core_ex, common_core_icon = mid_core[1], str(mid_core[2]) if mid_core[2] else None
    else:
        common_core_ex, common_core_icon = 8.0, None

    # Live prices & real icons
    breach_splinter_ex, breach_splinter_icon = _cp("Breach Splinter", 0.82)
    breachstone_ex, breachstone_icon = _cp("Breachstone", 338.95)
    reaver_cat_ex, reaver_cat_icon = _cp("Reaver Catalyst", 112.72)
    sibilant_cat_ex, sibilant_cat_icon = _cp("Sibilant Catalyst", 52.29)

    conc_isolation_ex, conc_isolation_icon = _cp("Concentrated Liquid Isolation", 1577.18)
    conc_suffering_ex, conc_suffering_icon = _cp("Concentrated Liquid Suffering", 490.11)
    conc_fear_ex, conc_fear_icon = _cp("Concentrated Liquid Fear", 163.65)
    liquid_despair_ex, liquid_despair_icon = _cp("Liquid Despair", 51.0)

    omen_whittling_ex, omen_whittling_icon = _cp("Omen of Whittling", 1809.34)
    omen_light_ex, omen_light_icon = _cp("Omen of Light", 6732.5)
    omen_chaotic_ex, omen_chaotic_icon = _cp("Omen of Chaotic Rarity", 17013.65)

    azcapa_ex, azcapa_icon = _cp("Soul Core of Azcapa", 512.21)
    tzamoto_ex, tzamoto_icon = _cp("Tzamoto's Soul Core of Ferocity", 1359.76)

    against_darkness_ex, against_darkness_icon = _up("Against the Darkness", 1325.6)
    controlled_meta_ex, controlled_meta_icon = _up("Controlled Metamorphosis", 454.9)

    essence_horror_ex, essence_horror_icon = _cp("Essence of Horror", 327.15)
    essence_hysteria_ex, essence_hysteria_icon = _cp("Essence of Hysteria", 216.9)
    bloodbound_ex, bloodbound_icon = _cp("Bloodbound Essence", 116.11)

    uncut_skill20_ex, uncut_skill20_icon = _cp("Uncut Skill Gem (Level 20)", 1223.42)
    uncut_spirit20_ex, uncut_spirit20_icon = _cp("Uncut Spirit Gem (Level 20)", 1216.05)
    fracturing_ex, fracturing_icon = _cp("Fracturing Orb", 1120.24)

    divine_ex, divine_icon = _cp("Divine Orb", 368.5)
    chaos_ex, chaos_icon = _cp("Chaos Orb", 15.68)
    exalted_ex, exalted_icon = _cp("Exalted Orb", 1.0)

    # PoE 2 1.0 Conquerors of Wraeclast live drop lookups
    breach_rift_ex, breach_rift_icon = _cp("Breachlord's Rift", 947.4)
    refined_necro_cat_ex, refined_necro_cat_icon = _cp("Refined Necrotic Catalyst", 709.7)
    sim_splinter_ex, sim_splinter_icon = _cp("Simulacrum Splinter", 11.1)
    abyss_echo_ex, abyss_echo_icon = _cp("Omen of Abyssal Echoes", 830.4)
    sin_erasure_ex, sin_erasure_icon = _cp("Omen of Sinistral Erasure", 2560.6)
    dex_cryst_ex, dex_cryst_icon = _cp("Omen of Dextral Crystallisation", 106.2)
    omen_hunt_ex, omen_hunt_icon = _cp("Omen of the Hunt", 8131.7)
    perf_battle_ex, perf_battle_icon = _cp("Perfect Essence of Battle", 35.2)
    perf_haste_ex, perf_haste_icon = _cp("Perfect Essence of Haste", 30.7)
    pale_sovereign_ex, pale_sovereign_icon = _up("Pale Sovereign's Demand", 2200.0)

    def _build_strategy(
        strategy_id: str,
        name: str,
        focus: str,
        icon: str | None,
        difficulty: str,
        variance_level: str,
        unit_label: str,
        runs_per_hour: float,
        cost_items: list[tuple[str, float, float, str | None, str]],
        drop_items: list[tuple[str, float, float, str | None, str]],
        tips: list[str],
        sample_note: str,
    ) -> dict[str, Any]:
        cost_breakdown = [
            {
                "name": cname,
                "qty_per_run": round(qty, 4),
                "unit_ex": round(unit_p, 2),
                "total_ex": round(round(qty, 4) * round(unit_p, 2), 2),
                "icon": cicon,
                "note": note,
            }
            for cname, qty, unit_p, cicon, note in cost_items
        ]
        drop_breakdown = [
            {
                "name": dname,
                "qty_per_run": round(qty, 4),
                "unit_ex": round(unit_p, 2),
                "total_ex": round(round(qty, 4) * round(unit_p, 2), 2),
                "icon": dicon,
                "note": note,
            }
            for dname, qty, unit_p, dicon, note in drop_items
        ]
        cost_total = round(sum(r["total_ex"] for r in cost_breakdown), 2)
        raw_gross_total = round(sum(r["total_ex"] for r in drop_breakdown), 2)
        if completion_rate_pct < 100.0:
            if unit_label == "run":
                eff_mult = completion_rate_pct / 100.0
            else:
                eff_mult = 1.0 - (1.0 - completion_rate_pct / 100.0) * 0.45
            gross_total = round(raw_gross_total * eff_mult, 2)
        else:
            gross_total = raw_gross_total
        net_total = round(gross_total - cost_total, 2)
        rph = round(runs_per_hour, 1)
        div_hr = round((net_total * rph) / ex_per_div, 2) if ex_per_div > 0 else 0.0
        roi = round((net_total / cost_total) * 100.0, 1) if cost_total > 0 else 0.0

        # Bankroll, dry-streak & jackpot concentration metrics
        var_low = variance_level.lower()
        bankroll_mult = 15.0 if var_low == "low" else 25.0 if var_low == "medium" else 45.0
        rec_bankroll_div = round(max(0.5, (cost_total * bankroll_mult) / max(ex_per_div, 1.0)), 1)
        break_even_runs = (
            max(1, int(round((rec_bankroll_div * ex_per_div) / net_total)))
            if net_total > 0
            else 999
        )
        jackpot_gross = sum(r["total_ex"] for r in drop_breakdown if float(r["qty_per_run"]) <= 0.12)
        jackpot_share_pct = round((jackpot_gross / raw_gross_total) * 100.0, 1) if raw_gross_total > 0 else 0.0
        if var_low == "low":
            profit_10_pct = 92 if jackpot_share_pct < 35 else 86
        elif var_low == "medium":
            profit_10_pct = 74 if jackpot_share_pct < 50 else 66
        else:
            profit_10_pct = 45 if jackpot_share_pct < 65 else 36

        if starting_budget_div <= 0 or starting_budget_div >= rec_bankroll_div:
            budget_fit = "Fits Budget"
        elif starting_budget_div >= 0.5 * rec_bankroll_div:
            budget_fit = "Tight Bankroll"
        else:
            budget_fit = "High Dry-Streak Risk"

        # Strategy-specific Atlas tree order, lethal waystone mods & Craft synergy
        _ATLAS_META: dict[str, tuple[list[str], list[str], dict[str, str]]] = {
            "breach_juicing": (
                ["Sustained Siege (+Breach density)", "Rising Pyre (+Splinter stacks)", "Waking Nightmare (+Additional hands)", "Frantic Invasion (+Rare monsters)"],
                ["Temporal Chains", "Monsters cannot be Chilled/Frozen", "Minus Max Elemental Res"],
                {"target_tab": "crafts", "label": "Reforge Catalysts / Breachstone", "detail": "Check 300× Splinter → Breachstone & 3:1 Catalyst spreads in Craft Scanner."},
            ),
            "delirium_emotions": (
                ["Unending Nightmare (+Mirror duration)", "Compulsive Hoarder (+Liquid rewards)", "Shattered Clarity (+Rare packs)", "Delusional Scorn (+Monster effectiveness)"],
                ["Less Recovery Rate", "Extra Chaos Damage as Crit", "Elemental Weakness + Minus Max Res"],
                {"target_tab": "crafts", "label": "3:1 Liquid Emotion Reforge", "detail": "Check Craft Scanner for profitable 3:1 Liquid Emotion upgrades."},
            ),
            "ritual_omens": (
                ["Tempting Offers (+Tribute & Rerolls)", "Spreading Darkness (+Extra Altar)", "From the Mists (+Omen weight)", "Ominous Portents (+Deferral discount)"],
                ["No Life/ES Regen", "Curse on Hit + Minus Max Res", "Monsters steal charges"],
                {"target_tab": "coach", "label": "Use Omens in Craft Coach", "detail": "Self-farm Omen of Whittling to finish your 5-mod endgame rares."},
            ),
            "trial_of_chaos": (
                ["Boss DPS Flask Setup", "Physical / Chaos Mitigation", "Corrupted Blood Immunity", "High Single-Target Skill Link"],
                ["Lethal Ultimatum Debuff Stacks", "Ruin / Petrifaction", "Escalating Monster Speed"],
                {"target_tab": "crafts", "label": "Track Soul Core Spreads", "detail": "Check live Soul Core values in Materials before selling bulk."},
            ),
            "trial_of_sekhemas": (
                ["Cap Honour Resistance (75%)", "Relic Quantity + Merchant Choices", "Boss Damage for Floor 4 Zarokh", "Skip Slow Optional Rooms"],
                ["Resolve / Honour Drain Traps", "Monster Crit + Speed Boons", "Afflictions Reducing Max Honour"],
                {"target_tab": "crafts", "label": "Check Unique Jewel Demand", "detail": "Compare Against the Darkness & Controlled Metamorphosis prices in Item Market."},
            ),
            "expedition_essence": (
                ["Crystal Resonance (+Extra Essences)", "Prolific Essence (+Higher tier)", "Detailed Records (+Logbooks)", "Bountiful Excavations (+Runic density)"],
                ["Immune to Your Primary Element", "Massive Monster Block/Armour", "Crit Multi + Extra Projectiles"],
                {"target_tab": "coach", "label": "Essence Crafting in Coach", "detail": "Use farmed Greater Essences in Item Craft Coach on ilvl 81+ bases."},
            ),
            "citadel_boss_rush": (
                ["Local Knowledge (+Boss drops)", "Deadly Evolution (+Elite tier)", "Bountiful Waystones (+Sustain)", "High-Tier Atlas Pathing"],
                ["Boss Turbo Speed + Crit", "Minus Max Elemental Res", "No Recovery Rate"],
                {"target_tab": "crafts", "label": "Avoid -EV Gem Vaaling", "detail": "Sell Uncut Lv20 gems raw unless Craft Scanner shows profitable Lv21 spread."},
            ),
            "conquerors_castle_rush": (
                ["Warlord Treasury Bonus (+100% IIR)", "Castle Reinforcement Speed", "Commander Operations (+Drops)", "Sevira Boss Encounter Pathing"],
                ["Minus Max Elemental Res", "No Recovery Rate", "Extra Chaos Damage as Crit"],
                {"target_tab": "crafts", "label": "Invest Farmed Fractures", "detail": "Feed Fracturing Orbs into 1.0 Two-Hand Sword or Dagger crafts in Craft Scanner."},
            ),
            "city_expedition_grand": (
                ["Grand Remnants (+Multiplier stacking)", "City Biome Tablet Density", "Explosive Radius & Chain", "Verisium / Logbook Sustain"],
                ["Immune to Primary Damage Type", "Monsters Culling / Overwhelm Phys", "Massive Block / Armour"],
                {"target_tab": "coach", "label": "Crystallisation Essence Craft", "detail": "Use farmed Perfect Essences + Abyssal Echoes inside Item Craft Coach."},
            ),
        }
        tree_order, avoid_mods, craft_syn = _ATLAS_META.get(
            strategy_id,
            (["Pack Size", "Waystone Sustain", "Rare Monsters", "Tablet Effectiveness"], ["Minus Max Res", "No Recovery"], {"target_tab": "crafts", "label": "Open Craft Scanner", "detail": "Check live margins before crafting farmed drops."}),
        )

        # Build Fit scoring using active build profile or live Steam status
        bp = build_profile or {}
        cls_l = str(bp.get("class_name") or (live_status or {}).get("class_name") or "").lower()
        deaths_n = int((live_status or {}).get("deaths") or 0)
        if strategy_id in ("trial_of_chaos", "trial_of_sekhemas", "citadel_boss_rush") and deaths_n >= 2:
            build_fit, build_fit_reason = "High Death Risk", f"{deaths_n} recent death(s) — one death forfeits full Trial rewards."
        elif strategy_id in ("breach_juicing", "delirium_emotions") and any(k in cls_l for k in ("sorceress", "ranger", "deadeye", "invoker", "monk", "stormweaver", "shadow", "assassin", "infiltrator")):
            build_fit, build_fit_reason = "Best Match", "Fast AoE clear archetype excels in high-density Breach/Delirium maps."
        elif strategy_id in ("trial_of_chaos", "citadel_boss_rush") and any(k in cls_l for k in ("warrior", "titan", "mercenary", "witch", "lich", "duelist", "master at arms", "knight")):
            build_fit, build_fit_reason = "Best Match", "Strong single-target & tankiness suits boss/trial runs."
        elif strategy_id == "expedition_essence" and var_low == "low":
            build_fit, build_fit_reason = "Good Fit", "Safe low-investment starter strategy for any build."
        else:
            build_fit, build_fit_reason = "Good Fit", "Solid balanced option for your current build profile."

        top_drops = sorted(drop_breakdown, key=lambda r: r["total_ex"], reverse=True)[:3]
        key_drops = [
            {"name": r["name"], "price_ex": r["unit_ex"], "icon": r["icon"]}
            for r in top_drops
        ]

        return {
            "id": strategy_id,
            "name": name,
            "focus": focus,
            "icon": icon,
            "difficulty": difficulty,
            "variance_level": variance_level,
            "unit_label": unit_label,
            "runs_per_hour": rph,
            "cost_per_map_ex": cost_total,
            "gross_per_map_ex": gross_total,
            "net_per_map_ex": net_total,
            "div_per_hour": div_hr,
            "roi_pct": roi,
            "recommended_bankroll_div": rec_bankroll_div,
            "break_even_runs": break_even_runs,
            "profit_in_10_runs_pct": profit_10_pct,
            "jackpot_share_pct": jackpot_share_pct,
            "budget_fit": budget_fit,
            "build_fit": build_fit,
            "build_fit_reason": build_fit_reason,
            "atlas_tree_order": tree_order,
            "avoid_waystone_mods": avoid_mods,
            "craft_synergy": craft_syn,
            "cost_breakdown": cost_breakdown,
            "drop_breakdown": drop_breakdown,
            "key_drops": key_drops,
            "tips": tips,
            "sample_note": sample_note,
            "data_source": "poe.ninja live prices + 100-map community averages",
        }

    strategies_raw: list[dict[str, Any]] = [
        # 1. Breach Density & Splinter Mapping
        _build_strategy(
            strategy_id="breach_juicing",
            name="Breach Density & Splinter Mapping",
            focus="Splinters & Catalysts",
            icon=breachstone_icon,
            difficulty="Medium",
            variance_level="Low",
            unit_label="map",
            runs_per_hour=maps_per_hour,
            cost_items=[
                ("Waystone + Breach Tablet Share", 1.5 * cost_mult, chaos_ex, chaos_icon, f"{tier_label} tablet cost amortized"),
                ("Map Rolling Currency", 6.0 * cost_mult, exalted_ex, exalted_icon, "Exalts to hit pack size / rarity"),
            ],
            drop_items=[
                ("Breach Splinter", 45.0 * drop_mult, breach_splinter_ex, breach_splinter_icon, "~1 Breachstone per 6-7 maps"),
                ("Breachlord's Rift", 0.04 * drop_mult, breach_rift_ex, breach_rift_icon, "1.0 high-tier Breach drop"),
                ("Reaver Catalyst", 0.35 * drop_mult, reaver_cat_ex, reaver_cat_icon, "High-demand melee catalyst"),
                ("Refined Necrotic Catalyst", 0.08 * drop_mult, refined_necro_cat_ex, refined_necro_cat_icon, "1.0 chase catalyst"),
                ("Sibilant Catalyst", 0.45 * drop_mult, sibilant_cat_ex, sibilant_cat_icon, "Common caster catalyst"),
                ("Divine Orb", 0.09 * drop_mult, divine_ex, divine_icon, "Raw drop from rare pack density"),
                ("Chaos Orb", 1.8 * drop_mult, chaos_ex, chaos_icon, "Baseline map currency"),
            ],
            tips=[
                "Run open layouts (Steppe/Savannah/City) so Breach rings expand freely.",
                "Assemble every 300× Breach Splinter into a Breachstone (+34.7% live spread).",
            ],
            sample_note="Calibrated to 100-map community Breach runs (consistent low-variance liquidity).",
        ),
        # 2. Delirium Mirror & Liquid Emotions
        _build_strategy(
            strategy_id="delirium_emotions",
            name="Delirium Mirror & Liquid Emotions",
            focus="Liquid Emotions & Raw Currency",
            icon=conc_isolation_icon,
            difficulty="Medium",
            variance_level="Low",
            unit_label="map",
            runs_per_hour=maps_per_hour,
            cost_items=[
                ("Delirium Tablet + Instill Share", 2.2 * cost_mult, chaos_ex, chaos_icon, f"{tier_label} fog/delirium setup"),
                ("Waystone Rolling Currency", 8.0 * cost_mult, exalted_ex, exalted_icon, "Roll rarity & rare monsters"),
            ],
            drop_items=[
                ("Simulacrum Splinter", 16.0 * drop_mult, sim_splinter_ex, sim_splinter_icon, "~1 Simulacrum per 18 maps (1.0 live)"),
                ("Concentrated Liquid Isolation", 0.06 * drop_mult, conc_isolation_ex, conc_isolation_icon, "~1 per 16 maps"),
                ("Concentrated Liquid Suffering", 0.14 * drop_mult, conc_suffering_ex, conc_suffering_icon, "~1 per 7 maps"),
                ("Concentrated Liquid Fear", 0.35 * drop_mult, conc_fear_ex, conc_fear_icon, "Frequent mid-high tier"),
                ("Liquid Despair", 0.85 * drop_mult, liquid_despair_ex, liquid_despair_icon, "Steady Reforge fodder"),
                ("Divine Orb", 0.07 * drop_mult, divine_ex, divine_icon, "Raw drop from delirious rares"),
            ],
            tips=[
                "Prioritize +% rare monsters and monster effectiveness on Delirium tablets.",
                "Check Craft Scanner for 3:1 Liquid Emotion Reforging Bench arbitrage.",
            ],
            sample_note="Calibrated to 100-map Delirium fog testing (steady liquid emotion income).",
        ),
        # 3. Ritual Altar Omen Hunting
        _build_strategy(
            strategy_id="ritual_omens",
            name="Ritual Altar Omen Hunting",
            focus="High-Value Crafting Omens",
            icon=omen_whittling_icon,
            difficulty="Easy",
            variance_level="High",
            unit_label="map",
            runs_per_hour=maps_per_hour,
            cost_items=[
                ("Ritual Tablet Share", 2.0 * cost_mult, chaos_ex, chaos_icon, f"{tier_label} ritual deferral setup"),
                ("Tribute Reroll / Rolling", 6.0 * cost_mult, exalted_ex, exalted_icon, "Waystone prep"),
            ],
            drop_items=[
                ("Omen of Whittling", 0.015 * drop_mult, omen_whittling_ex, omen_whittling_icon, "~1.5 per 100 maps"),
                ("Omen of Sinistral Erasure", 0.012 * drop_mult, sin_erasure_ex, sin_erasure_icon, "1.0 high-demand prefix erasure"),
                ("Omen of Light", 0.008 * drop_mult, omen_light_ex, omen_light_icon, "~0.8 per 100 maps"),
                ("Omen of Dextral Crystallisation", 0.12 * drop_mult, dex_cryst_ex, dex_cryst_icon, "Steady 1.0 Essence-swap omen"),
                ("Omen of Chaotic Rarity", 0.004 * drop_mult, omen_chaotic_ex, omen_chaotic_icon, "Jackpot (~0.4 per 100 maps)"),
                ("Bloodbound Essence", 0.40 * drop_mult, bloodbound_ex, bloodbound_icon, "Mid-value altar reward"),
                ("Chaos Orb", 1.4 * drop_mult, chaos_ex, chaos_icon, "Common altar currency"),
            ],
            tips=[
                "Always save enough tribute to defer rare Omens (Whittling, Light, Chaotic).",
                "Expect dry streaks — profit is heavily concentrated in jackpot Omen hits.",
            ],
            sample_note="High-variance 100-map Ritual estimate; jackpot Omens drive ~65% of EV.",
        ),
        # 4. Trial of Chaos (10-Round Soul Cores)
        _build_strategy(
            strategy_id="trial_of_chaos",
            name="Trial of Chaos (10-Round Soul Cores)",
            focus="Soul Cores & Trialmaster",
            icon=azcapa_icon,
            difficulty="Hard",
            variance_level="Medium",
            unit_label="run",
            runs_per_hour=maps_per_hour * 0.35,
            cost_items=[
                ("Inscribed Ultimatum (10-round)", 1.5 * cost_mult, chaos_ex, chaos_icon, "Entry cost scaled by tier"),
                ("Run Prep / Buff Cost", 5.0 * cost_mult, exalted_ex, exalted_icon, "Mod filtering / safety"),
            ],
            drop_items=[
                ("Common Soul Core (median)", 2.4 * drop_mult, common_core_ex, common_core_icon, "Median of common Soul Cores"),
                ("Soul Core of Azcapa", 0.22 * drop_mult, azcapa_ex, azcapa_icon, "Rare spirit/rarity core"),
                ("Tzamoto's Soul Core of Ferocity", 0.06 * drop_mult, tzamoto_ex, tzamoto_icon, "High-tier jackpot core"),
                ("Divine Orb", 0.18 * drop_mult, divine_ex, divine_icon, "Round completion currency"),
                ("Chaos Orb", 2.5 * drop_mult, chaos_ex, chaos_icon, "Baseline run currency"),
            ],
            tips=[
                "Runs take ~12–15 min; scale speed with high single-target boss DPS.",
                "One death forfeits the entire run's rewards — avoid lethal debuff stacks.",
            ],
            sample_note="Calibrated per full 10-round run (~35% of your map/hr clear pace).",
        ),
        # 5. Trial of the Sekhemas (4-Floor Relics & Jewels)
        _build_strategy(
            strategy_id="trial_of_sekhemas",
            name="Trial of the Sekhemas (4-Floor Jewels)",
            focus="Time-Lost Jewels & Relics",
            icon=against_darkness_icon,
            difficulty="Medium",
            variance_level="High",
            unit_label="run",
            runs_per_hour=maps_per_hour * 0.33,
            cost_items=[
                ("Djinn Barya (Lv80+ 4-Floor)", 2.5 * cost_mult, chaos_ex, chaos_icon, "4-floor entry token"),
                ("Relic Setup Amortized", 0.08 * cost_mult, divine_ex, divine_icon, "Amortized relic quantity investment"),
            ],
            drop_items=[
                ("Against the Darkness", 0.18 * drop_mult, against_darkness_ex, against_darkness_icon, "Zarokh jewel drop"),
                ("Controlled Metamorphosis", 0.22 * drop_mult, controlled_meta_ex, controlled_meta_icon, "Unique jewel pool"),
                ("Divine Orb", 0.45 * drop_mult, divine_ex, divine_icon, "Floor 4 chest & jewel flips"),
                ("Chaos Orb", 3.0 * drop_mult, chaos_ex, chaos_icon, "Room chest currency"),
            ],
            tips=[
                "Stack Honour Resistance (75%) and Relic Quantity before farming 4-floor runs.",
                "Skipping optional rooms cuts run time sharply and boosts div/hr.",
            ],
            sample_note="Calibrated per 4-floor Zarokh run (~33% of your map/hr clear pace).",
        ),
        # 6. Essence & Expedition Mapping
        _build_strategy(
            strategy_id="expedition_essence",
            name="Essence & Expedition Mapping",
            focus="High-Tier Essences",
            icon=essence_horror_icon,
            difficulty="Easy",
            variance_level="Low",
            unit_label="map",
            runs_per_hour=maps_per_hour,
            cost_items=[
                ("Essence / Expedition Tablet", 1.2 * cost_mult, chaos_ex, chaos_icon, f"{tier_label} tablet investment"),
                ("Waystone Rolling Currency", 4.0 * cost_mult, exalted_ex, exalted_icon, "Low upfront rolling cost"),
            ],
            drop_items=[
                ("Essence of Horror", 0.14 * drop_mult, essence_horror_ex, essence_horror_icon, "Top crafting essence"),
                ("Essence of Hysteria", 0.18 * drop_mult, essence_hysteria_ex, essence_hysteria_icon, "High-demand caster essence"),
                ("Bloodbound Essence", 0.35 * drop_mult, bloodbound_ex, bloodbound_icon, "Reliable mid essence"),
                ("Divine Orb", 0.05 * drop_mult, divine_ex, divine_icon, "Occasional raw drop"),
                ("Chaos Orb", 1.5 * drop_mult, chaos_ex, chaos_icon, "Baseline map currency"),
            ],
            tips=[
                "Great low-investment starter farm for fresh endgame builds.",
                "Sell Horror/Hysteria directly — Craft Scanner shows Horror slam is negative EV.",
            ],
            sample_note="Calibrated to 100-map low-budget Essence/Expedition runs.",
        ),
        # 7. Citadel Boss Rush & Lv20 Gems
        _build_strategy(
            strategy_id="citadel_boss_rush",
            name="Citadel Boss Rush & Lv20 Gems",
            focus="Pinnacle Gems & Orbs",
            icon=uncut_skill20_icon,
            difficulty="Hard",
            variance_level="High",
            unit_label="map",
            runs_per_hour=maps_per_hour * 0.75,
            cost_items=[
                ("High-Tier Waystones & Pathing", 2.8 * cost_mult, chaos_ex, chaos_icon, "Atlas pathing to Citadels"),
                ("Boss Roll / Setup", 0.08 * cost_mult, divine_ex, divine_icon, "Amortized boss juice"),
            ],
            drop_items=[
                ("Uncut Skill Gem (Level 20)", 0.11 * drop_mult, uncut_skill20_ex, uncut_skill20_icon, "Sell raw (avoid -EV Vaal)"),
                ("Uncut Spirit Gem (Level 20)", 0.09 * drop_mult, uncut_spirit20_ex, uncut_spirit20_icon, "Sell raw for steady cash"),
                ("Fracturing Orb", 0.06 * drop_mult, fracturing_ex, fracturing_icon, "Rare high-value orb"),
                ("Divine Orb", 0.12 * drop_mult, divine_ex, divine_icon, "Boss & elite drops"),
            ],
            tips=[
                "Rush straight to boss nodes on high-tier waystones for faster cycle times.",
                "Sell Uncut Lv20 gems raw — Vaaling below ~11 div Lv21 price is negative EV.",
            ],
            sample_note="Calibrated to boss-rush pace (~75% of standard map clear speed).",
        ),
        # 8. Conquerors Castle Rushing & Warlord Farm (PoE 2 1.0 league mechanic)
        _build_strategy(
            strategy_id="conquerors_castle_rush",
            name="Conquerors Castle Rushing & Warlords",
            focus="1.0 Warlords & Sovereign Jewels",
            icon=pale_sovereign_icon or omen_hunt_icon,
            difficulty="Hard",
            variance_level="Medium",
            unit_label="map",
            runs_per_hour=maps_per_hour * 0.90,
            cost_items=[
                ("Waystone + Castle Rush Setup", 2.0 * cost_mult, chaos_ex, chaos_icon, f"{tier_label} Conqueror rushing cost"),
                ("Rolling / Rarity Prep", 8.0 * cost_mult, exalted_ex, exalted_icon, "Aim for ~100% Item Rarity gear"),
            ],
            drop_items=[
                ("Pale Sovereign's Demand", 0.035 * drop_mult, pale_sovereign_ex, pale_sovereign_icon, "Sevira pinnacle chase jewel"),
                ("Omen of the Hunt", 0.015 * drop_mult, omen_hunt_ex, omen_hunt_icon, "High-value 1.0 league Omen"),
                ("Fracturing Orb", 0.05 * drop_mult, fracturing_ex, fracturing_icon, "Castle treasury currency"),
                ("Divine Orb", 0.22 * drop_mult, divine_ex, divine_icon, "Warlord & treasury raw drops"),
                ("Chaos Orb", 2.2 * drop_mult, chaos_ex, chaos_icon, "Steady currency return"),
            ],
            tips=[
                "Rush enemy castles quickly to farm Warlord treasury rooms and Sevira encounters.",
                "Stack ~100% Increased Item Rarity on gear to scale treasury drop tables (Maxroll 1.0 guide).",
            ],
            sample_note="PoE 2 1.0 Conquerors league mechanic estimate (Maxroll & community 30+ div/hr benchmarks).",
        ),
        # 9. City Expedition & Grand Remnants (PoE 2 1.0 S-tier farm)
        _build_strategy(
            strategy_id="city_expedition_grand",
            name="City Expedition & Grand Remnants",
            focus="Perfect Essences & Echoes",
            icon=abyss_echo_icon or perf_battle_icon,
            difficulty="Hard",
            variance_level="Medium",
            unit_label="map",
            runs_per_hour=maps_per_hour * 0.85,
            cost_items=[
                ("Expedition Tablets (City Biome)", 3.2 * cost_mult, chaos_ex, chaos_icon, f"{tier_label} City remnant setup"),
                ("Waystone Rolling Currency", 10.0 * cost_mult, exalted_ex, exalted_icon, "High pack-size & rarity rolls"),
            ],
            drop_items=[
                ("Omen of Abyssal Echoes", 0.09 * drop_mult, abyss_echo_ex, abyss_echo_icon, "1.0 Well of Souls unveil omen"),
                ("Perfect Essence of Battle", 0.55 * drop_mult, perf_battle_ex, perf_battle_icon, "Top weapon crafting essence"),
                ("Perfect Essence of Haste", 0.45 * drop_mult, perf_haste_ex, perf_haste_icon, "High-liquidity speed essence"),
                ("Fracturing Orb", 0.04 * drop_mult, fracturing_ex, fracturing_icon, "Grand remnant bonus drop"),
                ("Divine Orb", 0.25 * drop_mult, divine_ex, divine_icon, "City remnant chest multiplier"),
                ("Chaos Orb", 3.0 * drop_mult, chaos_ex, chaos_icon, "Steady currency baseline"),
            ],
            tips=[
                "Run City-biome maps and sequence multiplier remnants first for peak chest EV.",
                "Feed dropped Perfect Essences & Omen of Abyssal Echoes into Craft Scanner weapon routes.",
            ],
            sample_note="PoE 2 1.0 S-tier Expedition benchmark calibrated to live poe.ninja prices.",
        ),
    ]

    strategies_raw.sort(key=lambda x: x.get("div_per_hour", 0), reverse=True)

    meta_shifts: list[dict[str, Any]] = []
    try:
        from backend.live_economy import compute_meta_shifts

        meta_shifts = compute_meta_shifts(snap)
    except Exception:
        meta_shifts = []

    ls = live_status or {}
    live_pace = {
        "available": float(ls.get("live_maps_per_hour") or 0.0) >= 4.0,
        "live_maps_per_hour": float(ls.get("live_maps_per_hour") or 0.0),
        "maps_completed": int(ls.get("maps_completed") or 0),
        "deaths": int(ls.get("deaths") or 0),
        "character_name": str(ls.get("character_name") or ""),
    }

    return {
        "league": snap.get("league", ""),
        "maps_per_hour": maps_per_hour,
        "tablet_tier": tier,
        "completion_rate_pct": completion_rate_pct,
        "starting_budget_div": starting_budget_div,
        "live_pace": live_pace,
        "meta_shifts": meta_shifts,
        "rates": rates,
        "methodology": "Live poe.ninja prices × calibrated 100-map / 100-run community averages",
        "strategies": strategies_raw,
    }
