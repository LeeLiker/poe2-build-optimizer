"""Persistent custom craft recipes & watchlist alert store (stdlib-only)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import time
from typing import Any

DEFAULT_CUSTOM_CRAFTS_PATH = "data/custom_crafts.json"


class CustomCraftsStore:
    """Atomic JSON store for user-defined craft recipes and route watchlist."""

    def __init__(self, path: str | Path = DEFAULT_CUSTOM_CRAFTS_PATH) -> None:
        self._path = Path(path)
        self._data: dict[str, Any] = {"recipes": [], "watchlist": {}}
        self._load()

    def _load(self) -> None:
        try:
            if self._path.is_file():
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    recipes = raw.get("recipes")
                    watchlist = raw.get("watchlist")
                    self._data = {
                        "recipes": [r for r in recipes if isinstance(r, dict)] if isinstance(recipes, list) else [],
                        "watchlist": (
                            {str(k): float(v) for k, v in watchlist.items()}
                            if isinstance(watchlist, dict)
                            else {}
                        ),
                    }
        except (OSError, ValueError, TypeError):
            self._data = {"recipes": [], "watchlist": {}}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_name(f"{self._path.name}.tmp.{os.getpid()}")
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self._path)
        except BaseException:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def list_recipes(self) -> list[dict[str, Any]]:
        return [dict(r) for r in (self._data.get("recipes") or [])]

    def add_recipe(
        self,
        name: str,
        category: str,
        inputs: list[dict[str, Any]],
        outcomes: list[dict[str, Any]],
        cycle_sec: float = 15.0,
        notes: str = "",
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Recipe name is required.")
        if not inputs:
            raise ValueError("At least one input is required.")
        if not outcomes:
            raise ValueError("At least one outcome is required.")

        norm_inputs: list[dict[str, Any]] = []
        for inp in inputs:
            in_name = str(inp.get("name") or "").strip()
            if not in_name:
                continue
            qty = float(inp.get("qty") or 1.0)
            price_ex = float(inp.get("price_ex") or 0.0)
            if qty <= 0 or price_ex < 0:
                raise ValueError(f"Invalid input qty/price for '{in_name}'.")
            norm_inputs.append({"name": in_name, "qty": round(qty, 4), "price_ex": round(price_ex, 2)})
        if not norm_inputs:
            raise ValueError("At least one valid input with a name is required.")

        # Normalize outcome probabilities (accept percentages > 1.0 or fractions)
        raw_outcomes: list[dict[str, Any]] = []
        for out in outcomes:
            o_name = str(out.get("name") or "").strip()
            if not o_name:
                continue
            prob = float(out.get("prob") if out.get("prob") is not None else 1.0)
            val_ex = float(out.get("value_ex") or 0.0)
            if prob < 0 or val_ex < 0:
                raise ValueError(f"Invalid outcome prob/value for '{o_name}'.")
            raw_outcomes.append({"name": o_name, "prob": prob, "value_ex": round(val_ex, 2)})
        if not raw_outcomes:
            raise ValueError("At least one valid outcome with a name is required.")

        total_p = sum(o["prob"] for o in raw_outcomes)
        if total_p <= 0:
            raise ValueError("Outcome probabilities must sum to > 0.")
        norm_outcomes: list[dict[str, Any]] = []
        running = 0.0
        for idx, o in enumerate(raw_outcomes):
            if idx == len(raw_outcomes) - 1:
                p = round(max(0.0, 1.0 - running), 6)
            else:
                p = round(o["prob"] / total_p, 6)
                running += p
            norm_outcomes.append({"name": o["name"], "prob": p, "value_ex": o["value_ex"]})

        recipe_id = f"custom_{int(time.time() * 1000)}"
        existing_ids = {str(r.get("id") or "") for r in self._data["recipes"]}
        suffix = 1
        while recipe_id in existing_ids:
            recipe_id = f"custom_{int(time.time() * 1000)}_{suffix}"
            suffix += 1

        recipe: dict[str, Any] = {
            "id": recipe_id,
            "name": clean_name,
            "category": (category or "Custom").strip() or "Custom",
            "inputs": norm_inputs,
            "outcomes": norm_outcomes,
            "cycle_sec": max(2.0, min(600.0, float(cycle_sec or 15.0))),
            "notes": (notes or "").strip(),
            "created_at": time.time(),
        }
        self._data["recipes"].append(recipe)
        self._save()
        return dict(recipe)

    def delete_recipe(self, recipe_id: str) -> bool:
        before = len(self._data["recipes"])
        self._data["recipes"] = [r for r in self._data["recipes"] if str(r.get("id")) != str(recipe_id)]
        deleted = len(self._data["recipes"]) < before
        if deleted:
            self._data["watchlist"].pop(str(recipe_id), None)
            self._save()
        return deleted

    def get_watchlist(self) -> dict[str, float]:
        return dict(self._data.get("watchlist") or {})

    def toggle_watch(
        self,
        route_id: str,
        min_roi_pct: float = 10.0,
        watch: bool | None = None,
    ) -> dict[str, Any]:
        rid = (route_id or "").strip()
        if not rid:
            raise ValueError("route_id is required.")
        wl: dict[str, float] = self._data.setdefault("watchlist", {})
        threshold = round(float(min_roi_pct), 1)
        if watch is True:
            wl[rid] = threshold
            watched = True
        elif watch is False:
            wl.pop(rid, None)
            watched = False
        else:
            if rid in wl:
                wl.pop(rid, None)
                watched = False
            else:
                wl[rid] = threshold
                watched = True
        self._save()
        return {
            "watched": watched,
            "route_id": rid,
            "min_roi_pct": wl.get(rid, threshold),
            "watchlist": dict(wl),
        }

    def evaluate_alerts(self, routes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        wl: dict[str, float] = self._data.get("watchlist") or {}
        if not wl:
            return []
        alerts: list[dict[str, Any]] = []
        for r in routes:
            rid = str(r.get("id") or "")
            if rid not in wl:
                continue
            min_roi = float(wl[rid])
            roi = float(r.get("roi_pct") or 0.0)
            if roi >= min_roi:
                alerts.append({
                    "id": rid,
                    "name": str(r.get("name") or rid),
                    "roi_pct": round(roi, 1),
                    "net_profit_ex": round(float(r.get("net_profit_ex") or 0.0), 2),
                    "div_per_hour": round(float(r.get("div_per_hour") or 0.0), 2),
                    "min_roi_pct": round(min_roi, 1),
                })
        alerts.sort(key=lambda a: a["roi_pct"], reverse=True)
        return alerts
