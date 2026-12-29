"""
backend/economy_studio/craft_ev.py

Pure stateless Python 3.12 Craft EV & "Craft vs. Buy" calculator.
Stdlib only — no external dependencies.
"""

from __future__ import annotations

from typing import Any


# ---------------------------------------------------------------------------
# 1. calc_craft_ev
# ---------------------------------------------------------------------------

def calc_craft_ev(
    inputs: list[dict[str, Any]],
    outcomes: list[dict[str, Any]],
    fee_rate: float = 0.0,
) -> dict[str, Any]:
    """
    Stateless Craft Expected-Value calculator.

    Parameters
    ----------
    inputs : list of {"name": str, "qty": float, "price_ex": float}
    outcomes : list of {"name": str, "prob": float, "value_ex": float}
    fee_rate : float in [0.0, 0.5]

    Returns
    -------
    dict with total_cost_ex, expected_value_ex, net_profit_ex, roi_pct, warnings
    """
    warnings: list[str] = []

    # --- total cost ---
    total_cost_ex: float = 0.0
    for item in inputs:
        qty = max(0.0, float(item.get("qty", 0)))
        price_ex = max(0.0, float(item.get("price_ex", 0)))
        total_cost_ex += qty * price_ex

    # --- expected value ---
    expected_value_ex: float = 0.0
    prob_sum: float = 0.0
    for outcome in outcomes:
        prob = max(0.0, float(outcome.get("prob", 0)))
        value_ex = max(0.0, float(outcome.get("value_ex", 0)))
        expected_value_ex += prob * value_ex
        prob_sum += prob

    if outcomes and abs(prob_sum - 1.0) > 0.02:
        warnings.append(
            f"Outcome probabilities sum to {prob_sum:.3f} (expected 1.0)."
        )

    # --- clamp fee_rate ---
    fee_rate = max(0.0, min(0.5, float(fee_rate)))

    # --- net profit & ROI ---
    net_profit_ex: float = expected_value_ex * (1.0 - fee_rate) - total_cost_ex
    roi_pct: float = (net_profit_ex / total_cost_ex * 100.0) if total_cost_ex > 0 else 0.0

    return {
        "total_cost_ex": round(total_cost_ex, 2),
        "expected_value_ex": round(expected_value_ex, 2),
        "net_profit_ex": round(net_profit_ex, 2),
        "roi_pct": round(roi_pct, 1),
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 2. _lookup_ex
# ---------------------------------------------------------------------------

def _lookup_ex(
    economy_index: Any,
    names: tuple[str, ...],
    fallback_ex: float,
) -> tuple[str, float, str | None]:
    """
    Safely inspect *economy_index* (may be None or an object exposing
    ``get_price_ex(name)`` / ``get_icon(name)`` or a ``_snap`` dict with
    ``currency_prices``).

    Returns the first matching ``(matched_name, price_ex, icon)`` tuple,
    or ``(names[0], fallback_ex, None)`` when nothing is found.
    """
    if economy_index is None:
        return (names[0], fallback_ex, None)

    # Try method-based lookup first
    get_price_ex = getattr(economy_index, "get_price_ex", None)
    get_icon = getattr(economy_index, "get_icon", None)

    if callable(get_price_ex):
        for name in names:
            try:
                price = get_price_ex(name)
                if price is not None and float(price) > 0:
                    icon: str | None = None
                    if callable(get_icon):
                        try:
                            icon = get_icon(name)
                        except Exception:
                            pass
                    return (name, float(price), icon)
            except Exception:
                continue

    # Try _snap["currency_prices"] dict-style lookup
    snap = getattr(economy_index, "_snap", None)
    if isinstance(snap, dict):
        currency_prices = snap.get("currency_prices")
        if isinstance(currency_prices, dict):
            for name in names:
                entry = currency_prices.get(name)
                if entry is not None:
                    try:
                        if isinstance(entry, dict):
                            price = float(entry.get("ex", entry.get("price_ex", 0)))
                        else:
                            price = float(entry)
                        if price > 0:
                            return (name, price, None)
                    except (TypeError, ValueError):
                        continue

    # Fallback
    return (names[0], fallback_ex, None)


# ---------------------------------------------------------------------------
# 3. estimate_rare_craft_vs_buy
# ---------------------------------------------------------------------------

def estimate_rare_craft_vs_buy(
    slot: str,
    target_mods: list[str],
    budget_tier: str,
    economy_index: Any = None,
) -> dict[str, Any]:
    """
    Estimate whether crafting or buying a rare item is more efficient.

    Parameters
    ----------
    slot : str
        Equipment slot (e.g. "Weapon 1", "Body Armour", "Amulet", …).
    target_mods : list[str]
        Desired modifiers (up to 6 are kept).
    budget_tier : str
        One of "budget", "mid", "endgame" (case-insensitive).
    economy_index : Any, optional
        Live economy index object (duck-typed).

    Returns
    -------
    dict with slot, budget_tier, craft_cost_ex, craft_cost_div,
    estimated_buy_div, estimated_buy_ex, savings_div, verdict,
    materials, steps, target_mods.
    """
    tier: str = budget_tier.strip().lower()
    if tier not in ("budget", "mid", "endgame"):
        tier = "mid"

    # ------------------------------------------------------------------ #
    # Slot classification & icons
    # ------------------------------------------------------------------ #
    slot_lower = slot.strip().lower()
    is_jewelry = slot_lower in {"amulet", "ring", "ring 1", "ring 2", "belt"}
    is_amulet = slot_lower == "amulet"

    slot_icon_map: dict[str, str] = {
        "weapon 1": "/api/pob-assets/icon_weapon.png",
        "weapon 2": "/api/pob-assets/icon_shield.png",
        "helmet": "/api/pob-assets/icon_helmet.png",
        "body armour": "/api/pob-assets/icon_body_armour.png",
        "body armour 1": "/api/pob-assets/icon_body_armour.png",
        "gloves": "/api/pob-assets/icon_gloves.png",
        "boots": "/api/pob-assets/icon_boots.png",
        "amulet": "/api/pob-assets/icon_amulet.png",
        "ring": "/api/pob-assets/icon_ring_left.png",
        "ring 1": "/api/pob-assets/icon_ring_left.png",
        "ring 2": "/api/pob-assets/icon_ring_right.png",
        "belt": "/api/pob-assets/icon_belt.png",
    }
    base_icon = slot_icon_map.get(slot_lower, "/api/pob-assets/icon_weapon.png")

    slot_base_price_mult: dict[str, float] = {
        "weapon 1": 1.6,
        "body armour": 1.45,
        "body armour 1": 1.45,
        "amulet": 1.4,
        "weapon 2": 1.2,
        "helmet": 1.1,
        "belt": 1.0,
        "ring": 0.9,
        "ring 1": 0.9,
        "ring 2": 0.9,
        "gloves": 0.85,
        "boots": 0.95,
    }
    base_mult = slot_base_price_mult.get(slot_lower, 1.0)

    # ------------------------------------------------------------------ #
    # Economy lookups (using real live cache names for prices & icons)
    # ------------------------------------------------------------------ #
    ex_per_div: float = float(getattr(economy_index, "ex_per_div", 0.0) or 360.0)

    chaos_name, chaos_ex, chaos_icon = _lookup_ex(
        economy_index, ("Chaos Orb",), 15.5
    )

    if tier == "endgame":
        ess_names: tuple[str, ...] = (
            "Perfect Essence of Battle",
            "Perfect Essence of Haste",
            "Essence of Horror",
            "Essence of Hysteria",
            "Bloodbound Essence",
        )
        ess_fallback: float = 35.0
    elif tier == "mid":
        ess_names = (
            "Perfect Essence of Haste",
            "Perfect Essence of Battle",
            "Perfect Essence of Enhancement",
            "Essence of the Breach",
            "Greater Essence of Sorcery",
        )
        ess_fallback = 30.0
    else:
        ess_names = (
            "Greater Essence of Sorcery",
            "Greater Essence of the Mind",
            "Greater Essence of Flames",
            "Greater Essence of Ice",
            "Lesser Essence of the Mind",
        )
        ess_fallback = 1.0

    ess_name, ess_ex, ess_icon = _lookup_ex(economy_index, ess_names, ess_fallback)

    # Omen selection per tier (PoE 2 1.0 Crystallisation / Necromancy / Whittling)
    if tier == "endgame":
        omen_names: tuple[str, ...] = (
            "Omen of Dextral Crystallisation",
            "Omen of Sinistral Necromancy",
            "Omen of Whittling",
            "Omen of Dextral Erasure",
        )
        omen_fallback: float = 106.0
    elif tier == "mid":
        omen_names = (
            "Omen of Sinistral Crystallisation",
            "Omen of Dextral Crystallisation",
            "Omen of Dextral Exaltation",
            "Omen of Sinistral Exaltation",
        )
        omen_fallback = 63.0
    else:
        omen_names = ()
        omen_fallback = 0.0

    omen_name, omen_ex, omen_icon = _lookup_ex(
        economy_index, omen_names, omen_fallback
    ) if omen_names else ("", 0.0, None)

    # Slot-aware socket/quality upgrade: Runes for Weapon/Armour, Catalysts for Jewelry!
    if is_jewelry:
        upgrade_kind = "Catalyst"
        upg_names: tuple[str, ...] = (
            "Adaptive Catalyst",
            "Neural Catalyst",
            "Reaver Catalyst",
            "Chayula's Catalyst",
        )
        upg_fallback = 12.0
    else:
        upgrade_kind = "Rune"
        upg_names = (
            "Greater Iron Rune",
            "Greater Desert Rune",
            "Greater Glacial Rune",
            "Greater Mind Rune",
        )
        upg_fallback = 3.0

    upg_name, upg_ex, upg_icon = _lookup_ex(economy_index, upg_names, upg_fallback)

    _, exalt_ex, exalt_icon = _lookup_ex(
        economy_index, ("Exalted Orb",), 1.0
    )

    # ------------------------------------------------------------------ #
    # Build material list per tier & slot
    # ------------------------------------------------------------------ #
    materials: list[dict[str, Any]] = []
    craft_cost_ex: float = 0.0

    def _add_material(name: str, qty: float, unit_ex: float, icon: str | None = None) -> None:
        nonlocal craft_cost_ex
        total = qty * unit_ex
        craft_cost_ex += total
        materials.append({
            "name": name,
            "qty": qty,
            "unit_ex": round(unit_ex, 2),
            "total_ex": round(total, 2),
            "icon": icon,
        })

    if tier == "budget":
        _add_material(f"{slot} Base", 1, round(5.0 * base_mult, 1), base_icon)
        _add_material(ess_name, 1, ess_ex, ess_icon)
        _add_material("Exalted Orb", 3, exalt_ex, exalt_icon)
        _add_material(upg_name, 2 if is_jewelry else 1, upg_ex, upg_icon)

    elif tier == "mid":
        _add_material(f"High-ilvl {slot} Base", 1, round(24.0 * base_mult, 1), base_icon)
        _add_material(ess_name, 2, ess_ex, ess_icon)
        _add_material(chaos_name, 4, chaos_ex, chaos_icon)
        _add_material("Exalted Orb", 6, exalt_ex, exalt_icon)
        if omen_ex > 0:
            _add_material(omen_name, 1, omen_ex, omen_icon)
        _add_material(upg_name, 4 if is_jewelry else 2, upg_ex, upg_icon)

    else:  # endgame
        _add_material(f"Exceptional {slot} Base", 1, round(160.0 * base_mult, 1), base_icon)
        _add_material(ess_name, 2, ess_ex, ess_icon)
        _add_material(chaos_name, 10, chaos_ex, chaos_icon)
        _add_material("Exalted Orb", 10, exalt_ex, exalt_icon)
        if omen_ex > 0:
            _add_material(omen_name, 1, omen_ex, omen_icon)
        _add_material(upg_name, 8 if is_jewelry else 2, upg_ex, upg_icon)

    # ------------------------------------------------------------------ #
    # Slot demand multiplier & buy estimate
    # ------------------------------------------------------------------ #
    high_demand_slots = {"weapon 1", "amulet", "body armour", "body armour 1", "helmet"}
    low_demand_slots = {"belt", "gloves", "boots", "ring", "ring 1", "ring 2"}

    if slot_lower in high_demand_slots:
        slot_multiplier = 1.45
    elif slot_lower in low_demand_slots:
        slot_multiplier = 0.85
    else:
        slot_multiplier = 1.0

    mod_count = max(1, len(target_mods))
    mod_multiplier = 1.0 + (mod_count - 1) * 0.12

    if tier == "budget":
        tier_buy_mult = 1.35
    elif tier == "mid":
        tier_buy_mult = 1.20
    else:
        tier_buy_mult = 1.10

    estimated_buy_div: float = (
        craft_cost_ex * tier_buy_mult * slot_multiplier * mod_multiplier
    ) / ex_per_div

    craft_cost_div: float = craft_cost_ex / ex_per_div if ex_per_div > 0 else 0.0
    savings_div: float = round(estimated_buy_div - craft_cost_div, 2)

    if craft_cost_div < estimated_buy_div * 0.85:
        verdict = "CRAFT"
    elif craft_cost_div > estimated_buy_div * 1.15:
        verdict = "BUY"
    else:
        verdict = "CLOSE"

    # ------------------------------------------------------------------ #
    # Crafting steps (slot-aware PoE 2 instructions)
    # ------------------------------------------------------------------ #
    finish_step = (
        f"Quality to 20% using {upg_name} (Catalysts scale matching jewelry affixes)."
        if is_jewelry
        else f"Socket {upg_name} into open Rune sockets to finalize stats."
    )
    if is_amulet:
        finish_step += " Don't forget to Anoint a key notable with Liquid Emotions!"

    if tier == "budget":
        steps = [
            f"Acquire a clean {slot} base and apply {ess_name} to guarantee a core mod.",
            "Slam up to 3 Exalted Orbs to fill open affixes toward target stats.",
            finish_step,
        ]
    elif tier == "mid":
        steps = [
            f"Start with a high-ilvl {slot} base and roll strong Magic mods before promoting to Rare.",
            f"Use {omen_name or 'Omen of Sinistral/Dextral Crystallisation'} + {ess_name} to safely replace 1 weak mod on the chosen side (1-Essence limit in PoE 2 1.0).",
            f"Use up to 4× {chaos_name} and finish open affixes with Exalted Orbs.",
            finish_step,
        ]
    else:
        steps = [
            f"Start with an exceptional ilvl 81+ {slot} base (optionally Fracture your best T1 mod first).",
            f"Apply {omen_name or 'Omen of Dextral Crystallisation'} + {ess_name} to lock the signature mod safely (1-Essence limit), protecting the opposite side.",
            f"Finish with Well of Souls Desecration (Sinistral/Dextral Necromancy) or {chaos_name}/Exalted Orbs until target mods ({min(len(target_mods), 6)}) land.",
            finish_step,
        ]

    return {
        "slot": slot,
        "budget_tier": tier,
        "craft_cost_ex": round(craft_cost_ex, 1),
        "craft_cost_div": round(craft_cost_div, 2),
        "estimated_buy_div": round(estimated_buy_div, 2),
        "estimated_buy_ex": round(estimated_buy_div * ex_per_div, 1),
        "savings_div": savings_div,
        "verdict": verdict,
        "socket_upgrade": {
            "kind": upgrade_kind,
            "name": upg_name,
            "icon": upg_icon,
            "price_ex": round(upg_ex, 2),
        },
        "materials": materials,
        "steps": steps,
        "target_mods": list(target_mods)[:6],
    }
