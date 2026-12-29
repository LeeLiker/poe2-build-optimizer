"""Automatic PoB2 patch detection, dynamic recompilation, upstream release check,
and active-league economy sync manager for the PoE 2 Command Center.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any
import urllib.error
import urllib.request

from backend.live_economy import (
    EconomyIndex,
    choose_active_league,
    get_leagues,
    sync_economy,
)
from backend.pob_data.affix_compiler import compile_item_affixes, compile_trade_stats
from backend.pob_data.compiler import (
    check_compiled_staleness,
    compile_pob2_data,
    compute_pob_fingerprint,
    detect_default_pob_dir,
    load_compiled_data,
    load_pob_meta,
    save_pob_meta,
)
from backend.pob_data.skill_catalog import compile_skill_catalog
from backend.pob_data.skill_icons import compile_skill_icons
from backend.pob_data.tree_visuals import compile_tree_visuals

UPSTREAM_MANIFEST_URL = (
    "https://raw.githubusercontent.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/master/manifest.xml"
)
POB_RELEASES_URL = "https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases"

DEFAULT_ECONOMY_TTL_SEC = 6 * 3600
DEFAULT_UPSTREAM_TTL_SEC = 6 * 3600
DEFAULT_POB_POLL_SEC = 15 * 60
DEFAULT_ECONOMY_POLL_SEC = 60 * 60

_VERSION_RE = re.compile(r'<Version[^>]*\bnumber="([0-9]+(?:\.[0-9]+)*)"')


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _iso_from_mtime(path: Path) -> str:
    try:
        ts = path.stat().st_mtime
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")
    except OSError:
        return _utc_now_iso()


def _iso_age_seconds(value: str | int | float | None) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return max(0.0, time.time() - float(value))
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        return max(0.0, time.time() - float(raw))
    except ValueError:
        pass
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds())


def parse_semver(version: str | None) -> tuple[int, ...]:
    """Parse a dotted numeric version string like '0.28.1' into an int tuple."""
    if not version or not isinstance(version, str):
        return ()
    cleaned = version.strip().lstrip("vV")
    if not cleaned or cleaned.lower() == "unknown":
        return ()
    parts: list[int] = []
    for part in cleaned.split("."):
        if not part.isdigit():
            return ()
        parts.append(int(part))
    return tuple(parts)


def fetch_upstream_pob2_version(
    url: str = UPSTREAM_MANIFEST_URL,
    timeout: float = 5.0,
) -> str | None:
    """Fetch the latest PoB2 version string from upstream GitHub manifest.xml."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "poe2-command-center/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            head = resp.read(4096).decode("utf-8", errors="ignore")
    except (OSError, urllib.error.URLError, TimeoutError, ValueError):
        return None
    m = _VERSION_RE.search(head)
    return m.group(1) if m else None


