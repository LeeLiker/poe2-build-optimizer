"""
backend/economy_studio/atlas_session.py

Persistent Atlas Farm Session tracker and hybrid Atlas plan computation
for Path of Exile 2 live economy integration.
"""

import json
import os
import time
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

OVERLAP_MULTIPLIERS: dict[int, float] = {1: 1.0, 2: 1.38, 3: 1.72, 4: 1.98}

ALLOWED_MECHANICS: list[str] = [
    "breach",
    "delirium",
    "ritual",
    "expedition",
    "boss_irradiated",
]

MECHANIC_LABELS: dict[str, str] = {
    "breach": "Breach",
    "delirium": "Delirium",
    "ritual": "Ritual",
    "expedition": "Expedition",
    "boss_irradiated": "Boss (Irradiated)",
}

# Fallback tablet costs in Chaos (amortised per map) when live prices unavailable
FALLBACK_TABLET_COST_EX: dict[str, float] = {
    "breach": 38.0,
    "delirium": 44.0,
    "ritual": 48.0,
    "expedition": 30.0,
    "boss_irradiated": 52.0,
}

# Fallback unit prices in Ex for quick-drop presets
FALLBACK_PRESET_PRICES: dict[str, float] = {
    "Divine Orb": 360.0,
    "Chaos Orb": 15.7,
    "Breachstone": 339.0,
    "Breach Splinter": 0.82,
    "Reaver Catalyst": 112.0,
    "Concentrated Liquid Isolation": 1577.0,
    "Concentrated Liquid Suffering": 490.0,
    "Liquid Despair": 51.0,
    "Omen of Whittling": 1809.0,
    "Omen of Light": 6732.0,
    "Soul Core of Azcapa": 512.0,
    "Tzamoto's Soul Core of Ferocity": 1360.0,
    "Against the Darkness": 1325.0,
    "Essence of Horror": 327.0,
    "Essence of Hysteria": 217.0,
    "Uncut Skill Gem (Level 20)": 1223.0,
    "Fracturing Orb": 1120.0,
}

# Strategy-specific quick-drop presets
STRATEGY_PRESETS: dict[str, list[dict[str, Any]]] = {
    "breach": [
        {"name": "Divine Orb", "qty": 1.0, "unit_ex": 1.0},
        {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 0.04},
        {"name": "Breachstone", "qty": 1.0, "unit_ex": 0.15},
        {"name": "Breach Splinter", "qty": 50.0, "unit_ex": 0.008},
        {"name": "Reaver Catalyst", "qty": 1.0, "unit_ex": 0.5},
    ],
    "delirium": [
        {"name": "Divine Orb", "qty": 1.0, "unit_ex": 1.0},
        {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 0.04},
        {"name": "Concentrated Liquid Isolation", "qty": 1.0, "unit_ex": 0.35},
        {"name": "Concentrated Liquid Suffering", "qty": 1.0, "unit_ex": 0.35},
        {"name": "Liquid Despair", "qty": 1.0, "unit_ex": 0.25},
    ],
    "ritual": [
        {"name": "Divine Orb", "qty": 1.0, "unit_ex": 1.0},
        {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 0.04},
        {"name": "Omen of Whittling", "qty": 1.0, "unit_ex": 1.2},
        {"name": "Omen of Light", "qty": 1.0, "unit_ex": 0.8},
    ],
    "trial_of_chaos": [
        {"name": "Divine Orb", "qty": 1.0, "unit_ex": 1.0},
        {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 0.04},
        {"name": "Soul Core of Azcapa", "qty": 1.0, "unit_ex": 2.0},
        {"name": "Tzamoto's Soul Core of Ferocity", "qty": 1.0, "unit_ex": 3.5},
    ],
    "trial_of_sekhemas": [
        {"name": "Divine Orb", "qty": 1.0, "unit_ex": 1.0},
        {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 0.04},
        {"name": "Against the Darkness", "qty": 1.0, "unit_ex": 1325.0},
    ],
    "expedition": [
        {"name": "Divine Orb", "qty": 1.0, "unit_ex": 1.0},
        {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 0.04},
        {"name": "Essence of Horror", "qty": 1.0, "unit_ex": 0.6},
        {"name": "Essence of Hysteria", "qty": 1.0, "unit_ex": 0.45},
    ],
    "essence": [
        {"name": "Divine Orb", "qty": 1.0, "unit_ex": 1.0},
        {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 0.04},
        {"name": "Essence of Horror", "qty": 1.0, "unit_ex": 0.6},
        {"name": "Essence of Hysteria", "qty": 1.0, "unit_ex": 0.45},
    ],
    "citadel": [
        {"name": "Divine Orb", "qty": 1.0, "unit_ex": 1.0},
        {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 0.04},
        {"name": "Uncut Skill Gem (Level 20)", "qty": 1.0, "unit_ex": 8.0},
        {"name": "Fracturing Orb", "qty": 1.0, "unit_ex": 1.5},
    ],
}

