"""Stdlib-only live PoE 2 economy fetcher and price lookup index."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import time
from typing import Any, Callable
import urllib.parse
import urllib.request

BASE_URL = "https://poe.ninja/poe2/api/economy"
LEAGUES_URL = f"{BASE_URL}/leagues"
EXCHANGE_TYPES = (
    "Currency",
    "Fragments",
    "Runes",
    "SoulCores",
    "Delirium",
    "Breach",
    "Essences",
    "Ritual",
    "UncutGems",
    "LineageSupportGems",
)
STASH_ITEM_TYPES = (
    "UniqueWeapons",
    "UniqueArmours",
    "UniqueAccessories",
    "UniqueFlasks",
    "UniqueCharms",
    "UniqueJewels",
    "UniqueTablets",
    "PrecursorTablets",
)
DEFAULT_HISTORY_PATH = "data/economy_history.json"
_HISTORY_BENCHMARKS: tuple[tuple[str, str], ...] = (
    ("Divine Orb", ""),
    ("Breachstone", "breach_juicing"),
    ("Breach Splinter", "breach_juicing"),
    ("Omen of Whittling", "ritual_omens"),
    ("Concentrated Liquid Isolation", "delirium_emotions"),
    ("Essence of Horror", "expedition_essence"),
    ("Soul Core of Azcapa", "trial_of_chaos"),
    ("Uncut Skill Gem (Level 20)", "citadel_boss_rush"),
)
PERMANENT_LEAGUES = frozenset({"standard", "hardcore", "early access", "hc early access"})
DEFAULT_CACHE_PATH = "data/economy_cache.json"
DEFAULT_TIMEOUT = 15.0
USER_AGENT = "poe2-build-optimizer/0.1 (stdlib)"


def _default_get(url: str, timeout: float = DEFAULT_TIMEOUT) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _num(val: Any) -> float | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val)
        except ValueError:
            return None
    return None


def get_leagues(http_get: Callable[[str], Any] | None = None) -> list[dict[str, Any]]:
    """Return poe.ninja PoE 2 leagues as ``[{"id", "name"}, ...]``."""
    payload = (http_get or _default_get)(LEAGUES_URL)
    if isinstance(payload, dict):
        payload = payload.get("leagues")
    if not isinstance(payload, list):
        raise ValueError(f"unexpected leagues payload: {type(payload).__name__}")
    return [
        {"id": e.get("id"), "name": e.get("name")}
        for e in payload
        if isinstance(e, dict) and e.get("name")
    ]


def choose_active_league(leagues: list[dict[str, Any]], requested: str | None = None) -> str:
    """Select the requested league if present, else the first seasonal league."""
    names = [str(x["name"]).strip() for x in (leagues or ()) if isinstance(x, dict) and x.get("name")]
    if not names:
        return (requested or "Standard").strip() or "Standard"
    if requested and requested.strip():
        target = requested.strip().lower()
        for nm in names:
            if nm.lower() == target:
                return nm
    for nm in names:
        if nm.lower() not in PERMANENT_LEAGUES:
            return nm
    return names[0]


def _extract_rates(payload: dict[str, Any]) -> dict[str, float | None]:
    core = payload.get("core") if isinstance(payload.get("core"), dict) else {}
    primary = str(core.get("primary") or "divine").strip().lower()
    raw_rates = core.get("rates") if isinstance(core.get("rates"), dict) else {}
    ex_rate = _num(raw_rates.get("exalted"))
    chaos_rate = _num(raw_rates.get("chaos"))
    div_rate = _num(raw_rates.get("divine"))

    if primary == "divine":
        ex_per_primary = ex_rate if (ex_rate and ex_rate > 0) else 1.0
        div_per_primary = 1.0
        chaos_per_primary = chaos_rate if (chaos_rate and chaos_rate > 0) else None
    elif primary == "chaos":
        ex_per_primary = ex_rate if (ex_rate and ex_rate > 0) else 1.0
        div_per_primary = div_rate if (div_rate and div_rate > 0) else None
        chaos_per_primary = 1.0
    else:
        ex_per_primary = 1.0
        div_per_primary = div_rate if (div_rate and div_rate > 0) else None
        chaos_per_primary = chaos_rate if (chaos_rate and chaos_rate > 0) else None

    ex_per_div = (ex_per_primary / div_per_primary) if (div_per_primary and div_per_primary > 0) else None
    chaos_per_div = (
        (chaos_per_primary / div_per_primary)
        if (chaos_per_primary and div_per_primary and div_per_primary > 0)
        else None
    )
    ex_per_chaos = (
        (ex_per_primary / chaos_per_primary) if (chaos_per_primary and chaos_per_primary > 0) else None
    )
    return {
        "ex_per_primary": ex_per_primary,
        "div_per_primary": div_per_primary,
        "chaos_per_primary": chaos_per_primary,
        "ex_per_div": ex_per_div,
        "chaos_per_div": chaos_per_div,
        "ex_per_chaos": ex_per_chaos,
    }


def _name_map(payload: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    core = payload.get("core") if isinstance(payload.get("core"), dict) else {}
    for src in (core.get("items") or [], payload.get("items") or []):
        if isinstance(src, list):
            for entry in src:
                if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                    out[entry["id"]] = str(entry.get("name") or entry["id"])
    return out


def _image_map(payload: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    core = payload.get("core") if isinstance(payload.get("core"), dict) else {}
    for src in (core.get("items") or [], payload.get("items") or []):
        if isinstance(src, list):
            for entry in src:
                if (
                    isinstance(entry, dict)
                    and isinstance(entry.get("id"), str)
                    and isinstance(entry.get("image"), str)
                    and entry["image"].strip()
                ):
                    out[entry["id"]] = entry["image"].strip()
    return out


def fetch_economy_snapshot(
    league: str | None = None,
    http_get: Callable[[str], Any] | None = None,
    max_workers: int = 5,
) -> dict[str, Any]:
    """Fetch a live PoE 2 economy snapshot from poe.ninja."""
    getter = http_get or _default_get
    errors: list[str] = []
    leagues: list[dict[str, Any]] = []
    try:
        leagues = get_leagues(getter)
    except (OSError, ValueError) as exc:
        errors.append(f"leagues: {exc}")

    active_league = choose_active_league(leagues, requested=league)

    exchange_payloads: dict[str, dict[str, Any]] = {}
    item_payloads: dict[str, dict[str, Any]] = {}

    def _fetch_exchange(cat: str) -> dict[str, Any]:
        q = urllib.parse.urlencode({"league": active_league, "type": cat})
        data = getter(f"{BASE_URL}/exchange/current/overview?{q}")
        if not isinstance(data, dict):
            raise ValueError(f"unexpected exchange payload for {cat}")
        return data

    def _fetch_item(cat: str) -> dict[str, Any]:
        q = urllib.parse.urlencode({"league": active_league, "type": cat})
        data = getter(f"{BASE_URL}/stash/current/item/overview?{q}")
        if not isinstance(data, dict):
            raise ValueError(f"unexpected item payload for {cat}")
        return data

    if http_get is None and max_workers > 1:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = {}
            for cat in EXCHANGE_TYPES:
                futs[pool.submit(_fetch_exchange, cat)] = ("exchange", cat)
            for cat in STASH_ITEM_TYPES:
                futs[pool.submit(_fetch_item, cat)] = ("item", cat)
            for fut in as_completed(futs):
                kind, cat = futs[fut]
                try:
                    data = fut.result()
                except (OSError, ValueError) as exc:
                    errors.append(f"{kind}:{cat}: {exc}")
                else:
                    if kind == "exchange":
                        exchange_payloads[cat] = data
                    else:
                        item_payloads[cat] = data
    else:
        for cat in EXCHANGE_TYPES:
            try:
                exchange_payloads[cat] = _fetch_exchange(cat)
            except (OSError, ValueError) as exc:
                errors.append(f"exchange:{cat}: {exc}")
        for cat in STASH_ITEM_TYPES:
            try:
                item_payloads[cat] = _fetch_item(cat)
            except (OSError, ValueError) as exc:
                errors.append(f"item:{cat}: {exc}")

    anchor_rates = {"ex_per_div": 1.0, "chaos_per_div": None, "ex_per_chaos": None}
    anchor_payload = exchange_payloads.get("Currency") or next(iter(exchange_payloads.values()), None)
    if anchor_payload:
        r = _extract_rates(anchor_payload)
        anchor_rates = {
            "ex_per_div": float(r["ex_per_div"] or 1.0),
            "chaos_per_div": r["chaos_per_div"],
            "ex_per_chaos": r["ex_per_chaos"],
        }

    currency_prices: dict[str, dict[str, Any]] = {}
    for cat in EXCHANGE_TYPES:
        payload = exchange_payloads.get(cat)
        if not payload:
            continue
        r = _extract_rates(payload)
        names = _name_map(payload)
        images = _image_map(payload)
        ex_scale = float(r["ex_per_primary"] or 1.0)
        anchor_ex_per_div = float(anchor_rates["ex_per_div"] or 1.0)
        for line in payload.get("lines") or []:
            if not isinstance(line, dict):
                continue
            raw_id = line.get("id")
            pv = _num(line.get("primaryValue"))
            if not isinstance(raw_id, str) or not raw_id or pv is None:
                continue
            disp = names.get(raw_id, raw_id)
            if raw_id.lower() == "exalted":
                price_ex = 1.0
                price_div = (1.0 / anchor_ex_per_div) if anchor_ex_per_div else 0.0
            else:
                price_ex = pv * ex_scale
                price_div = price_ex / max(1.0, anchor_ex_per_div)
            vol_ex = (_num(line.get("volumePrimaryValue")) or 0.0) * ex_scale
            currency_prices[disp] = {
                "price_ex": price_ex,
                "price_div": price_div,
                "category": cat,
                "volume_ex": vol_ex,
                "icon": images.get(raw_id) or "",
            }

    unique_prices: list[dict[str, Any]] = []
    for cat in STASH_ITEM_TYPES:
        payload = item_payloads.get(cat)
        if not payload:
            continue
        r = _extract_rates(payload)
        ex_scale = float(r["ex_per_primary"] or anchor_rates["ex_per_div"] or 1.0)
        anchor_ex_per_div = float(anchor_rates["ex_per_div"] or 1.0)
        for line in payload.get("lines") or []:
            if not isinstance(line, dict):
                continue
            name = line.get("name")
            pv = _num(line.get("primaryValue"))
            if not isinstance(name, str) or not name or pv is None:
                continue
            spark = line.get("sparkLine") if isinstance(line.get("sparkLine"), dict) else line.get("sparkline")
            chg = _num(spark.get("totalChange")) if isinstance(spark, dict) else None
            price_ex = pv * ex_scale
            price_div = price_ex / max(1.0, anchor_ex_per_div)
            unique_prices.append({
                "name": name,
                "base_type": str(line.get("baseType") or ""),
                "category": cat,
                "price_ex": price_ex,
                "price_div": price_div,
                "listing_count": int(_num(line.get("listingCount")) or 0),
                "corrupted": bool(line.get("corrupted")),
                "change_pct": chg,
                "icon": str(line.get("icon") or ""),
            })

    return {
        "schema": "poe2_build_economy_v1",
        "league": active_league,
        "leagues": leagues,
        "fetched_at": time.time(),
        "rates": anchor_rates,
        "currency_prices": currency_prices,
        "unique_prices": unique_prices,
        "errors": errors,
    }


def save_economy_cache(snapshot: dict[str, Any], path: str | Path = DEFAULT_CACHE_PATH) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(snapshot, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def load_economy_cache(path: str | Path = DEFAULT_CACHE_PATH) -> dict[str, Any] | None:
    target = Path(path)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(data, dict) and data.get("schema") == "poe2_build_economy_v1":
        return data
    return None


def load_price_history(path: str | Path = DEFAULT_HISTORY_PATH) -> list[dict[str, Any]]:
    target = Path(path)
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [e for e in data if isinstance(e, dict)]
    except (OSError, ValueError):
        pass
    return []


def _record_price_history(
    snapshot: dict[str, Any],
    history_path: str | Path = DEFAULT_HISTORY_PATH,
    max_entries: int = 20,
) -> None:
    cp = snapshot.get("currency_prices") or {}
    prices: dict[str, float] = {}
    for item_name, _strat in _HISTORY_BENCHMARKS:
        info = cp.get(item_name)
        if isinstance(info, dict):
            val = _num(info.get("price_ex"))
            if val is not None and val > 0:
                prices[item_name] = round(val, 2)
    if not prices:
        return
    history = load_price_history(history_path)
    history.append({
        "ts": float(snapshot.get("fetched_at") or time.time()),
        "league": str(snapshot.get("league") or ""),
        "prices": prices,
    })
    history = history[-max_entries:]
    target = Path(history_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(history, fh, ensure_ascii=False, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def compute_meta_shifts(
    snapshot: dict[str, Any],
    history_path: str | Path = DEFAULT_HISTORY_PATH,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Return top Atlas benchmark price movers vs previous sync or sparkline fallback."""
    cp = snapshot.get("currency_prices") or {}
    history = load_price_history(history_path)
    prev_prices: dict[str, float] = {}
    if len(history) >= 2:
        prev_prices = history[-2].get("prices") or {}
    elif len(history) == 1:
        prev_prices = history[0].get("prices") or {}

    movers: list[dict[str, Any]] = []
    if prev_prices:
        for item_name, strat_id in _HISTORY_BENCHMARKS:
            if not strat_id:
                continue
            info = cp.get(item_name)
            cur = _num(info.get("price_ex")) if isinstance(info, dict) else None
            old = _num(prev_prices.get(item_name))
            if cur is not None and old is not None and old > 0:
                chg = round(((cur - old) / old) * 100.0, 1)
                if abs(chg) >= 0.5:
                    movers.append({
                        "item": item_name,
                        "strategy_id": strat_id,
                        "change_pct": chg,
                        "current_ex": round(cur, 2),
                        "note": f"{item_name} {'up' if chg > 0 else 'down'} {abs(chg):.1f}% since previous sync",
                    })
    if not movers:
        # Graceful fallback to sparkline change_pct from unique_prices (e.g. jewels/chase drops)
        u_map = {
            "against the darkness": "trial_of_sekhemas",
            "controlled metamorphosis": "trial_of_sekhemas",
            "headhunter": "breach_juicing",
            "astramentis": "citadel_boss_rush",
        }
        seen_items: set[str] = set()
        for u in snapshot.get("unique_prices") or []:
            if not isinstance(u, dict) or u.get("corrupted"):
                continue
            nm = str(u.get("name") or "")
            key = nm.lower()
            chg = _num(u.get("change_pct"))
            cur = _num(u.get("price_ex"))
            if key in u_map and key not in seen_items and chg is not None and cur is not None and cur > 0:
                seen_items.add(key)
                movers.append({
                    "item": nm,
                    "strategy_id": u_map[key],
                    "change_pct": round(chg, 1),
                    "current_ex": round(cur, 2),
                    "note": f"{nm} {chg:+.1f}% (7d trend)",
                })
    movers.sort(key=lambda m: abs(float(m.get("change_pct") or 0.0)), reverse=True)
    return movers[:limit]