class AutoPatchManager:
    """Coordinates PoB2 patch detection, hot-recompilation, upstream checks, and league sync."""

    def __init__(
        self,
        state: Any,
        *,
        auto_detect_pob_dir: bool = False,
        economy_ttl_sec: int = DEFAULT_ECONOMY_TTL_SEC,
        upstream_ttl_sec: int = DEFAULT_UPSTREAM_TTL_SEC,
        pob_poll_sec: int = DEFAULT_POB_POLL_SEC,
        economy_poll_sec: int = DEFAULT_ECONOMY_POLL_SEC,
    ) -> None:
        self.state = state
        self.auto_detect_pob_dir = auto_detect_pob_dir
        self.economy_ttl_sec = economy_ttl_sec
        self.upstream_ttl_sec = upstream_ttl_sec
        self.pob_poll_sec = pob_poll_sec
        self.economy_poll_sec = economy_poll_sec

        self._sync_lock = threading.Lock()
        self._meta_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._syncing = False
        self._last_check_at: str | None = None
        self._last_sync_summary = "Waiting for initial check"
        self._last_error: str | None = None
        self._upstream_version: str | None = None
        self._upstream_checked_at: float = 0.0
        self._detected_active_league: str | None = None
        self._last_pob_poll_ts: float = 0.0
        self._last_economy_check_ts: float = 0.0

    @property
    def auto_watch_enabled(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def recompile_all_pob_data(self, pob_dir: Path | None = None) -> dict[str, int]:
        """Recompile all PoB2 JSON indexes, save pob_meta.json, and hot-reload AppState."""
        target_dir = Path(pob_dir) if pob_dir is not None else Path(self.state.pob_dir)
        compiled_dir = Path(self.state.compiled_dir)
        compiled_dir.mkdir(parents=True, exist_ok=True)

        counts = compile_pob2_data(pob_dir=target_dir, out_dir=compiled_dir)
        tree_visuals = compile_tree_visuals(
            pob_dir=target_dir,
            out_path=compiled_dir / "tree_visuals_1_0.json",
        )
        skill_icons = compile_skill_icons(
            pob_dir=target_dir,
            out_path=compiled_dir / "skill_icons.json",
        )
        item_affixes = compile_item_affixes(
            pob_dir=target_dir,
            out_path=compiled_dir / "item_affixes.json",
        )
        trade_stats = compile_trade_stats(
            pob_dir=target_dir,
            out_path=compiled_dir / "trade_stats.json",
        )
        skill_catalog = compile_skill_catalog(
            pob_dir=target_dir,
            out_path=compiled_dir / "skill_catalog.json",
        )

        fp = compute_pob_fingerprint(target_dir)
        fp["compiled_at"] = _utc_now_iso()
        fp["counts"] = counts
        save_pob_meta(compiled_dir, fp)

        self.state.pob_dir = target_dir
        self.state.compiled = load_compiled_data(compiled_dir)
        self.state.tree_visuals = tree_visuals
        self.state.skill_icons = skill_icons
        self.state.item_affixes = item_affixes
        self.state.trade_stats = trade_stats
        self.state.skill_catalog = skill_catalog
        if hasattr(self.state, "refresh_asset_dirs"):
            self.state.refresh_asset_dirs()
        if hasattr(self.state, "restart_pob_engine"):
            self.state.restart_pob_engine()
        self.state.data_revision = int(getattr(self.state, "data_revision", 1) or 1) + 1
        return counts

    def check_upstream_version(self, force: bool = False) -> str | None:
        """Check GitHub PoB2 manifest.xml for a newer release, honoring TTL cache."""
        now = time.monotonic()
        if (
            not force
            and self._upstream_version is not None
            and (now - self._upstream_checked_at) < self.upstream_ttl_sec
        ):
            return self._upstream_version
        ver = fetch_upstream_pob2_version()
        with self._meta_lock:
            self._upstream_checked_at = now
            if ver:
                self._upstream_version = ver
        return self._upstream_version

    def check_and_sync_economy(
        self,
        force: bool = False,
        check_new_league: bool = True,
    ) -> dict[str, Any]:
        """Sync economy cache if forced, missing, stale, or if a new league launched."""
        idx = self.state.economy_index
        age = _iso_age_seconds(idx.fetched_at)
        detected_league: str | None = None

        if check_new_league or force:
            try:
                leagues = get_leagues()
                detected_league = choose_active_league(leagues)
                with self._meta_lock:
                    self._detected_active_league = detected_league
            except Exception:
                detected_league = None

        current_league = (idx.league or "").strip() if idx.loaded else ""
        league_changed = bool(
            detected_league
            and current_league
            and detected_league.strip().lower() != current_league.lower()
        )
        needs_sync = (
            force
            or not idx.loaded
            or league_changed
            or age is None
            or age >= self.economy_ttl_sec
        )

        if not needs_sync:
            return {
                "synced": False,
                "league": current_league or detected_league or "Standard",
                "league_changed": False,
                "detected_active_league": detected_league or self._detected_active_league,
            }

        snap = sync_economy(
            league=detected_league,
            cache_path=self.state.economy_cache_path,
        )
        self.state.economy_snap = snap
        self.state.economy_index = EconomyIndex(snap)
        return {
            "synced": True,
            "league": self.state.economy_index.league,
            "league_changed": league_changed,
            "detected_active_league": detected_league or self.state.economy_index.league,
        }

    def sync_all(
        self,
        force_pob: bool = False,
        force_economy: bool = False,
        check_upstream: bool = True,
        check_new_league: bool = True,
    ) -> dict[str, Any]:
        """Run a serialized check/sync across local PoB2 data, economy/league, and upstream version."""
        with self._sync_lock:
            with self._meta_lock:
                self._syncing = True
                self._last_error = None
            errors: list[str] = []
            pob_recompiled = False
            counts: dict[str, int] | None = None
            stale_reason = "up_to_date"
            econ_res: dict[str, Any] = {
                "synced": False,
                "league": self.state.economy_index.league,
                "league_changed": False,
            }

            try:
                if self.auto_detect_pob_dir:
                    detected = Path(detect_default_pob_dir())
                    if detected.is_dir():
                        self.state.pob_dir = detected

                is_stale, stale_reason, current_fp = check_compiled_staleness(
                    self.state.pob_dir,
                    self.state.compiled_dir,
                )

                if stale_reason == "seed_meta_needed" and not force_pob:
                    seeded = dict(current_fp)
                    seeded["compiled_at"] = _iso_from_mtime(
                        Path(self.state.compiled_dir) / "tree_1_0.json"
                    )
                    save_pob_meta(self.state.compiled_dir, seeded)
                    stale_reason = "up_to_date"

                if force_pob or is_stale:
                    try:
                        counts = self.recompile_all_pob_data(Path(self.state.pob_dir))
                        pob_recompiled = True
                    except Exception as exc:
                        errors.append(f"PoB2 recompile failed: {exc}")

                if check_new_league or force_economy or not self.state.economy_index.loaded:
                    try:
                        econ_res = self.check_and_sync_economy(
                            force=force_economy,
                            check_new_league=check_new_league,
                        )
                    except Exception as exc:
                        errors.append(f"Economy sync failed: {exc}")
                else:
                    # Even during lightweight local polls, refresh if cache expired.
                    age = _iso_age_seconds(self.state.economy_index.fetched_at)
                    if age is None or age >= self.economy_ttl_sec:
                        try:
                            econ_res = self.check_and_sync_economy(
                                force=False,
                                check_new_league=False,
                            )
                        except Exception as exc:
                            errors.append(f"Economy sync failed: {exc}")

                if check_upstream:
                    self.check_upstream_version(force=force_pob)

                now_mono = time.monotonic()
                self._last_pob_poll_ts = now_mono
                if check_new_league or force_economy:
                    self._last_economy_check_ts = now_mono

                pob_ver = current_fp["pob_version"]
                tree_ver = current_fp["tree_version"].replace("_", ".")
                league_name = econ_res.get("league") or self.state.economy_index.league or "Standard"
                summary_parts: list[str] = []
                if pob_recompiled:
                    summary_parts.append(f"Recompiled PoB2 {pob_ver} (Tree {tree_ver})")
                if econ_res.get("league_changed"):
                    summary_parts.append(f"Switched league to {league_name}")
                elif econ_res.get("synced"):
                    summary_parts.append(f"Synced {league_name}")
                if not summary_parts:
                    summary_parts.append(f"Up to date · PoB2 {pob_ver} · {league_name}")

                with self._meta_lock:
                    self._last_check_at = _utc_now_iso()
                    self._last_sync_summary = " & ".join(summary_parts)
                    self._last_error = "; ".join(errors) if errors else None
            finally:
                with self._meta_lock:
                    self._syncing = False

        return {
            "recompiled": pob_recompiled,
            "stale_reason": stale_reason,
            "economy_synced": bool(econ_res.get("synced")),
            "league_changed": bool(econ_res.get("league_changed")),
            "counts": counts,
            "errors": errors,
            "status": self.get_status(),
        }

    def get_status(self) -> dict[str, Any]:
        """Return a fast, non-blocking snapshot of PoB2 patch, tree, and league sync status."""
        is_stale, stale_reason, current_fp = check_compiled_staleness(
            self.state.pob_dir,
            self.state.compiled_dir,
        )
        meta = load_pob_meta(self.state.compiled_dir) or {}
        local_ver = str(current_fp.get("pob_version") or "unknown")
        with self._meta_lock:
            upstream_ver = self._upstream_version
            detected_league = self._detected_active_league
            syncing = self._syncing
            last_check_at = self._last_check_at
            last_sync_summary = self._last_sync_summary
            last_error = self._last_error

        local_tuple = parse_semver(local_ver)
        upstream_tuple = parse_semver(upstream_ver)
        update_available = bool(upstream_tuple and local_tuple and upstream_tuple > local_tuple)

        idx = self.state.economy_index
        age = _iso_age_seconds(idx.fetched_at)
        tree_nodes = len(((self.state.compiled or {}).get("tree") or {}).get("nodes") or {})
        pob_dir_path = Path(self.state.pob_dir)
        exe_available = (
            (pob_dir_path / "Path of Building-PoE2.exe").is_file()
            or (pob_dir_path / "Update.exe").is_file()
        )

        return {
            "pob_dir": str(pob_dir_path),
            "pob_version": local_ver,
            "upstream_pob_version": upstream_ver,
            "pob_update_available": update_available,
            "pob_update_exe_available": exe_available,
            "pob_releases_url": POB_RELEASES_URL,
            "tree_version": str(current_fp.get("tree_version") or "unknown"),
            "tree_nodes": tree_nodes,
            "league": idx.league,
            "detected_active_league": detected_league or idx.league,
            "economy_loaded": idx.loaded,
            "economy_fetched_at": idx.fetched_at,
            "economy_age_minutes": round(age / 60.0, 1) if age is not None else None,
            "compiled_stale": is_stale,
            "stale_reason": stale_reason,
            "last_pob_compile_at": meta.get("compiled_at"),
            "data_revision": int(getattr(self.state, "data_revision", 1) or 1),
            "syncing": syncing,
            "auto_watch_enabled": self.auto_watch_enabled,
            "last_check_at": last_check_at,
            "last_sync_summary": last_sync_summary,
            "last_error": last_error,
        }

    def launch_pob2_updater(self) -> dict[str, Any]:
        """Explicitly launch PoB2's executable/updater when requested by the user."""
        pob_dir_path = Path(self.state.pob_dir)
        exe_path = pob_dir_path / "Path of Building-PoE2.exe"
        if not exe_path.is_file():
            exe_path = pob_dir_path / "Update.exe"
        if not exe_path.is_file():
            return {
                "launched": False,
                "reason": "PoB2 executable not found",
                "releases_url": POB_RELEASES_URL,
            }

        kwargs: dict[str, Any] = {
            "cwd": str(pob_dir_path),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = (
                getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            )
        else:
            kwargs["start_new_session"] = True

        try:
            subprocess.Popen([str(exe_path)], **kwargs)
        except OSError as exc:
            return {
                "launched": False,
                "reason": f"Failed to launch updater: {exc}",
                "releases_url": POB_RELEASES_URL,
            }

        return {
            "launched": True,
            "executable": str(exe_path),
            "message": "Launched PoB2 — once updated, Command Center will auto-detect and recompile.",
            "releases_url": POB_RELEASES_URL,
        }

    def start_background_watcher(self) -> None:
        """Start the daemon background watcher thread if not already running."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()

        def _loop() -> None:
            # Delay slightly so the HTTP server finishes binding and serves /api/health promptly.
            if self._stop_event.wait(2.0):
                return
            try:
                self.sync_all(
                    force_pob=False,
                    force_economy=False,
                    check_upstream=True,
                    check_new_league=True,
                )
            except Exception as exc:
                with self._meta_lock:
                    self._last_error = f"Initial auto-sync failed: {exc}"

            while not self._stop_event.wait(60.0):
                now = time.monotonic()
                due_economy = (now - self._last_economy_check_ts) >= self.economy_poll_sec
                due_pob = (now - self._last_pob_poll_ts) >= self.pob_poll_sec
                if not due_economy and not due_pob:
                    continue
                try:
                    self.sync_all(
                        force_pob=False,
                        force_economy=False,
                        check_upstream=due_economy,
                        check_new_league=due_economy,
                    )
                except Exception as exc:
                    with self._meta_lock:
                        self._last_error = f"Background auto-sync failed: {exc}"

        self._thread = threading.Thread(
            target=_loop,
            name="poe2-auto-patch-watcher",
            daemon=True,
        )
        self._thread.start()

    def stop_background_watcher(self) -> None:
        """Signal the background watcher thread to exit cleanly."""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None