# Atlas tree priorities per mechanic (ordered by priority)
ATLAS_TREE_PRIORITIES: dict[str, list[str]] = {
    "breach": [
        "Breach nodes cluster density",
        "Map sustain via Breachstone drops",
        "Breach ring radius expansion",
        "Reduced Breach monster life",
        "Increased Breach reward frequency",
    ],
    "delirium": [
        "Delirium mirror node proximity",
        "Increased Delirium reward tiers",
        "Map sustain via Delirium orbs",
        "Reduced Delirium fog spread penalty",
        "Jewel socket density near Delirium",
    ],
    "ritual": [
        "Ritual altar frequency nodes",
        "Increased Tribute gain",
        "Ritual super slab priority",
        "Map completion speed for ritual timers",
        "Reduced ritual sacrifice penalty",
    ],
    "expedition": [
        "Expedition logistics node density",
        "Increased Expedition reward frequency",
        "Logistics contract overlap",
        "Reduced Expedition timer pressure",
        "Greater expedition coin drops",
    ],
    "boss_irradiated": [
        "Boss damage nodes",
        "Irradiated boss reward multiplier",
        "Map sustain via boss kills",
        "Reduced boss fight duration",
        "Increased unique drop rate from bosses",
    ],
}

# Lethal waystone mods to avoid per mechanic
AVOID_MODS: dict[str, list[str]] = {
    "breach": [
        "Monsters reflect elemental damage",
        "Monsters have chance to avoid all damage",
        "Players cannot regenerate life or energy shield",
        "Monsters deal extra damage as physical",
    ],
    "delirium": [
        "Monsters reflect elemental damage",
        "Monsters have on-hit curse effects",
        "Players have reduced recovery rate of life and ES",
        "Monsters are immune to stun while leashing",
    ],
    "ritual": [
        "Monsters reflect elemental damage",
        "Monsters deal damage over time on hit",
        "Players cannot leech",
        "Monsters have increased critical strike multiplier",
    ],
    "expedition": [
        "Monsters reflect elemental damage",
        "Monsters have chance to evade attacks",
        "Players cannot recover mana",
        "Monsters deal splash damage to nearby allies",
    ],
    "boss_irradiated": [
        "Monsters reflect elemental damage",
        "Monsters have increased damage penetration",
        "Players have reduced effect of non-curable curses",
        "Monsters gain onslaught on critical strike",
    ],
}

# Mechanic keyword matching for tablet lookup
MECHANIC_KEYWORDS: dict[str, list[str]] = {
    "breach": ["breach", "xoph", "tablets"],
    "delirium": ["delirium", "mirror", "tablets"],
    "ritual": ["ritual", "altar", "tablets"],
    "expedition": ["expedition", "logistics", "tablets"],
    "boss_irradiated": ["boss", "irradiated", "tablets"],
}


# ---------------------------------------------------------------------------
# AtlasFarmSession
# ---------------------------------------------------------------------------