def sync_economy(
    league: str | None = None,
    cache_path: str | Path = DEFAULT_CACHE_PATH,
    http_get: Callable[[str], Any] | None = None,
    history_path: str | Path | None = None,
) -> dict[str, Any]:
    """Fetch live economy data, persist atomically on success, else fallback to cache."""
    snap = fetch_economy_snapshot(league=league, http_get=http_get)
    if snap["currency_prices"] or snap["unique_prices"]:
        save_economy_cache(snap, cache_path)
        target_hist = Path(history_path) if history_path is not None else (Path(cache_path).parent / "economy_history.json")
        _record_price_history(snap, history_path=target_hist)
        return snap
    cached = load_economy_cache(cache_path)
    return cached if cached is not None else snap


class EconomyIndex:
    """Fast lookup wrapper over a ``poe2_build_economy_v1`` snapshot."""

    def __init__(self, snapshot: dict[str, Any] | None = None) -> None:
        self._snap = snapshot if isinstance(snapshot, dict) else {}
        self._exact_curr: dict[str, dict[str, Any]] = {}
        self._lower_curr: dict[str, dict[str, Any]] = {}
        for name, info in (self._snap.get("currency_prices") or {}).items():
            if not isinstance(info, dict):
                continue
            self._exact_curr[name] = info
            self._lower_curr.setdefault(name.lower(), info)

        self._uniques_by_name: dict[str, list[dict[str, Any]]] = {}
        for entry in self._snap.get("unique_prices") or ():
            if not isinstance(entry, dict) or not entry.get("name"):
                continue
            self._uniques_by_name.setdefault(str(entry["name"]).lower(), []).append(entry)

    @property
    def league(self) -> str | None:
        return self._snap.get("league")

    @property
    def ex_per_div(self) -> float:
        rates = self._snap.get("rates") if isinstance(self._snap.get("rates"), dict) else {}
        val = _num(rates.get("ex_per_div"))
        return val if (val and val > 0) else 0.0

    @property
    def fetched_at(self) -> float | None:
        return _num(self._snap.get("fetched_at"))

    @property
    def loaded(self) -> bool:
        return bool(self._exact_curr or self._uniques_by_name)

    def get_price_ex(self, name: str) -> float | None:
        if not name:
            return None
        info = self._exact_curr.get(name) or self._lower_curr.get(name.strip().lower())
        return _num(info.get("price_ex")) if info else None

    def get_price_div(self, name: str) -> float | None:
        if not name:
            return None
        info = self._exact_curr.get(name) or self._lower_curr.get(name.strip().lower())
        return _num(info.get("price_div")) if info else None

    def get_icon(self, name: str) -> str | None:
        if not name:
            return None
        key = name.strip().lower()
        info = self._exact_curr.get(name) or self._lower_curr.get(key)
        if info and isinstance(info.get("icon"), str) and info["icon"].strip():
            return info["icon"].strip()
        for entry in self._uniques_by_name.get(key) or ():
            ic = entry.get("icon")
            if isinstance(ic, str) and ic.strip():
                return ic.strip()
        return None

    def get_currency_icons(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for name, info in self._exact_curr.items():
            ic = info.get("icon")
            if info.get("category") == "Currency" and isinstance(ic, str) and ic.strip():
                out[name] = ic.strip()
        return out

    def get_top_currencies(self, limit: int = 12) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for name, info in self._exact_curr.items():
            if info.get("category") != "Currency":
                continue
            rows.append({
                "name": name,
                "price_ex": float(_num(info.get("price_ex")) or 0.0),
                "price_div": float(_num(info.get("price_div")) or 0.0),
                "volume_ex": float(_num(info.get("volume_ex")) or 0.0),
                "icon": str(info.get("icon") or ""),
            })
        rows.sort(key=lambda r: -r["volume_ex"])
        return rows[:limit]

    def get_unique_price(
        self,
        name: str,
        base_type: str | None = None,
        allow_corrupted: bool = False,
    ) -> dict[str, Any] | None:
        if not name:
            return None
        candidates = self._uniques_by_name.get(name.strip().lower())
        if not candidates:
            return None
        pool = candidates if allow_corrupted else [c for c in candidates if not c.get("corrupted")]
        if not pool:
            return None

        target_base = (base_type or "").strip().lower()
        exact_base = [c for c in pool if target_base and str(c.get("base_type") or "").strip().lower() == target_base]
        chosen_pool = exact_base if exact_base else pool
        best = max(chosen_pool, key=lambda c: int(c.get("listing_count") or 0))
        return {
            "price_ex": float(best["price_ex"]),
            "price_div": float(best["price_div"]),
            "listing_count": int(best.get("listing_count") or 0),
            "base_type": str(best.get("base_type") or ""),
            "corrupted": bool(best.get("corrupted")),
            "icon": str(best.get("icon") or ""),
        }
