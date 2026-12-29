"""Thread-safe Python interface to the persistent PoB2 LuaJIT calculation worker."""

from __future__ import annotations

import atexit
import json
from pathlib import Path
import queue
import subprocess
import sys
import threading
from typing import Any

from backend.pob_data.compiler import DEFAULT_POB_DIR

_WORKER_SCRIPT = Path(__file__).resolve().parent / "pob_worker.py"


class PoB2Engine:
    """Manages one warm PoB2 LuaJIT worker subprocess for fast exact DPS/EHP evals."""

    def __init__(self, pob_dir: str | Path = DEFAULT_POB_DIR, timeout_sec: float = 20.0) -> None:
        self.pob_dir = Path(pob_dir)
        self.timeout_sec = timeout_sec
        self._proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._lock = threading.Lock()
        self._reader: threading.Thread | None = None
        atexit.register(self.close)

    @property
    def available(self) -> bool:
        return (self.pob_dir / "lua51.dll").is_file() and (self.pob_dir / "Launch.lua").is_file()

    def _start_locked(self) -> None:
        self._stop_locked()
        self._lines = queue.Queue()
        proc = subprocess.Popen(
            [sys.executable, str(_WORKER_SCRIPT), str(self.pob_dir)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            cwd=str(self.pob_dir),
        )
        self._proc = proc

        def _pump() -> None:
            assert proc.stdout is not None
            try:
                for ln in proc.stdout:
                    self._lines.put(ln)
            finally:
                self._lines.put(None)

        t = threading.Thread(target=_pump, daemon=True)
        t.start()
        self._reader = t

        ready_line = self._readline_locked(timeout=self.timeout_sec)
        if not ready_line:
            self._stop_locked()
            raise RuntimeError("PoB2 worker exited before ready signal")
        ready = json.loads(ready_line)
        if not ready.get("ready"):
            self._stop_locked()
            raise RuntimeError(f"PoB2 worker failed to boot: {ready.get('error')}")

    def _readline_locked(self, timeout: float) -> str | None:
        try:
            return self._lines.get(timeout=timeout)
        except queue.Empty:
            return None

    def _stop_locked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None and proc.stdin is not None:
                try:
                    proc.stdin.write("__EXIT__\n")
                    proc.stdin.flush()
                except OSError:
                    pass
            proc.wait(timeout=1.5)
        except (OSError, subprocess.TimeoutExpired):
            try:
                proc.kill()
            except OSError:
                pass

    def close(self) -> None:
        with self._lock:
            self._stop_locked()

    def _send(self, payload_obj: dict[str, Any]) -> dict[str, Any] | None:
        if not self.available:
            return None
        payload = json.dumps(payload_obj, separators=(",", ":"))
        with self._lock:
            for attempt in range(2):
                try:
                    if self._proc is None or self._proc.poll() is not None:
                        self._start_locked()
                    assert self._proc is not None and self._proc.stdin is not None
                    self._proc.stdin.write(payload + "\n")
                    self._proc.stdin.flush()
                    reply = self._readline_locked(timeout=self.timeout_sec)
                    if reply is None:
                        raise RuntimeError("PoB2 worker timed out or crashed")
                    data = json.loads(reply)
                    if isinstance(data, dict):
                        return data
                    return None
                except (OSError, ValueError, RuntimeError):
                    self._stop_locked()
                    if attempt == 1:
                        return None
        return None

    def evaluate(self, raw_xml: str, candidates: dict[str, Any]) -> dict[str, Any] | None:
        """Evaluate baseline and candidate overrides using the real PoB2 engine."""
        if not raw_xml:
            return None
        return self._send({"cmd": "evaluate", "xml": raw_xml, "candidates": candidates})

    def gear_audit(
        self,
        raw_xml: str,
        probes: list[dict[str, str]],
        slots: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Run stat sensitivity DNA probes and per-slot mod-by-mod audit."""
        if not raw_xml:
            return None
        req: dict[str, Any] = {"cmd": "gear_audit", "xml": raw_xml, "probes": probes}
        if slots:
            req["slots"] = slots
        return self._send(req)

    def eval_items(self, raw_xml: str, items: list[dict[str, str]]) -> dict[str, Any] | None:
        """Evaluate one or more full item replacements against the current build."""
        if not raw_xml or not items:
            return None
        return self._send({"cmd": "eval_items", "xml": raw_xml, "items": items})

    def eval_supports(
        self,
        raw_xml: str,
        candidates: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        """Evaluate all PoB2-compatible support gems (or given candidates) on socket group 1."""
        if not raw_xml:
            return None
        req: dict[str, Any] = {"cmd": "eval_supports", "xml": raw_xml}
        if candidates:
            req["candidates"] = candidates
        return self._send(req)


def _pob_gain(item: dict[str, Any], mode: str) -> float:
    dps = float(item.get("dps_pct") or 0.0)
    ehp = float(item.get("ehp_pct") or 0.0)
    if mode == "dps":
        return dps
    if mode == "defense":
        return ehp
    return dps + 0.8 * ehp


def _attach(item: dict[str, Any], delta: dict[str, Any] | None) -> bool:
    if not isinstance(delta, dict):
        return False
    item["dps_pct"] = float(delta.get("dps_pct") or 0.0)
    item["ehp_pct"] = float(delta.get("ehp_pct") or 0.0)
    item["dps_delta"] = float(delta.get("dps_delta") or 0.0)
    item["ehp_delta"] = float(delta.get("ehp_delta") or 0.0)
    item["es_delta"] = float(delta.get("es_delta") or 0.0)
    item["pob_verified"] = True
    return True


def enrich_with_pob_deltas(
    raw_xml: str,
    recommendations: dict[str, Any],
    compiled_data: dict[str, Any],
    mode: str,
    engine: PoB2Engine | None,
) -> dict[str, Any] | None:
    """Attach exact PoB2 DPS/EHP deltas, filter false positives, and re-rank."""
    if engine is None or not engine.available or not raw_xml:
        return None

    unique_lookup: dict[str, dict[str, Any]] = {}
    for u in compiled_data.get("uniques") or ():
        nm = str(u.get("name") or "").strip().lower()
        if nm:
            unique_lookup.setdefault(nm, u)

    rune_stats_lookup: dict[str, list[str]] = {}
    for r in compiled_data.get("runes") or ():
        nm = str(r.get("name") or "").strip().lower()
        if nm:
            rune_stats_lookup.setdefault(nm, list(r.get("stats") or ()))

    add_list = recommendations.get("passive_additions") or []
    rem_list = recommendations.get("passive_removals") or []
    swap_list = recommendations.get("passive_swaps") or []
    anoint_list = recommendations.get("anoint_recommendations") or []
    comp_list = recommendations.get("component_recommendations") or []
    uniq_list = (recommendations.get("item_recommendations") or {}).get("unique_upgrades") or []

    add_path_map = {
        int(a["node_id"]): list(a.get("path_node_ids") or [a["node_id"]])
        for a in add_list
    }

    candidates = {
        "passive_additions": [
            {
                "key": str(i),
                "node_id": int(a["node_id"]),
                "path_node_ids": list(a.get("path_node_ids") or [a["node_id"]]),
            }
            for i, a in enumerate(add_list)
        ],
        "passive_removals": [
            {"key": str(i), "node_id": int(r["node_id"])}
            for i, r in enumerate(rem_list)
        ],
        "passive_swaps": [
            {
                "key": str(i),
                "add_node_id": int(s["add_node_id"]),
                "add_path_ids": add_path_map.get(int(s["add_node_id"]), [int(s["add_node_id"])]),
                "drop_node_ids": [int(d["node_id"]) for d in (s.get("drop_nodes") or ())],
            }
            for i, s in enumerate(swap_list)
        ],
        "anoints": [
            {"key": str(i), "node_id": int(an["node_id"])}
            for i, an in enumerate(anoint_list)
        ],
        "components": [
            {
                "key": str(i),
                "slot": c["slot"],
                "suggested_component": c["suggested_component"],
                "replaces": c.get("replaces"),
                "stats": list(c.get("stats") or ()),
                "old_stats": rune_stats_lookup.get(str(c.get("replaces") or "").strip().lower(), []),
            }
            for i, c in enumerate(comp_list)
        ],
        "uniques": [
            {
                "key": str(i),
                "slot": u["slot"],
                "name": u["suggested_unique"],
                "base_type": u.get("base_type") or "",
                "implicits": list((unique_lookup.get(u["suggested_unique"].lower()) or {}).get("implicits") or ()),
                "explicits": list((unique_lookup.get(u["suggested_unique"].lower()) or {}).get("explicits") or u.get("stats") or ()),
            }
            for i, u in enumerate(uniq_list)
        ],
    }

    resp = engine.evaluate(raw_xml, candidates)
    if not resp or not resp.get("ok"):
        return None

    res = resp.get("results") or {}

    # 1. Passive additions: filter zero/negative, re-rank by PoB gain per point.
    add_res = res.get("passive_additions") or {}
    verified_adds = []
    for i, a in enumerate(add_list):
        if _attach(a, add_res.get(str(i))):
            g = _pob_gain(a, mode)
            if a["dps_pct"] > 0.01 or a["ehp_pct"] > 0.01:
                if g > 0.01:
                    verified_adds.append(a)
        else:
            verified_adds.append(a)
    verified_adds.sort(
        key=lambda x: -(_pob_gain(x, mode) / max(1, int(x.get("points_needed") or 1)))
        if x.get("pob_verified")
        else 0.0
    )
    if verified_adds:
        recommendations["passive_additions"] = verified_adds

    # 2. Passive removals: attach real loss, sort least harmful first.
    rem_res = res.get("passive_removals") or {}
    for i, r in enumerate(rem_list):
        _attach(r, rem_res.get(str(i)))
    rem_list.sort(
        key=lambda x: abs(_pob_gain(x, mode)) if x.get("pob_verified") else float(x.get("score") or 0.0)
    )

    # 3. Passive swaps: keep only genuine positive swaps.
    swap_res = res.get("passive_swaps") or {}
    verified_swaps = []
    for i, s in enumerate(swap_list):
        if _attach(s, swap_res.get(str(i))):
            if _pob_gain(s, mode) > 0.05:
                verified_swaps.append(s)
        else:
            verified_swaps.append(s)
    verified_swaps.sort(key=lambda x: -_pob_gain(x, mode) if x.get("pob_verified") else 0.0)
    recommendations["passive_swaps"] = verified_swaps

    # 4. Amulet anoints: filter out zero/negative notables (e.g. Focus-only on Sceptre).
    an_res = res.get("anoints") or {}
    verified_anoints = []
    for i, an in enumerate(anoint_list):
        if _attach(an, an_res.get(str(i))):
            if _pob_gain(an, mode) > 0.25:
                verified_anoints.append(an)
        else:
            verified_anoints.append(an)
    verified_anoints.sort(key=lambda x: -_pob_gain(x, mode) if x.get("pob_verified") else 0.0)
    recommendations["anoint_recommendations"] = verified_anoints[:8]

    # 5. Components (Runes & Soul Cores): keep positive or empty-socket upgrades, re-rank.
    comp_res = res.get("components") or {}
    verified_comps = []
    for i, c in enumerate(comp_list):
        if _attach(c, comp_res.get(str(i))):
            if c.get("is_empty_socket") or _pob_gain(c, mode) >= -0.05:
                verified_comps.append(c)
        else:
            verified_comps.append(c)
    verified_comps.sort(
        key=lambda x: (not bool(x.get("is_empty_socket")), -_pob_gain(x, mode) if x.get("pob_verified") else 0.0)
    )
    recommendations["component_recommendations"] = verified_comps

    # 6. Unique upgrades: strictly drop harmful/zero-gain false positives.
    uniq_res = res.get("uniques") or {}
    verified_uniques = []
    for i, u in enumerate(uniq_list):
        if _attach(u, uniq_res.get(str(i))):
            gain = _pob_gain(u, mode)
            ehp_pct = float(u.get("ehp_pct") or 0.0)
            if mode == "balanced" and ehp_pct < -2.0 and gain <= 2.0:
                continue
            if gain > 0.1:
                verified_uniques.append(u)
        else:
            verified_uniques.append(u)
    verified_uniques.sort(key=lambda x: -_pob_gain(x, mode) if x.get("pob_verified") else 0.0)
    if "item_recommendations" in recommendations:
        recommendations["item_recommendations"]["unique_upgrades"] = verified_uniques[:12]

    # 7. Sync tree_graph node status hints with updated additions/removals.
    if "tree_graph" in recommendations and isinstance(recommendations["tree_graph"], dict):
        new_add_ids = {int(a["node_id"]) for a in recommendations["passive_additions"]}
        new_drop_ids = {int(r["node_id"]) for r in rem_list[:5]}
        for gn in recommendations["tree_graph"].get("nodes") or ():
            nid = int(gn.get("id", -1))
            if nid in new_add_ids:
                gn["status"] = "recommended_add"
            elif nid in new_drop_ids:
                gn["status"] = "recommended_drop"
            elif gn.get("status") == "recommended_add":
                gn["status"] = "nearby"

    return resp.get("baseline")