class AtlasFarmSession:
    """Persistent live PoE 2 Atlas farm session tracker."""

    def __init__(self, path: str | Path = "data/atlas_farm_session.json") -> None:
        self._path = Path(path)
        self._state: dict[str, Any] = self._default_state()
        self._load()

    def _default_state(self) -> dict[str, Any]:
        return {
            "active": False,
            "strategy_id": "",
            "strategy_name": "",
            "expected_div_per_hour": 0.0,
            "started_at": 0.0,
            "stopped_at": 0.0,
            "base_maps_completed": 0,
            "manual_maps_added": 0,
            "base_deaths": 0,
            "drops": [],
            "extra_costs_ex": 0.0,
        }

    def _load(self) -> None:
        """Load state from JSON file with safe fallback."""
        try:
            if self._path.exists():
                with open(self._path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    # Merge with defaults to handle missing keys
                    for key, default_val in self._default_state().items():
                        if key not in loaded:
                            loaded[key] = default_val
                    self._state = loaded
        except (json.JSONDecodeError, OSError, TypeError):
            self._state = self._default_state()

    def _save(self) -> None:
        """Atomically persist state via .tmp + os.replace."""
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self._path.with_suffix(".tmp")
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(self._state, f, indent=2, ensure_ascii=False)
            os.replace(str(tmp_path), str(self._path))
        except OSError:
            pass  # Graceful degradation if filesystem is read-only

    # -- Public properties for state access --

    @property
    def active(self) -> bool:
        return bool(self._state.get("active", False))

    @property
    def strategy_id(self) -> str:
        return str(self._state.get("strategy_id", ""))

    @property
    def strategy_name(self) -> str:
        return str(self._state.get("strategy_name", ""))

    @property
    def expected_div_per_hour(self) -> float:
        return float(self._state.get("expected_div_per_hour", 0.0))

    @property
    def started_at(self) -> float:
        return float(self._state.get("started_at", 0.0))

    @property
    def stopped_at(self) -> float:
        return float(self._state.get("stopped_at", 0.0))

    @property
    def base_maps_completed(self) -> int:
        return int(self._state.get("base_maps_completed", 0))

    @property
    def manual_maps_added(self) -> int:
        return int(self._state.get("manual_maps_added", 0))

    @property
    def base_deaths(self) -> int:
        return int(self._state.get("base_deaths", 0))

    @property
    def drops(self) -> list[dict[str, Any]]:
        return list(self._state.get("drops", []))

    @property
    def extra_costs_ex(self) -> float:
        return float(self._state.get("extra_costs_ex", 0.0))

    # -- Session lifecycle methods --

    def start_session(
        self,
        strategy_id: str,
        strategy_name: str,
        expected_div_hr: float,
        live_status: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Reset session to active state and return summary."""
        self._state = self._default_state()
        self._state["active"] = True
        self._state["strategy_id"] = strategy_id
        self._state["strategy_name"] = strategy_name
        self._state["expected_div_per_hour"] = float(expected_div_hr)
        self._state["started_at"] = time.time()
        self._state["stopped_at"] = 0.0
        self._state["base_maps_completed"] = int(
            (live_status or {}).get("maps_completed") or 0
        )
        self._state["base_deaths"] = int((live_status or {}).get("deaths") or 0)
        self._state["manual_maps_added"] = 0
        self._state["drops"] = []
        self._state["extra_costs_ex"] = 0.0
        self._save()
        return self.get_summary(live_status)

    def log_drop(
        self, item_name: str, qty: float = 1.0, unit_ex: float = 0.0
    ) -> dict[str, Any]:
        """Log a drop entry and persist atomically."""
        drop_entry: dict[str, Any] = {
            "ts": time.time(),
            "name": item_name,
            "qty": float(qty),
            "unit_ex": round(float(unit_ex), 2),
            "total_ex": round(float(qty) * float(unit_ex), 2),
        }
        self._state["drops"].append(drop_entry)
        self._save()
        return drop_entry

    def log_cost(self, label: str, cost_ex: float) -> None:
        """Increment extra costs and persist."""
        self._state["extra_costs_ex"] = float(self._state.get("extra_costs_ex", 0.0)) + max(
            0.0, float(cost_ex)
        )
        self._save()

    def log_map(self, count: int = 1) -> int:
        """Increment manual maps added and return new total."""
        self._state["manual_maps_added"] = int(self._state.get("manual_maps_added", 0)) + max(
            1, int(count)
        )
        self._save()
        return int(self._state["manual_maps_added"])

    def stop_session(self) -> None:
        """Mark session as stopped."""
        self._state["active"] = False
        self._state["stopped_at"] = time.time()
        self._save()

    def get_summary(
        self,
        live_status: dict[str, Any] | None = None,
        ex_per_div: float = 360.0,
        currency_prices: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Compute and return full session summary."""
        now = time.time() if self.active else (self.stopped_at or time.time())
        elapsed_sec = max(0.0, now - self.started_at) if self.started_at > 0 else 0.0
        elapsed_min = round(elapsed_sec / 60.0, 1)

        client_delta = max(
            0, int((live_status or {}).get("maps_completed") or 0) - self.base_maps_completed
        )
        maps_run = client_delta + self.manual_maps_added
        deaths_in_session = max(
            0, int((live_status or {}).get("deaths") or 0) - self.base_deaths
        )

        elapsed_hr = elapsed_sec / 3600.0
        actual_maps_per_hour = (
            round(maps_run / elapsed_hr, 1)
            if elapsed_hr >= (1.0 / 60.0) and maps_run > 0
            else 0.0
        )

        gross_logged_ex = round(
            sum(float(d.get("total_ex") or 0.0) for d in self._state.get("drops", [])), 2
        )
        net_logged_ex = round(gross_logged_ex - self.extra_costs_ex, 2)

        ex_div = ex_per_div if ex_per_div and ex_per_div > 0 else 360.0
        actual_div = round(net_logged_ex / ex_div, 2)
        actual_div_per_hour = (
            round(actual_div / elapsed_hr, 2) if elapsed_hr >= (1.0 / 60.0) else 0.0
        )

        variance_vs_expected_pct = (
            round(
                ((actual_div_per_hour - self.expected_div_per_hour) / self.expected_div_per_hour)
                * 100.0,
                1,
            )
            if self.expected_div_per_hour > 0 and elapsed_hr >= (1.0 / 60.0)
            else 0.0
        )

        # Build quick_drop_presets
        quick_drop_presets = self._build_quick_drop_presets(currency_prices)

        # Last 15 drops
        all_drops = self._state.get("drops", [])
        last_15_drops = all_drops[-15:] if len(all_drops) > 15 else all_drops

        return {
            "active": self.active,
            "strategy_id": self.strategy_id,
            "strategy_name": self.strategy_name,
            "started_at": self.started_at,
            "elapsed_min": elapsed_min,
            "maps_run": maps_run,
            "deaths_in_session": deaths_in_session,
            "actual_maps_per_hour": actual_maps_per_hour,
            "gross_logged_ex": gross_logged_ex,
            "extra_costs_ex": self.extra_costs_ex,
            "net_logged_ex": net_logged_ex,
            "actual_div": actual_div,
            "actual_div_per_hour": actual_div_per_hour,
            "expected_div_per_hour": self.expected_div_per_hour,
            "variance_vs_expected_pct": variance_vs_expected_pct,
            "drops": last_15_drops,
            "quick_drop_presets": quick_drop_presets,
        }

    def _build_quick_drop_presets(
        self, currency_prices: dict[str, Any] | None
    ) -> list[dict[str, Any]]:
        """Build strategy-specific quick-drop presets with live pricing."""
        sid = (self.strategy_id or "").lower()
        presets: list[dict[str, Any]] = []
        if sid in STRATEGY_PRESETS:
            presets = list(STRATEGY_PRESETS[sid])
        else:
            for key, vals in STRATEGY_PRESETS.items():
                if key in sid or sid in key:
                    presets = list(vals)
                    break

        if not presets:
            presets = [
                {"name": "Divine Orb", "qty": 1.0, "unit_ex": 360.0},
                {"name": "Chaos Orb", "qty": 5.0, "unit_ex": 15.7},
                {"name": "Breachstone", "qty": 1.0, "unit_ex": 339.0},
            ]

        result: list[dict[str, Any]] = []
        for preset in presets:
            name = preset["name"]
            qty = preset["qty"]
            unit_ex = self._resolve_price(name, currency_prices)
            result.append({"name": name, "qty": qty, "unit_ex": unit_ex})

        return result

    @staticmethod
    def _resolve_price(item_name: str, currency_prices: dict[str, Any] | None) -> float:
        """Resolve item price in Exalted Orbs from live currency_prices or fallback."""
        if currency_prices and isinstance(currency_prices, dict):
            val = currency_prices.get(item_name)
            if isinstance(val, (int, float)) and val > 0:
                return round(float(val), 2)
            if isinstance(val, dict):
                for key in ("price_ex", "ex", "exalted", "chaos_equiv", "value"):
                    if key in val and isinstance(val[key], (int, float)) and val[key] > 0:
                        return round(float(val[key]), 2)
        return FALLBACK_PRESET_PRICES.get(item_name, 1.0)


# ---------------------------------------------------------------------------
# compute_hybrid_atlas_plan
# ---------------------------------------------------------------------------


def compute_hybrid_atlas_plan(
    economy_index: Any,
    mechanics: list[str],
    tower_overlaps: int = 2,
    maps_per_hour: float = 12.0,
    completion_rate_pct: float = 100.0,
) -> dict[str, Any]:
    """
    Compute a hybrid Atlas plan for PoE 2 with Tower Overlap (1-4) and
    multi-mechanic Precursor Tablet combinations (1-3 mechanics).
    """

    # --- Normalize mechanics ---
    normalized: list[str] = []
    seen: set[str] = set()
    for m in mechanics:
        m_lower = m.strip().lower()
        if m_lower in ALLOWED_MECHANICS and m_lower not in seen:
            normalized.append(m_lower)
            seen.add(m_lower)

    if not normalized:
        normalized = ["breach", "delirium"]

    # Clamp to 1..3
    normalized = normalized[:3]

    # --- Clamp parameters ---
    tower_overlaps = max(1, min(4, int(tower_overlaps)))
    maps_per_hour = max(4.0, min(30.0, float(maps_per_hour)))
    completion_rate_pct = max(50.0, min(100.0, float(completion_rate_pct)))

    overlap_mult = OVERLAP_MULTIPLIERS[tower_overlaps]

    # --- Pull live snapshot from economy_index ---
    snap: dict[str, Any] = getattr(economy_index, "_snap", None) or {}
    currency_prices: dict[str, Any] = snap.get("currency_prices", {}) or {}
    unique_prices: dict[str, Any] = snap.get("unique_prices", {}) or {}
    rates: dict[str, Any] = snap.get("rates", {}) or {}
    ex_per_div = float(rates.get("ex_per_div", 360.0) or 360.0)
    if ex_per_div <= 0:
        ex_per_div = 360.0

    # --- Tablet price lookup ---
    tablet_price_source = "calibrated tablet estimate"
    tablet_prices: dict[str, float] = {}

    for mech in normalized:
        tablet_price = _lookup_tablet_price(mech, unique_prices)
        if tablet_price is not None:
            tablet_prices[mech] = tablet_price
            tablet_price_source = "poe.ninja PrecursorTablets"
        else:
            tablet_prices[mech] = round(float(FALLBACK_TABLET_COST_EX.get(mech, 28.0)), 2)

    # --- Build cost breakdown (tablets + waystone rolling) ---
    cost_breakdown: list[dict[str, Any]] = []
    total_cost_per_map_ex = 0.0

    chaos_unit = _get_live_price(currency_prices, "Chaos Orb", 15.7)
    roll_qty = round(1.0 + 0.6 * tower_overlaps, 2)
    roll_total = round(roll_qty * round(chaos_unit, 2), 2)
    cost_breakdown.append({
        "name": "Waystone Rolling (Chaos equiv.)",
        "qty_per_run": roll_qty,
        "unit_ex": round(chaos_unit, 2),
        "total_ex": roll_total,
    })
    total_cost_per_map_ex += roll_total

    for mech in normalized:
        unit_price = tablet_prices.get(mech, 38.0)
        tablets_per_map = _tablets_per_map_for_mechanic(mech, tower_overlaps)
        total_ex = round(round(tablets_per_map, 4) * round(unit_price, 2), 2)
        cost_breakdown.append({
            "name": f"{MECHANIC_LABELS.get(mech, mech)} Precursor Tablet",
            "qty_per_run": tablets_per_map,
            "unit_ex": unit_price,
            "total_ex": total_ex,
        })
        total_cost_per_map_ex += total_ex

    cost_per_map_ex = round(total_cost_per_map_ex, 2)

    # --- Build drop breakdown ---
    drop_breakdown: list[dict[str, Any]] = []
    raw_gross_per_map_ex = 0.0

    for mech in normalized:
        drops = _estimate_mechanic_drops(mech, currency_prices, ex_per_div, tower_overlaps)
        for drop_entry in drops:
            qty = round(float(drop_entry.get("qty", 0.0)) * overlap_mult, 4)
            unit_p = round(float(drop_entry.get("unit_ex", 0.0)), 2)
            total_ex = round(qty * unit_p, 2)
            drop_breakdown.append({
                "name": drop_entry["name"],
                "qty_per_run": qty,
                "unit_ex": unit_p,
                "total_ex": total_ex,
                "note": MECHANIC_LABELS.get(mech, mech),
            })
            raw_gross_per_map_ex += total_ex

    # --- Apply completion rate penalty ---
    eff_mult = 1.0 - (1.0 - completion_rate_pct / 100.0) * 0.45

    gross_per_map_ex = round(raw_gross_per_map_ex * eff_mult, 2)
    net_per_map_ex = round(gross_per_map_ex - cost_per_map_ex, 2)

    # --- Final metrics ---
    div_per_hour = round((net_per_map_ex * maps_per_hour) / ex_per_div, 2)
    roi_pct = round((net_per_map_ex / cost_per_map_ex) * 100.0, 1) if cost_per_map_ex > 0 else 0.0

    # --- Atlas tree order (top 6 priorities across selected mechanics) ---
    atlas_tree_order = _aggregate_atlas_tree_order(normalized)

    # --- Avoid waystone mods (top 4 lethal mods across selected mechanics) ---
    avoid_waystone_mods = _aggregate_avoid_mods(normalized)

    # --- Mechanic labels ---
    mechanic_labels = [MECHANIC_LABELS.get(m, m) for m in normalized]

    # --- Summary note ---
    summary_note = (
        f"Hybrid plan: {' + '.join(mechanic_labels)} | "
        f"{tower_overlaps} Tower overlap (x{overlap_mult}) | "
        f"{maps_per_hour:.0f} maps/hr | "
        f"{completion_rate_pct:.0f}% completion | "
        f"Net {net_per_map_ex:.2f} ex/map → {div_per_hour:.2f} div/hr"
    )

    return {
        "mechanics": normalized,
        "mechanic_labels": mechanic_labels,
        "tower_overlaps": tower_overlaps,
        "overlap_mult": overlap_mult,
        "maps_per_hour": maps_per_hour,
        "completion_rate_pct": completion_rate_pct,
        "tablet_price_source": tablet_price_source,
        "cost_per_map_ex": cost_per_map_ex,
        "gross_per_map_ex": gross_per_map_ex,
        "net_per_map_ex": net_per_map_ex,
        "div_per_hour": div_per_hour,
        "roi_pct": roi_pct,
        "cost_breakdown": cost_breakdown,
        "drop_breakdown": drop_breakdown,
        "atlas_tree_order": atlas_tree_order,
        "avoid_waystone_mods": avoid_waystone_mods,
        "summary_note": summary_note,
    }


# ---------------------------------------------------------------------------
# Helper functions for compute_hybrid_atlas_plan
# ---------------------------------------------------------------------------


def _lookup_tablet_price(mechanic: str, unique_prices: Any) -> float | None:
    """Look up live PrecursorTablets price from unique_prices (list or dict)."""
    keywords = MECHANIC_KEYWORDS.get(mechanic, [])
    if isinstance(unique_prices, list):
        matches: list[float] = []
        for entry in unique_prices:
            if not isinstance(entry, dict):
                continue
            cat = str(entry.get("category") or "")
            if cat not in ("PrecursorTablets", "UniqueTablets"):
                continue
            nm = str(entry.get("name") or "").lower()
            bt = str(entry.get("base_type") or "").lower()
            if any(kw in nm or kw in bt for kw in keywords):
                p = entry.get("price_ex")
                if isinstance(p, (int, float)) and p > 0:
                    matches.append(float(p))
        if matches:
            matches.sort()
            return round(matches[len(matches) // 2], 2)
        return None
    if isinstance(unique_prices, dict):
        for key, val in unique_prices.items():
            key_lower = key.lower() if isinstance(key, str) else ""
            if isinstance(val, dict) and val.get("category") in ("PrecursorTablets", "UniqueTablets"):
                if any(kw in key_lower for kw in keywords):
                    for price_key in ("price_ex", "ex", "exalted", "chaos_equiv", "value"):
                        price = val.get(price_key)
                        if isinstance(price, (int, float)) and price > 0:
                            return round(float(price), 2)
    return None


def _tablets_per_map_for_mechanic(mechanic: str, tower_overlaps: int) -> float:
    """
    Estimate tablets consumed per map for a given mechanic and tower overlap.
    Higher overlaps mean more tablets per map but better returns.
    """
    # Base tablets per map (before overlap scaling)
    base_tablets: dict[str, float] = {
        "breach": 0.45,
        "delirium": 0.50,
        "ritual": 0.40,
        "expedition": 0.42,
        "boss_irradiated": 0.55,
    }

    base = base_tablets.get(mechanic, 0.45)
    overlap_scale = 1.0 + (tower_overlaps - 1) * 0.25
    return round(base * overlap_scale, 4)


def _estimate_mechanic_drops(
    mechanic: str,
    currency_prices: dict[str, Any],
    ex_per_div: float,
    tower_overlaps: int,
) -> list[dict[str, Any]]:
    """Estimate realistic baseline per-map drops (scaled later by overlap_mult)."""
    drops: list[dict[str, Any]] = []

    div_price = _get_live_price(currency_prices, "Divine Orb", ex_per_div)
    chaos_price = _get_live_price(currency_prices, "Chaos Orb", 15.7)

    if mechanic == "breach":
        splinter_price = _get_live_price(currency_prices, "Breach Splinter", 0.82)
        catalyst_price = _get_live_price(currency_prices, "Reaver Catalyst", 112.0)
        drops.append({"name": "Breach Splinter", "qty": 38.0, "unit_ex": splinter_price})
        drops.append({"name": "Reaver Catalyst", "qty": 0.28, "unit_ex": catalyst_price})
        drops.append({"name": "Divine Orb", "qty": 0.05, "unit_ex": div_price})
        drops.append({"name": "Chaos Orb", "qty": 1.2, "unit_ex": chaos_price})
    elif mechanic == "delirium":
        iso_price = _get_live_price(currency_prices, "Concentrated Liquid Isolation", 1577.0)
        suf_price = _get_live_price(currency_prices, "Concentrated Liquid Suffering", 490.0)
        despair_price = _get_live_price(currency_prices, "Liquid Despair", 51.0)
        drops.append({"name": "Concentrated Liquid Isolation", "qty": 0.04, "unit_ex": iso_price})
        drops.append({"name": "Concentrated Liquid Suffering", "qty": 0.10, "unit_ex": suf_price})
        drops.append({"name": "Liquid Despair", "qty": 0.65, "unit_ex": despair_price})
    elif mechanic == "ritual":
        whittling_price = _get_live_price(currency_prices, "Omen of Whittling", 1809.0)
        light_price = _get_live_price(currency_prices, "Omen of Light", 6732.0)
        drops.append({"name": "Omen of Whittling", "qty": 0.014, "unit_ex": whittling_price})
        drops.append({"name": "Omen of Light", "qty": 0.007, "unit_ex": light_price})
        drops.append({"name": "Chaos Orb", "qty": 1.0, "unit_ex": chaos_price})
    elif mechanic == "expedition":
        horror_price = _get_live_price(currency_prices, "Essence of Horror", 327.0)
        hysteria_price = _get_live_price(currency_prices, "Essence of Hysteria", 217.0)
        drops.append({"name": "Essence of Horror", "qty": 0.12, "unit_ex": horror_price})
        drops.append({"name": "Essence of Hysteria", "qty": 0.16, "unit_ex": hysteria_price})
        drops.append({"name": "Chaos Orb", "qty": 1.1, "unit_ex": chaos_price})
    elif mechanic == "boss_irradiated":
        gem_price = _get_live_price(currency_prices, "Uncut Skill Gem (Level 20)", 1223.0)
        fracturing_price = _get_live_price(currency_prices, "Fracturing Orb", 1120.0)
        drops.append({"name": "Uncut Skill Gem (Level 20)", "qty": 0.06, "unit_ex": gem_price})
        drops.append({"name": "Fracturing Orb", "qty": 0.04, "unit_ex": fracturing_price})
        drops.append({"name": "Divine Orb", "qty": 0.06, "unit_ex": div_price})

    return drops


def _get_live_price(
    currency_prices: dict[str, Any], item_name: str, fallback: float
) -> float:
    """Get live Exalted Orb price for an item from currency_prices dict."""
    if currency_prices and isinstance(currency_prices, dict):
        val = currency_prices.get(item_name)
        if isinstance(val, (int, float)) and val > 0:
            return round(float(val), 2)
        if isinstance(val, dict):
            for key in ("price_ex", "ex", "exalted", "chaos_equiv", "value"):
                if key in val and isinstance(val[key], (int, float)) and val[key] > 0:
                    return round(float(val[key]), 2)
    return fallback


def _aggregate_atlas_tree_order(mechanics: list[str]) -> list[str]:
    """Aggregate and deduplicate atlas tree priorities across mechanics (top 6)."""
    seen: set[str] = set()
    result: list[str] = []

    # Round-robin across mechanics to ensure diversity
    max_len = max(len(ATLAS_TREE_PRIORITIES.get(m, [])) for m in mechanics) if mechanics else 0

    for i in range(max_len):
        for mech in mechanics:
            priorities = ATLAS_TREE_PRIORITIES.get(mech, [])
            if i < len(priorities):
                p = priorities[i]
                if p not in seen:
                    seen.add(p)
                    result.append(p)
                    if len(result) >= 6:
                        return result
    return result[:6]


def _aggregate_avoid_mods(mechanics: list[str]) -> list[str]:
    """Aggregate and deduplicate lethal waystone mods across mechanics (top 4)."""
    seen: set[str] = set()
    result: list[str] = []

    # Round-robin across mechanics
    max_len = max(len(AVOID_MODS.get(m, [])) for m in mechanics) if mechanics else 0

    for i in range(max_len):
        for mech in mechanics:
            mods = AVOID_MODS.get(mech, [])
            if i < len(mods):
                mod = mods[i]
                if mod not in seen:
                    seen.add(mod)
                    result.append(mod)
                    if len(result) >= 4:
                        return result
    return result[:4]
