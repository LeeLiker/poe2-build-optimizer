"""FastAPI REST API for the PoE 2 Build Optimizer."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
import threading
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.auto_updater import AutoPatchManager
from backend.live_economy import (
    DEFAULT_CACHE_PATH,
    EconomyIndex,
    load_economy_cache,
    sync_economy,
)
from backend.optimizer.accessory_audit import audit_jewels_flasks_charms
from backend.optimizer.build_diff import compare_builds
from backend.poe2db_links import build_poe2db_payload
from backend.optimizer.gear_optimizer import (
    compare_pasted_item,
    run_gear_audit,
    synthesize_slot_targets,
)
from backend.optimizer.recommender import recommend_upgrades
from backend.pob_data.affix_compiler import (
    compile_item_affixes,
    compile_trade_stats,
    list_bases_for_slot,
    load_item_affixes,
    load_trade_stats,
)
from backend.pob_data.compiler import (
    DEFAULT_COMPILED_DIR,
    DEFAULT_POB_DIR,
    compile_pob2_data,
    detect_default_pob_dir,
    detect_latest_tree_dir,
    detect_webp_tree_assets_dir,
    get_pob_version_string,
    load_compiled_data,
)
from backend.pob_data.skill_catalog import compile_skill_catalog
from backend.pob_data.skill_icons import compile_skill_icons, load_skill_icons
from backend.pob_data.tree_visuals import compile_tree_visuals, load_tree_visuals
from backend.pob_engine import PoB2Engine, enrich_with_pob_deltas
from backend.pob_parser import parse_build
from backend.economy_studio.api_routes import register_studio_routes
from backend.economy_studio.item_craft_coach import (
    analyze_item_craft,
    parse_clipboard_item,
)
from backend.live_session import LiveSessionManager
from backend.planner.api_routes import register_planner_routes

_SLOT_FALLBACK_ICONS: dict[str, str] = {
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


class AnalyzeRequest(BaseModel):
    build_input: str = Field(..., min_length=1, description="PoB2 export code, pobb.in URL, or raw XML")
    mode: Literal["balanced", "dps", "defense"] = "balanced"
    max_budget_div: float | None = Field(default=None, gt=0)
    league: str | None = None
    max_hops: int = Field(default=3, ge=1, le=5)
    use_pob_engine: bool = True


class SyncEconomyRequest(BaseModel):
    league: str | None = None


class RefreshPoBDataRequest(BaseModel):
    pob_dir: str = DEFAULT_POB_DIR


class SystemSyncRequest(BaseModel):
    force_pob: bool = False
    force_economy: bool = True
    check_upstream: bool = True


_MEDIA_TYPES: dict[str, str] = {
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
}


def _media_type_for(path: Path) -> str | None:
    return _MEDIA_TYPES.get(path.suffix.lower())


def _resolve_safe_asset(base_dir: Path | None, asset_path: str) -> tuple[Path | None, bool]:
    """Resolve *asset_path* strictly inside *base_dir*. Returns (path_or_none, forbidden)."""
    if base_dir is None or not asset_path:
        return (None, False)
    if asset_path.startswith(("/", "\\")) or "\x00" in asset_path:
        return (None, True)
    norm_parts = asset_path.replace("\\", "/").split("/")
    if ".." in norm_parts:
        return (None, True)
    try:
        base_resolved = base_dir.resolve()
        target = (base_resolved / asset_path).resolve()
        if not target.is_relative_to(base_resolved):
            return (None, True)
    except (OSError, ValueError):
        return (None, True)
    return (target if target.is_file() else None, False)


class GearAuditRequest(BaseModel):
    build_input: str = Field(..., min_length=1)
    mode: Literal["balanced", "dps", "defense"] = "balanced"


class GearSynthesizeRequest(BaseModel):
    build_input: str = Field(..., min_length=1)
    slot: str = Field(..., min_length=1)
    mode: Literal["balanced", "dps", "defense"] = "balanced"
    max_budget_div: float | None = Field(default=None, gt=0)
    league: str | None = None
    base_type: str | None = None


class GearCompareRequest(BaseModel):
    build_input: str = Field(..., min_length=1)
    slot: str = Field(..., min_length=1)
    item_text: str = Field(..., min_length=1)


class OverlayAnalyzeRequest(BaseModel):
    item_text: str = Field(..., min_length=3)
    build_input: str | None = None
    slot: str | None = None
    archetype: str = "auto"
    budget_tier: Literal["budget", "mid", "endgame"] = "mid"
    craft_goal: Literal["quick_upgrade", "endgame_bis", "profit_flip"] = "endgame_bis"
    previous_item_text: str | None = None


class BuildDiffRequest(BaseModel):
    build_a_input: str = Field(..., min_length=1)
    build_b_input: str = Field(..., min_length=1)
    use_pob_engine: bool = True


class LiveSelectRequest(BaseModel):
    character_name: str | None = None
    class_name: str | None = None
    level: int | None = None
    pob_file_path: str | None = None
    bind_to_character: bool = False
    unbind_character_pob: bool = False
    client_txt_path: str | None = None


class SessionActiveRequest(BaseModel):
    source: str = "web_analyze"
    label: str = ""
    build_input: str = ""
    raw_xml: str = ""
    plan_summary: dict[str, Any] | None = None


class SessionEquipRequest(BaseModel):
    slot: str = Field(..., min_length=1)
    item_text: str = Field(..., min_length=3)


class OverlaySyncSlotRequest(BaseModel):
    item_text: str = Field(..., min_length=3)
    slot: str | None = None
    prefer_ring2: bool = False


class AppState:
    def __init__(
        self,
        compiled_dir: str | Path = DEFAULT_COMPILED_DIR,
        economy_cache_path: str | Path = DEFAULT_CACHE_PATH,
        pob_dir: str | Path = DEFAULT_POB_DIR,
        enable_pob_engine: bool = True,
        auto_detect_pob_dir: bool = False,
    ) -> None:
        self.compiled_dir = Path(compiled_dir)
        self.economy_cache_path = Path(economy_cache_path)
        self.pob_dir = Path(pob_dir)
        self.enable_pob_engine = enable_pob_engine
        self.compiled: dict[str, Any] | None = None
        self.tree_visuals: dict[str, Any] | None = None
        self.skill_icons: dict[str, dict[str, Any]] = {}
        self.skill_catalog: dict[str, Any] | None = None
        self.item_affixes: dict[str, Any] | None = None
        self.trade_stats: dict[str, str] | None = None
        self.tree_assets_dir: Path | None = None
        self.pob_assets_dir: Path | None = None
        self.data_revision: int = 1
        self._affix_lock = threading.Lock()
        self.economy_snap: dict[str, Any] | None = None
        self.economy_index = EconomyIndex({})
        self.pob_engine: PoB2Engine | None = PoB2Engine(pob_dir=self.pob_dir) if enable_pob_engine else None
        self.live_session = LiveSessionManager(
            session_path=self.economy_cache_path.parent / "live_session.json"
        )
        self.auto_updater = AutoPatchManager(
            self,
            auto_detect_pob_dir=auto_detect_pob_dir,
        )
        self.refresh_asset_dirs()
        self.reload()

    def refresh_asset_dirs(self) -> None:
        self.tree_assets_dir = (
            detect_webp_tree_assets_dir(self.pob_dir) or detect_latest_tree_dir(self.pob_dir)
        )
        assets_candidate = self.pob_dir / "Assets"
        self.pob_assets_dir = assets_candidate if assets_candidate.is_dir() else None

    def restart_pob_engine(self) -> None:
        old_engine = self.pob_engine
        self.pob_engine = None
        if old_engine is not None:
            try:
                old_engine.close()
            except Exception:
                pass
        if self.enable_pob_engine:
            self.pob_engine = PoB2Engine(pob_dir=self.pob_dir)

    def ensure_affixes(self) -> tuple[dict[str, Any], dict[str, str]]:
        if self.item_affixes is None or self.trade_stats is None:
            with self._affix_lock:
                if self.item_affixes is None:
                    self.item_affixes = load_item_affixes(
                        self.compiled_dir / "item_affixes.json", pob_dir=self.pob_dir
                    )
                if self.trade_stats is None:
                    self.trade_stats = load_trade_stats(
                        self.compiled_dir / "trade_stats.json", pob_dir=self.pob_dir
                    )
        return self.item_affixes, self.trade_stats

    def reload(self) -> None:
        if (self.compiled_dir / "tree_1_0.json").is_file():
            try:
                self.compiled = load_compiled_data(self.compiled_dir)
            except (OSError, ValueError):
                self.compiled = None
        else:
            self.compiled = None

        vis_path = self.compiled_dir / "tree_visuals_1_0.json"
        if vis_path.is_file():
            try:
                self.tree_visuals = load_tree_visuals(vis_path, pob_dir=self.pob_dir)
            except (OSError, ValueError):
                self.tree_visuals = None
        else:
            self.tree_visuals = None

        skill_icons_path = self.compiled_dir / "skill_icons.json"
        if skill_icons_path.is_file() or (self.pob_dir / "Data" / "Skills").is_dir():
            try:
                self.skill_icons = load_skill_icons(skill_icons_path, pob_dir=self.pob_dir)
            except (OSError, ValueError):
                self.skill_icons = {}

        snap = load_economy_cache(self.economy_cache_path)
        if snap:
            self.economy_snap = snap
            self.economy_index = EconomyIndex(snap)
        self.refresh_asset_dirs()

    def economy_status(self) -> dict[str, Any]:
        snap = self.economy_snap or {}
        return {
            "loaded": self.economy_index.loaded,
            "league": self.economy_index.league,
            "fetched_at": self.economy_index.fetched_at,
            "rates": snap.get("rates") or {},
            "currency_count": len(snap.get("currency_prices") or {}),
            "unique_count": len(snap.get("unique_prices") or []),
            "currency_icons": self.economy_index.get_currency_icons(),
            "top_currencies": self.economy_index.get_top_currencies(12),
        }


def create_app(
    compiled_dir: str | Path = DEFAULT_COMPILED_DIR,
    economy_cache_path: str | Path = DEFAULT_CACHE_PATH,
    pob_dir: str | Path | None = None,
    enable_pob_engine: bool = True,
    enable_auto_sync: bool = False,
) -> FastAPI:
    """Create a configured FastAPI app instance."""
    auto_detect = pob_dir is None
    resolved_pob_dir = Path(detect_default_pob_dir()) if pob_dir is None else Path(pob_dir)
    state = AppState(
        compiled_dir=compiled_dir,
        economy_cache_path=economy_cache_path,
        pob_dir=resolved_pob_dir,
        enable_pob_engine=enable_pob_engine,
        auto_detect_pob_dir=auto_detect,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if enable_auto_sync:
            state.auto_updater.start_background_watcher()
        try:
            yield
        finally:
            state.auto_updater.stop_background_watcher()
            if state.pob_engine is not None:
                try:
                    state.pob_engine.close()
                except Exception:
                    pass

    app = FastAPI(title="PoE2 Build Optimizer API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.optimizer_state = state

    @app.get("/api/tree-assets/{asset_path:path}")
    def serve_tree_asset(asset_path: str) -> FileResponse:
        target, forbidden = _resolve_safe_asset(state.tree_assets_dir, asset_path)
        if forbidden:
            raise HTTPException(status_code=403, detail="Invalid asset path")
        if target is None:
            fallback_dir = detect_latest_tree_dir(state.pob_dir)
            if fallback_dir is not None and fallback_dir != state.tree_assets_dir:
                target, forbidden = _resolve_safe_asset(fallback_dir, asset_path)
                if forbidden:
                    raise HTTPException(status_code=403, detail="Invalid asset path")
        if target is None:
            raise HTTPException(status_code=404, detail="Tree asset not found")
        return FileResponse(
            target,
            media_type=_media_type_for(target),
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/api/pob-assets/{asset_path:path}")
    def serve_pob_asset(asset_path: str) -> FileResponse:
        target, forbidden = _resolve_safe_asset(state.pob_assets_dir, asset_path)
        if forbidden:
            raise HTTPException(status_code=403, detail="Invalid asset path")
        if target is None:
            raise HTTPException(status_code=404, detail="PoB asset not found")
        return FileResponse(
            target,
            media_type=_media_type_for(target),
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        tree_obj = (state.compiled or {}).get("tree") or {}
        tree_nodes = len(tree_obj.get("nodes") or {})
        patch_status = state.auto_updater.get_status()
        return {
            "status": "ok",
            "compiled_loaded": state.compiled is not None,
            "tree_nodes": tree_nodes,
            "runes_count": len((state.compiled or {}).get("runes") or []),
            "uniques_count": len((state.compiled or {}).get("uniques") or []),
            "economy_loaded": state.economy_index.loaded,
            "league": state.economy_index.league,
            "pob_engine_available": bool(state.pob_engine and state.pob_engine.available),
            "pob_version": get_pob_version_string(state.pob_dir),
            "tree_version": str(tree_obj.get("version") or "unknown"),
            "data_revision": state.data_revision,
            "pob_update_available": bool(patch_status.get("pob_update_available")),
        }

    @app.get("/api/system/patch-status")
    def system_patch_status() -> dict[str, Any]:
        return state.auto_updater.get_status()

    @app.post("/api/system/sync")
    def system_sync(req: SystemSyncRequest | None = None) -> dict[str, Any]:
        payload = req or SystemSyncRequest()
        result = state.auto_updater.sync_all(
            force_pob=payload.force_pob,
            force_economy=payload.force_economy,
            check_upstream=payload.check_upstream,
            check_new_league=True,
        )
        return {**result, "economy": state.economy_status()}

    @app.post("/api/system/launch-pob-updater")
    def system_launch_pob_updater() -> dict[str, Any]:
        return state.auto_updater.launch_pob2_updater()

    @app.get("/api/economy/status")
    def economy_status() -> dict[str, Any]:
        return state.economy_status()

    @app.post("/api/economy/sync")
    def economy_sync(req: SyncEconomyRequest | None = None) -> dict[str, Any]:
        league = req.league if req else None
        snap = sync_economy(league=league, cache_path=state.economy_cache_path)
        state.economy_snap = snap
        state.economy_index = EconomyIndex(snap)
        return state.economy_status()

    @app.get("/api/tree/visual")
    def tree_visual() -> dict[str, Any]:
        if state.tree_visuals is None:
            vis_path = state.compiled_dir / "tree_visuals_1_0.json"
            try:
                loaded = load_tree_visuals(vis_path, pob_dir=state.pob_dir)
            except (OSError, ValueError) as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            if loaded is None:
                raise HTTPException(
                    status_code=503,
                    detail="PoB2 passive tree visual data not available.",
                )
            state.tree_visuals = loaded
        return state.tree_visuals

    @app.post("/api/pob-data/refresh")
    def pob_data_refresh(req: RefreshPoBDataRequest | None = None) -> dict[str, Any]:
        target_dir = Path(req.pob_dir) if (req and req.pob_dir) else None
        try:
            counts = state.auto_updater.recompile_all_pob_data(target_dir)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "status": "ok",
            "counts": counts,
            "patch_status": state.auto_updater.get_status(),
        }

    @app.post("/api/analyze")
    def analyze(req: AnalyzeRequest) -> dict[str, Any]:
        if state.compiled is None:
            raise HTTPException(
                status_code=503,
                detail="Compiled PoB2 data not loaded. Run POST /api/pob-data/refresh first.",
            )
        try:
            parsed = parse_build(req.build_input)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        result = recommend_upgrades(
            parsed_build=parsed,
            compiled_data=state.compiled,
            economy=state.economy_index,
            mode=req.mode,
            max_budget_div=req.max_budget_div,
            max_hops=req.max_hops,
        )
        pob_baseline = None
        if req.use_pob_engine and state.pob_engine and state.pob_engine.available:
            raw_xml = str(parsed.get("raw_xml") or "")
            if raw_xml:
                pob_baseline = enrich_with_pob_deltas(
                    raw_xml=raw_xml,
                    recommendations=result,
                    compiled_data=state.compiled,
                    mode=req.mode,
                    engine=state.pob_engine,
                )
                # Reconcile heuristic resistance gap warnings against real PoB2-verified resistances
                if isinstance(pob_baseline, dict) and isinstance(result.get("profile"), dict):
                    gaps = result["profile"].get("gaps") or []
                    res_map = {
                        "uncapped_fire_res": ("Fire", float(pob_baseline.get("fire_res") or 0.0), 75.0, "Resistance Uncapped"),
                        "uncapped_cold_res": ("Cold", float(pob_baseline.get("cold_res") or 0.0), 75.0, "Resistance Uncapped"),
                        "uncapped_lightning_res": ("Lightning", float(pob_baseline.get("lightning_res") or 0.0), 75.0, "Resistance Uncapped"),
                        "uncapped_chaos_res": ("Chaos", float(pob_baseline.get("chaos_res") or 0.0), 0.0, "Resistance Uncapped"),
                        "low_chaos_res": ("Chaos", float(pob_baseline.get("chaos_res") or 0.0), 40.0, "Low Chaos Resistance"),
                    }
                    new_gaps = []
                    for g in gaps:
                        gid = str(g.get("id") or "")
                        if gid in res_map:
                            lbl, rval, target_cap, prefix = res_map[gid]
                            if rval >= target_cap:
                                continue
                            if gid == "low_chaos_res":
                                g = {**g, "title": f"Low Chaos Resistance ({rval:.0f}% / {target_cap:.0f}%+)"}
                            else:
                                g = {**g, "title": f"{lbl} {prefix} ({rval:.0f}% / {target_cap:.0f}%)"}
                        new_gaps.append(g)
                    result["profile"]["gaps"] = new_gaps
        def _resolve_gem(gem_name: str) -> dict[str, Any]:
            meta = state.skill_icons.get((gem_name or "").strip().lower()) or {}
            icon = meta.get("icon") or state.economy_index.get_icon(gem_name)
            return {
                "name": gem_name,
                "icon": icon or None,
                "color": int(meta.get("color", 4) or 4),
            }

        main_skill_name = parsed["skills"]["main_skill"] or ""
        main_skill_meta = _resolve_gem(main_skill_name) if main_skill_name else {"icon": None}
        main_supports_detail = [_resolve_gem(s) for s in (parsed["skills"]["main_supports"] or [])]

        equipped_enriched: dict[str, Any] = {}
        for slot, item in (parsed["equipped_items"] or {}).items():
            if not isinstance(item, dict):
                continue
            copy_item = dict(item)
            iname = str(copy_item.get("name") or "")
            copy_item["icon"] = state.economy_index.get_icon(iname) or _SLOT_FALLBACK_ICONS.get(slot)
            raw_runes = list(copy_item.get("socketed_runes") or [])
            copy_item["socket_count"] = int(copy_item.get("socket_count") or len(raw_runes))
            copy_item["socketed_runes"] = raw_runes
            copy_item["rune_details"] = [
                {"name": r, "icon": state.economy_index.get_icon(r)}
                for r in raw_runes
            ]
            equipped_enriched[slot] = copy_item

        # Auto-sync analyzed build to shared Live Session for zero-paste Overlay!
        try:
            label = f"{parsed['class_name']} · {parsed['ascendancy']} (Lv {parsed['level']})"
            state.live_session.set_active_build(
                source="web_analyze",
                label=label,
                build_input=req.build_input,
                raw_xml=str(parsed.get("raw_xml") or ""),
            )
        except Exception:
            pass

        return {
            "build": {
                "class_name": parsed["class_name"],
                "ascendancy": parsed["ascendancy"],
                "level": parsed["level"],
                "tree_version": parsed["tree_version"],
                "main_skill": main_skill_name,
                "main_skill_icon": main_skill_meta["icon"],
                "main_supports": parsed["skills"]["main_supports"],
                "main_supports_detail": main_supports_detail,
                "player_stats": parsed["player_stats"],
                "equipped_items": equipped_enriched,
                "allocated_count": len(parsed["tree"]["allocated_nodes"]),
                "allocated_nodes": list(parsed["tree"]["allocated_nodes"]),
            },
            "economy": {
                "loaded": state.economy_index.loaded,
                "league": req.league or state.economy_index.league,
                "ex_per_div": state.economy_index.ex_per_div,
                "fetched_at": state.economy_index.fetched_at,
                "currency_icons": state.economy_index.get_currency_icons(),
            },
            "pob_baseline": pob_baseline,
            "accessories": audit_jewels_flasks_charms(parsed, state.compiled["tree"], engine=None),
            **result,
        }

    @app.get("/api/gear/bases/{slot}")
    def gear_bases(slot: str) -> dict[str, Any]:
        affixes, _ = state.ensure_affixes()
        return {"slot": slot, "bases": list_bases_for_slot(affixes, slot)[:40]}

    @app.post("/api/gear/audit")
    def gear_audit(req: GearAuditRequest) -> dict[str, Any]:
        if not state.pob_engine or not state.pob_engine.available:
            raise HTTPException(status_code=503, detail="PoB2 calculation engine is not available.")
        try:
            parsed = parse_build(req.build_input)
            return run_gear_audit(str(parsed.get("raw_xml") or ""), state.pob_engine, mode=req.mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/gear/synthesize")
    def gear_synthesize(req: GearSynthesizeRequest) -> dict[str, Any]:
        if not state.pob_engine or not state.pob_engine.available:
            raise HTTPException(status_code=503, detail="PoB2 calculation engine is not available.")
        try:
            parsed = parse_build(req.build_input)
            affixes, trade_stats = state.ensure_affixes()
            league = req.league or state.economy_index.league or "Standard"
            return synthesize_slot_targets(
                raw_xml=str(parsed.get("raw_xml") or ""),
                slot=req.slot,
                affix_data=affixes,
                trade_stats=trade_stats,
                engine=state.pob_engine,
                mode=req.mode,
                max_budget_div=req.max_budget_div,
                league=league,
                base_override=req.base_type,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/gear/compare")
    def gear_compare(req: GearCompareRequest) -> dict[str, Any]:
        if not state.pob_engine or not state.pob_engine.available:
            raise HTTPException(status_code=503, detail="PoB2 calculation engine is not available.")
        try:
            parsed = parse_build(req.build_input)
            return compare_pasted_item(
                raw_xml=str(parsed.get("raw_xml") or ""),
                slot=req.slot,
                item_text=req.item_text,
                engine=state.pob_engine,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/gear/accessories")
    def gear_accessories(req: GearAuditRequest) -> dict[str, Any]:
        if state.compiled is None:
            raise HTTPException(status_code=503, detail="Compiled PoB2 data not loaded.")
        try:
            parsed = parse_build(req.build_input)
            return audit_jewels_flasks_charms(
                parsed,
                state.compiled["tree"],
                engine=state.pob_engine,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/live/status")
    def live_status() -> dict[str, Any]:
        st = state.live_session.get_status()
        sess = getattr(state, "atlas_session", None)
        if sess is not None:
            try:
                snap = getattr(state.economy_index, "_snap", None) or {}
                ex_per_div = float((snap.get("rates") or {}).get("ex_per_div") or 360.0)
                st["active_farm_session"] = sess.get_summary(
                    live_status=st,
                    ex_per_div=ex_per_div,
                    currency_prices=snap.get("currency_prices") or {},
                )
            except Exception:
                st["active_farm_session"] = None
        cc = getattr(state, "custom_crafts", None)
        if cc is not None and cc.get_watchlist():
            try:
                from backend.economy_studio.market_service import scan_profitable_crafts

                routes = scan_profitable_crafts(
                    state.economy_index,
                    custom_recipes=cc.list_recipes(),
                    watchlist=cc.get_watchlist(),
                )
                st["craft_alerts"] = cc.evaluate_alerts(routes)[:3]
            except Exception:
                st["craft_alerts"] = []
        return st

    @app.get("/api/live/active-build")
    def live_active_build(pob_file_path: str | None = Query(default=None)) -> dict[str, Any]:
        if pob_file_path:
            try:
                state.live_session.load_local_pob_file(pob_file_path)
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

        build_input = state.live_session.get_active_build_input()
        ls = state.live_session.get_status()
        local_builds = ls.get("local_pob_builds") or []

        if not build_input and local_builds:
            try:
                state.live_session.load_local_pob_file(local_builds[0]["path"])
                build_input = state.live_session.get_active_build_input()
                ls = state.live_session.get_status()
            except Exception:
                pass

        return {
            "available": bool(build_input),
            "label": ls.get("active_build_label") or ls.get("character_name") or "Local PoB2 Build",
            "source": ls.get("active_build_source") or ("local_pob" if build_input else "none"),
            "build_input": build_input or "",
            "local_builds": ls.get("local_pob_builds") or [],
            "character_pob_linked": bool(ls.get("character_pob_linked")),
            "character_pob_path": str(ls.get("character_pob_path") or ""),
            "character_pob_name": str(ls.get("character_pob_name") or ""),
            "character_build_revision": str(ls.get("character_build_revision") or ""),
            "character_pob_hint": str(ls.get("character_pob_hint") or ""),
        }

    @app.post("/api/live/select-character")
    def live_select_character(req: LiveSelectRequest) -> dict[str, Any]:
        if req.client_txt_path:
            state.live_session.set_client_txt_path(req.client_txt_path)
        if req.character_name is not None:
            state.live_session.pin_character(
                req.character_name,
                class_name=req.class_name or "",
                level=int(req.level or 0),
            )
        if req.unbind_character_pob:
            cur_status = state.live_session.get_status()
            target_char = (req.character_name or cur_status.get("character_name") or "").strip()
            if target_char and target_char != "Unknown":
                state.live_session.unbind_character_pob(target_char)
        if req.pob_file_path:
            try:
                if req.bind_to_character:
                    cur_status = state.live_session.get_status()
                    target_char = (req.character_name or cur_status.get("character_name") or "").strip()
                    if target_char and target_char != "Unknown":
                        state.live_session.bind_character_pob(target_char, req.pob_file_path)
                    else:
                        state.live_session.load_local_pob_file(req.pob_file_path)
                else:
                    state.live_session.load_local_pob_file(req.pob_file_path)
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        return state.live_session.get_status()

    @app.post("/api/session/active")
    def session_set_active(req: SessionActiveRequest) -> dict[str, Any]:
        state.live_session.set_active_build(
            source=req.source,
            label=req.label or "Active Build",
            build_input=req.build_input,
            raw_xml=req.raw_xml,
            plan_summary=req.plan_summary,
        )
        return state.live_session.get_status()

    @app.post("/api/session/equip-item")
    def session_equip_item(req: SessionEquipRequest) -> dict[str, Any]:
        try:
            res = state.live_session.equip_item_in_active_build(req.slot, req.item_text)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {**res, "live_status": state.live_session.get_status()}

    @app.post("/api/gear/overlay-analyze")
    def gear_overlay_analyze(req: OverlayAnalyzeRequest) -> dict[str, Any]:
        """Unified fast endpoint for Companion HUD: live context + target + Craft Coach."""
        affixes, trade_stats = state.ensure_affixes()
        parsed_item = parse_clipboard_item(req.item_text, affixes)
        slot = (req.slot or parsed_item.get("slot") or "Weapon 1").strip()
        live_ctx = state.live_session.get_status()
        effective_build = (req.build_input or "").strip() or (state.live_session.get_active_build_input() or "")

        delta: dict[str, Any] = {}
        warnings: list[str] = []
        build_target: dict[str, Any] | None = None
        if effective_build and state.pob_engine and state.pob_engine.available:
            try:
                parsed_build = parse_build(effective_build)
                raw_xml = str(parsed_build.get("raw_xml") or "")
                cmp_res = compare_pasted_item(raw_xml, slot, req.item_text, state.pob_engine)
                delta = cmp_res.get("delta") or {}
                warnings = list(cmp_res.get("warnings") or [])
                league = state.economy_index.league or "Standard"
                cache_key = (effective_build[:120], len(effective_build), slot, league)
                target_cache = getattr(state, "_overlay_target_cache", None)
                if target_cache is None:
                    target_cache = {}
                    state._overlay_target_cache = target_cache
                if cache_key in target_cache:
                    build_target = target_cache[cache_key]
                else:
                    synth = synthesize_slot_targets(
                        raw_xml=raw_xml,
                        slot=slot,
                        affix_data=affixes,
                        trade_stats=trade_stats,
                        engine=state.pob_engine,
                        mode="balanced",
                        league=league,
                    )
                    targets = synth.get("targets") or []
                    picked = next((t for t in targets if t.get("tier") == "endgame"), targets[-1] if targets else None)
                    if picked:
                        build_target = {
                            "base_name": picked.get("base_name"),
                            "trade_url": picked.get("trade_url"),
                            "prefixes": picked.get("prefixes") or [],
                            "suffixes": picked.get("suffixes") or [],
                            "delta": picked.get("delta") or {},
                        }
                        target_cache[cache_key] = build_target
            except Exception as exc:
                warnings.append(f"PoB2 compare skipped: {exc}")

        price_div: float | None = None
        price_ex: float | None = None
        listing_count: int | None = None
        if str(parsed_item.get("rarity") or "").lower() == "unique":
            up_list = (getattr(state.economy_index, "_snap", None) or {}).get("unique_prices") or []
            u_name = str(parsed_item.get("name") or "").strip().lower()
            for u in up_list:
                if isinstance(u, dict) and str(u.get("name") or "").strip().lower() == u_name:
                    price_div = u.get("price_div")
                    price_ex = u.get("price_ex")
                    listing_count = u.get("listing_count")
                    break

        char_lvl = int(live_ctx.get("level") or 0) or None
        ctx_mode = str(live_ctx.get("context_mode") or "endgame_map")
        coach = analyze_item_craft(
            item_text=req.item_text,
            economy_index=state.economy_index,
            affix_data=affixes,
            archetype=req.archetype,
            budget_tier=req.budget_tier,
            build_target=build_target,
            character_level=char_lvl,
            context_mode=ctx_mode,
            trade_stats=trade_stats,
            league=state.economy_index.league or "Standard",
            previous_item_text=req.previous_item_text,
            craft_goal=req.craft_goal,
        )
        coach["pob_delta"] = delta or None

        # Auto-append evaluated item to the bottom 12-slot Loot Tray
        try:
            u_icon = None
            if str(parsed_item.get("rarity") or "").lower() == "unique":
                u_info = state.economy_index.get_unique_price(str(parsed_item.get("name") or ""), allow_corrupted=True)
                u_icon = (u_info or {}).get("icon")
            slot_icon = u_icon or _SLOT_FALLBACK_ICONS.get(slot)
            state.live_session.add_to_loot_tray({
                "slot": slot,
                "name": str(parsed_item.get("name") or parsed_item.get("base_type") or slot),
                "base_type": str(parsed_item.get("base_type") or ""),
                "rarity": str(parsed_item.get("rarity") or "Rare"),
                "icon": slot_icon,
                "item_text": req.item_text,
                "dps_pct": delta.get("dps_pct") if delta else None,
                "ehp_pct": delta.get("ehp_pct") if delta else None,
                "price_div": price_div,
                "craft_verdict": coach.get("verdict"),
            })
        except Exception:
            pass

        return {
            "ok": True,
            "slot": slot,
            "name": parsed_item.get("name", ""),
            "rarity": parsed_item.get("rarity", ""),
            "delta": delta,
            "warnings": warnings,
            "price_div": price_div,
            "price_ex": price_ex,
            "listing_count": listing_count,
            "craft_coach": coach,
            "live_context": {
                "character_name": live_ctx.get("character_name"),
                "class_name": live_ctx.get("class_name"),
                "level": live_ctx.get("level"),
                "zone_name": live_ctx.get("zone_name"),
                "act_label": live_ctx.get("act_label"),
                "area_level": live_ctx.get("area_level"),
                "context_mode": ctx_mode,
                "recommended_tab": live_ctx.get("recommended_tab"),
                "active_build_label": live_ctx.get("active_build_label"),
                "next_passives": live_ctx.get("next_passives") or [],
                "upcoming_trial": live_ctx.get("upcoming_trial"),
            },
        }

    @app.get("/api/poe2db/link")
    def poe2db_link(name: str = "", kind: str = "item") -> dict[str, str]:
        return build_poe2db_payload(name=name, kind=kind)

    @app.post("/api/build/diff")
    def build_diff(req: BuildDiffRequest) -> dict[str, Any]:
        tree_data = (state.compiled or {}).get("tree")
        engine = state.pob_engine if (req.use_pob_engine and state.pob_engine and state.pob_engine.available) else None
        try:
            return compare_builds(
                build_a_input=req.build_a_input,
                build_b_input=req.build_b_input,
                tree_data=tree_data,
                engine=engine,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/overlay/inventory")
    def overlay_inventory_get(
        source: Literal["live", "build"] = Query(default="live"),
    ) -> dict[str, Any]:
        from backend.overlay_inventory import build_overlay_inventory

        affixes, trade_stats = state.ensure_affixes()
        return build_overlay_inventory(
            live_session=state.live_session,
            economy_index=state.economy_index,
            affix_data=affixes,
            trade_stats=trade_stats,
            source=source,
        )

    @app.post("/api/overlay/clear-char-gear")
    def overlay_clear_char_gear() -> dict[str, Any]:
        from backend.overlay_inventory import build_overlay_inventory

        state.live_session.clear_character_gear()
        affixes, trade_stats = state.ensure_affixes()
        return {
            "ok": True,
            "inventory": build_overlay_inventory(
                live_session=state.live_session,
                economy_index=state.economy_index,
                affix_data=affixes,
                trade_stats=trade_stats,
                source="live",
            ),
        }

    @app.post("/api/overlay/sync-slot")
    def overlay_sync_slot(req: OverlaySyncSlotRequest) -> dict[str, Any]:
        from backend.overlay_inventory import build_overlay_inventory

        affixes, trade_stats = state.ensure_affixes()
        parsed_item = parse_clipboard_item(req.item_text, affixes)
        target_slot = (req.slot or parsed_item.get("slot") or "Weapon 1").strip()
        if target_slot == "Ring 1":
            ov = state.live_session.get_equipped_overrides()
            if req.prefer_ring2 or ("Ring 1" in ov and "Ring 2" not in ov and ov["Ring 1"].strip() != req.item_text.strip()):
                target_slot = "Ring 2"
        state.live_session.equip_item_in_active_build(target_slot, req.item_text)
        u_icon = None
        if str(parsed_item.get("rarity") or "").lower() == "unique":
            u_info = state.economy_index.get_unique_price(str(parsed_item.get("name") or ""), allow_corrupted=True)
            u_icon = (u_info or {}).get("icon")
        state.live_session.add_to_loot_tray({
            "slot": target_slot,
            "name": str(parsed_item.get("name") or parsed_item.get("base_type") or target_slot),
            "base_type": str(parsed_item.get("base_type") or ""),
            "rarity": str(parsed_item.get("rarity") or "Rare"),
            "icon": u_icon or _SLOT_FALLBACK_ICONS.get(target_slot),
            "item_text": req.item_text,
            "craft_verdict": "SYNCED",
        })
        return {
            "ok": True,
            "slot": target_slot,
            "inventory": build_overlay_inventory(
                live_session=state.live_session,
                economy_index=state.economy_index,
                affix_data=affixes,
                trade_stats=trade_stats,
            ),
        }

    @app.delete("/api/overlay/override/{slot}")
    def overlay_override_delete(slot: str) -> dict[str, Any]:
        from backend.overlay_inventory import build_overlay_inventory

        removed = state.live_session.clear_equipped_override(slot)
        affixes, trade_stats = state.ensure_affixes()
        return {
            "ok": True,
            "removed": removed,
            "inventory": build_overlay_inventory(
                live_session=state.live_session,
                economy_index=state.economy_index,
                affix_data=affixes,
                trade_stats=trade_stats,
            ),
        }

    @app.delete("/api/overlay/loot-tray/{item_id}")
    def overlay_loot_tray_delete(item_id: str) -> dict[str, Any]:
        removed = state.live_session.remove_from_loot_tray(item_id)
        return {"ok": True, "removed": removed}

    @app.post("/api/overlay/loot-tray/clear")
    def overlay_loot_tray_clear() -> dict[str, Any]:
        state.live_session.clear_loot_tray()
        return {"ok": True}

    register_planner_routes(app, state)
    register_studio_routes(app, state)

    @app.get("/overlay-app")
    @app.get("/overlay-app/")
    def overlay_app_redirect() -> RedirectResponse:
        return RedirectResponse(url="/?overlay=1")

    frontend_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if frontend_dist.is_dir():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend_app")

    return app


app = create_app(enable_auto_sync=True)
