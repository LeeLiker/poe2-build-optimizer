"""Economy Studio API routes wired directly to market_service and craft_ev."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import FastAPI, Query
from pydantic import BaseModel, Field

from backend.economy_studio.craft_ev import estimate_rare_craft_vs_buy
from backend.economy_studio.item_craft_coach import (
    analyze_item_craft,
    get_craft_coach_samples,
)
from backend.economy_studio.market_service import (
    compute_atlas_profit,
    get_studio_overview,
    list_materials,
    list_uniques,
    scan_profitable_crafts,
)


class CraftVsBuyRequest(BaseModel):
    """Request body for craft-vs-buy EV comparison."""

    slot: str = Field(..., min_length=1)
    target_mods: list[str] = Field(default_factory=list)
    budget_tier: Literal["budget", "mid", "endgame"] = "mid"


class ItemCraftCoachRequest(BaseModel):
    """Request body for interactive pasted-item craft coaching."""

    item_text: str = Field(..., min_length=3)
    archetype: str = "auto"
    budget_tier: Literal["budget", "mid", "endgame"] = "mid"
    craft_goal: Literal["quick_upgrade", "endgame_bis", "profit_flip"] = "endgame_bis"
    build_input: str | None = None
    previous_item_text: str | None = None
    coach_mode: Literal["character_leveling", "endgame_trading"] = "endgame_trading"
    character_level: int | None = Field(default=None, ge=1, le=100)
    context_mode: str | None = None


class CraftSimulateRequest(BaseModel):
    item_text: str = Field(..., min_length=3)
    action: str = Field(..., min_length=2)
    archetype: str = "auto"
    trials: int = Field(default=100, ge=10, le=200)
    seed: int | None = None


class CraftRecombineRequest(BaseModel):
    left_item_text: str = Field(..., min_length=3)
    right_item_text: str = Field(..., min_length=3)
    archetype: str = "auto"


class HybridAtlasRequest(BaseModel):
    mechanics: list[str] = Field(default_factory=lambda: ["breach", "delirium"])
    tower_overlaps: int = Field(default=2, ge=1, le=4)
    maps_per_hour: float = Field(default=12.0, ge=4.0, le=30.0)
    completion_rate: float = Field(default=100.0, ge=50.0, le=100.0)


class AtlasSessionStartRequest(BaseModel):
    strategy_id: str = Field(..., min_length=1)
    strategy_name: str = Field(..., min_length=1)
    expected_div_hr: float = Field(default=0.0, ge=0.0)


class AtlasSessionDropRequest(BaseModel):
    name: str = Field(..., min_length=1)
    qty: float = Field(default=1.0, gt=0.0)
    unit_ex: float | None = Field(default=None, ge=0.0)


class AtlasSessionMapRequest(BaseModel):
    count: int = Field(default=1, ge=1, le=50)


class CustomCraftCreateRequest(BaseModel):
    name: str = Field(..., min_length=1)
    category: str = "Custom"
    inputs: list[dict[str, Any]] = Field(..., min_length=1)
    outcomes: list[dict[str, Any]] = Field(..., min_length=1)
    cycle_sec: float = Field(default=15.0, ge=2.0, le=600.0)
    notes: str = ""


class CraftWatchlistRequest(BaseModel):
    route_id: str = Field(..., min_length=1)
    min_roi_pct: float = Field(default=10.0)
    watch: bool | None = None


class QuickPriceCheckRequest(BaseModel):
    text: str = Field(..., min_length=1)


def _ensure_custom_crafts(state: Any) -> Any:
    store = getattr(state, "custom_crafts", None)
    if store is None:
        from backend.economy_studio.custom_crafts import CustomCraftsStore

        cache_parent = getattr(getattr(state, "economy_cache_path", None), "parent", None)
        path = (cache_parent / "custom_crafts.json") if cache_parent else "data/custom_crafts.json"
        store = CustomCraftsStore(path=path)
        state.custom_crafts = store
    return store


def _ensure_atlas_session(state: Any) -> Any:
    sess = getattr(state, "atlas_session", None)
    if sess is None:
        from backend.economy_studio.atlas_session import AtlasFarmSession

        cache_parent = getattr(getattr(state, "economy_cache_path", None), "parent", None)
        sess_path = (cache_parent / "atlas_farm_session.json") if cache_parent else "data/atlas_farm_session.json"
        sess = AtlasFarmSession(path=sess_path)
        state.atlas_session = sess
    return sess


def _resolve_live_status(state: Any) -> dict[str, Any]:
    ls_mgr = getattr(state, "live_session", None)
    if ls_mgr is not None:
        try:
            return ls_mgr.get_status()
        except Exception:
            pass
    return {}


def register_studio_routes(app: FastAPI, state: Any) -> None:
    """Register all /api/studio/* routes on *app*."""

    @app.get("/api/studio/overview")
    def studio_overview() -> dict[str, Any]:
        return get_studio_overview(state.economy_index)

    @app.get("/api/studio/materials")
    def studio_materials(
        category: str = Query(default="all"),
        q: str = Query(default=""),
        sort_by: Literal["price_desc", "price_asc", "name", "volume_desc"] = Query(
            default="price_desc"
        ),
        limit: int = Query(default=120, ge=1, le=300),
    ) -> dict[str, Any]:
        return list_materials(
            state.economy_index,
            category=category,
            query=q,
            sort_by=sort_by,
            limit=limit,
        )

    @app.get("/api/studio/uniques")
    def studio_uniques(
        category: str = Query(default="all"),
        q: str = Query(default=""),
        min_div: float = Query(default=0.0, ge=0.0),
        sort_by: Literal["price_desc", "price_asc", "listings_desc", "change_desc"] = Query(
            default="price_desc"
        ),
        limit: int = Query(default=120, ge=1, le=300),
    ) -> dict[str, Any]:
        return list_uniques(
            state.economy_index,
            category=category,
            query=q,
            min_div=min_div,
            sort_by=sort_by,
            limit=limit,
        )

    @app.get("/api/studio/crafts")
    def studio_crafts(
        fee_rate: float = Query(default=0.02, ge=0.0, le=0.5),
        spread_rate: float = Query(default=0.0, ge=0.0, le=0.3),
        batch_size: int = Query(default=1, ge=1, le=500),
        budget_div: float = Query(default=0.0, ge=0.0, le=5000.0),
        sort_by: Literal["profit_desc", "roi_desc", "cost_asc", "div_hr_desc"] = Query(
            default="profit_desc"
        ),
    ) -> dict[str, Any]:
        store = _ensure_custom_crafts(state)
        routes = scan_profitable_crafts(
            state.economy_index,
            fee_rate=fee_rate,
            sort_by=sort_by,
            spread_rate=spread_rate,
            batch_size=batch_size,
            budget_div=budget_div,
            custom_recipes=store.list_recipes(),
            watchlist=store.get_watchlist(),
        )
        return {
            "items": routes,
            "alerts": store.evaluate_alerts(routes),
            "watchlist": store.get_watchlist(),
        }

    @app.get("/api/studio/crafts/custom")
    def studio_crafts_custom_list() -> dict[str, Any]:
        store = _ensure_custom_crafts(state)
        return {"items": store.list_recipes()}

    @app.post("/api/studio/crafts/custom")
    def studio_crafts_custom_create(req: CustomCraftCreateRequest) -> dict[str, Any]:
        from fastapi import HTTPException

        store = _ensure_custom_crafts(state)
        try:
            recipe = store.add_recipe(
                name=req.name,
                category=req.category,
                inputs=req.inputs,
                outcomes=req.outcomes,
                cycle_sec=req.cycle_sec,
                notes=req.notes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "recipe": recipe, "items": store.list_recipes()}

    @app.delete("/api/studio/crafts/custom/{recipe_id}")
    def studio_crafts_custom_delete(recipe_id: str) -> dict[str, Any]:
        store = _ensure_custom_crafts(state)
        deleted = store.delete_recipe(recipe_id)
        return {"ok": True, "deleted": deleted}

    @app.post("/api/studio/crafts/watchlist")
    def studio_crafts_watchlist(req: CraftWatchlistRequest) -> dict[str, Any]:
        store = _ensure_custom_crafts(state)
        res = store.toggle_watch(req.route_id, min_roi_pct=req.min_roi_pct, watch=req.watch)
        routes = scan_profitable_crafts(
            state.economy_index,
            custom_recipes=store.list_recipes(),
            watchlist=store.get_watchlist(),
        )
        return {**res, "alerts": store.evaluate_alerts(routes)}

    @app.get("/api/studio/atlas-profit")
    def studio_atlas_profit(
        maps_per_hour: float = Query(default=12.0, ge=4.0, le=30.0),
        tablet_tier: Literal["alch_go", "mid", "juiced"] = Query(default="mid"),
        completion_rate: float = Query(default=100.0, ge=50.0, le=100.0),
        budget_div: float = Query(default=0.0, ge=0.0, le=1000.0),
        use_live_pace: bool = Query(default=False),
    ) -> dict[str, Any]:
        ls = _resolve_live_status(state)
        eff_mph = maps_per_hour
        if use_live_pace and float(ls.get("live_maps_per_hour") or 0.0) >= 4.0:
            eff_mph = float(ls["live_maps_per_hour"])
        return compute_atlas_profit(
            state.economy_index,
            maps_per_hour=eff_mph,
            tablet_tier=tablet_tier,
            completion_rate_pct=completion_rate,
            starting_budget_div=budget_div,
            live_status=ls,
        )

    @app.post("/api/studio/atlas-profit/hybrid")
    def studio_atlas_hybrid(req: HybridAtlasRequest) -> dict[str, Any]:
        from backend.economy_studio.atlas_session import compute_hybrid_atlas_plan

        return compute_hybrid_atlas_plan(
            economy_index=state.economy_index,
            mechanics=req.mechanics,
            tower_overlaps=req.tower_overlaps,
            maps_per_hour=req.maps_per_hour,
            completion_rate_pct=req.completion_rate,
        )

    @app.get("/api/studio/atlas-session")
    def studio_atlas_session_get() -> dict[str, Any]:
        sess = _ensure_atlas_session(state)
        ls = _resolve_live_status(state)
        snap = getattr(state.economy_index, "_snap", None) or {}
        ex_per_div = float((snap.get("rates") or {}).get("ex_per_div") or 360.0)
        return sess.get_summary(
            live_status=ls,
            ex_per_div=ex_per_div,
            currency_prices=snap.get("currency_prices") or {},
        )

    @app.post("/api/studio/atlas-session/start")
    def studio_atlas_session_start(req: AtlasSessionStartRequest) -> dict[str, Any]:
        sess = _ensure_atlas_session(state)
        ls = _resolve_live_status(state)
        snap = getattr(state.economy_index, "_snap", None) or {}
        ex_per_div = float((snap.get("rates") or {}).get("ex_per_div") or 360.0)
        sess.start_session(
            strategy_id=req.strategy_id,
            strategy_name=req.strategy_name,
            expected_div_hr=req.expected_div_hr,
            live_status=ls,
        )
        return sess.get_summary(
            live_status=ls,
            ex_per_div=ex_per_div,
            currency_prices=snap.get("currency_prices") or {},
        )

    @app.post("/api/studio/atlas-session/drop")
    def studio_atlas_session_drop(req: AtlasSessionDropRequest) -> dict[str, Any]:
        sess = _ensure_atlas_session(state)
        ls = _resolve_live_status(state)
        snap = getattr(state.economy_index, "_snap", None) or {}
        cp = snap.get("currency_prices") or {}
        unit_ex = req.unit_ex
        if unit_ex is None:
            p = state.economy_index.get_price_ex(req.name)
            if p is None:
                up = state.economy_index.get_unique_price(req.name)
                p = float(up["price_ex"]) if up else 0.0
            unit_ex = float(p or 0.0)
        sess.log_drop(req.name, req.qty, float(unit_ex))
        ex_per_div = float((snap.get("rates") or {}).get("ex_per_div") or 360.0)
        return sess.get_summary(
            live_status=ls,
            ex_per_div=ex_per_div,
            currency_prices=cp,
        )

    @app.post("/api/studio/atlas-session/map")
    def studio_atlas_session_map(req: AtlasSessionMapRequest) -> dict[str, Any]:
        sess = _ensure_atlas_session(state)
        sess.log_map(req.count)
        ls = _resolve_live_status(state)
        snap = getattr(state.economy_index, "_snap", None) or {}
        ex_per_div = float((snap.get("rates") or {}).get("ex_per_div") or 360.0)
        return sess.get_summary(
            live_status=ls,
            ex_per_div=ex_per_div,
            currency_prices=snap.get("currency_prices") or {},
        )

    @app.post("/api/studio/atlas-session/stop")
    def studio_atlas_session_stop() -> dict[str, Any]:
        sess = _ensure_atlas_session(state)
        sess.stop_session()
        ls = _resolve_live_status(state)
        snap = getattr(state.economy_index, "_snap", None) or {}
        ex_per_div = float((snap.get("rates") or {}).get("ex_per_div") or 360.0)
        return sess.get_summary(
            live_status=ls,
            ex_per_div=ex_per_div,
            currency_prices=snap.get("currency_prices") or {},
        )

    @app.post("/api/studio/craft-vs-buy")
    def studio_craft_vs_buy(req: CraftVsBuyRequest) -> dict[str, Any]:
        return estimate_rare_craft_vs_buy(
            slot=req.slot,
            target_mods=req.target_mods,
            budget_tier=req.budget_tier,
            economy_index=state.economy_index,
        )

    @app.get("/api/studio/item-craft-coach/samples")
    def studio_item_craft_coach_samples() -> dict[str, Any]:
        return {"items": get_craft_coach_samples()}

    @app.post("/api/studio/item-craft-coach")
    def studio_item_craft_coach(req: ItemCraftCoachRequest) -> dict[str, Any]:
        from backend.optimizer.gear_optimizer import (
            compare_pasted_item,
            synthesize_slot_targets,
        )
        from backend.pob_parser import parse_build

        affixes, trade_stats = state.ensure_affixes()
        pob_delta: dict[str, Any] | None = None
        build_target: dict[str, Any] | None = None
        ls = _resolve_live_status(state)
        eff_level = (
            req.character_level
            if req.character_level is not None
            else (int(ls.get("level") or 0) or int(ls.get("area_level") or 0) or None)
        )
        eff_context = req.context_mode or (
            "leveling"
            if (req.coach_mode == "character_leveling" and (eff_level or 0) < 65)
            else "endgame_map"
        )
        eff_budget = (
            "budget"
            if (req.coach_mode == "character_leveling" and (eff_level or 0) < 65)
            else ("endgame" if req.coach_mode == "endgame_trading" else req.budget_tier)
        )
        build_personalization: dict[str, Any] | None = None
        if ls.get("has_active_build") or ls.get("character_name") not in (None, "", "Unknown"):
            prio: list[str] = []
            cls_l = str(ls.get("class_name") or "").lower()
            if any(k in cls_l for k in ("sorceress", "witch", "monk", "invoker", "stormweaver")):
                prio.extend(["energy shield", "spell", "cast speed", "mana"])
            elif any(k in cls_l for k in ("ranger", "deadeye", "mercenary", "shadow", "assassin", "infiltrator")):
                prio.extend(["movement speed", "attack speed", "projectile", "evasion"])
            elif any(k in cls_l for k in ("duelist", "master at arms", "knight")):
                prio.extend(["maximum life", "attack speed", "physical", "armour"])
            else:
                prio.extend(["maximum life", "resistance", "armour", "physical"])
            build_personalization = {
                "active_build_label": str(ls.get("active_build_label") or ls.get("character_name") or "Active Build"),
                "character_name": str(ls.get("character_name") or ""),
                "class_name": str(ls.get("class_name") or ""),
                "level": int(ls.get("level") or 0),
                "priority_stats": prio,
                "notes": f"Tailored for {ls.get('active_build_label') or ls.get('class_name') or 'your active build'}",
            }

        # Best-effort PoB2 comparison + BiS target synthesis when a build link is provided
        if req.build_input and req.build_input.strip() and state.pob_engine and state.pob_engine.available:
            try:
                parsed_build = parse_build(req.build_input.strip())
                raw_xml = str(parsed_build.get("raw_xml") or "")
                from backend.economy_studio.item_craft_coach import parse_clipboard_item

                parsed_item = parse_clipboard_item(req.item_text, affixes)
                slot = str(parsed_item.get("slot") or "Weapon 1")
                cmp_res = compare_pasted_item(raw_xml, slot, req.item_text, state.pob_engine)
                pob_delta = cmp_res.get("delta")
                league = state.economy_index.league or "Standard"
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
            except Exception:
                pass

        result = analyze_item_craft(
            item_text=req.item_text,
            economy_index=state.economy_index,
            affix_data=affixes,
            archetype=req.archetype,
            build_target=build_target,
            trade_stats=trade_stats,
            league=state.economy_index.league or "Standard",
            previous_item_text=req.previous_item_text,
            build_personalization=build_personalization,
            craft_goal=req.craft_goal,
            coach_mode=req.coach_mode,
            character_level=eff_level,
            context_mode=eff_context,
            budget_tier=eff_budget,
        )
        result["pob_delta"] = pob_delta
        return result

    @app.post("/api/studio/item-craft-coach/simulate")
    def studio_item_craft_coach_simulate(req: CraftSimulateRequest) -> dict[str, Any]:
        from fastapi import HTTPException
        from backend.economy_studio.craft_simulator import simulate_craft_action

        affixes, _trade_stats = state.ensure_affixes()
        try:
            return simulate_craft_action(
                item_text=req.item_text,
                action=req.action,
                economy_index=state.economy_index,
                affix_data=affixes,
                archetype=req.archetype,
                trials=req.trials,
                seed=req.seed,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/studio/item-craft-coach/recombine")
    def studio_item_craft_coach_recombine(req: CraftRecombineRequest) -> dict[str, Any]:
        from backend.economy_studio.craft_simulator import evaluate_recombinator

        affixes, _trade_stats = state.ensure_affixes()
        return evaluate_recombinator(
            left_item_text=req.left_item_text,
            right_item_text=req.right_item_text,
            economy_index=state.economy_index,
            affix_data=affixes,
            archetype=req.archetype,
        )

    @app.post("/api/studio/quick-price-check")
    def studio_quick_price_check(req: QuickPriceCheckRequest) -> dict[str, Any]:
        from backend.economy_studio.item_craft_coach import parse_clipboard_item

        raw = req.text.strip()
        is_clipboard = "\n" in raw and ("Rarity:" in raw or "Item Class:" in raw)
        parsed: dict[str, Any] = {}
        query_name = raw
        if is_clipboard:
            affixes, _trade_stats = state.ensure_affixes()
            parsed = parse_clipboard_item(raw, affixes)
            query_name = str(parsed.get("name") or parsed.get("base_type") or raw).strip()

        q_lower = query_name.lower()
        rarity = str(parsed.get("rarity") or "").strip().lower()
        snap = getattr(state.economy_index, "_snap", None) or {}
        ex_per_div = float((snap.get("rates") or {}).get("ex_per_div") or 0.0) or 360.0
        unique_list = snap.get("unique_prices") or []
        currency_map = snap.get("currency_prices") or {}

        def _fmt_unique(u: dict[str, Any]) -> dict[str, Any]:
            p_ex = float(u.get("price_ex") or 0.0)
            p_div = float(u.get("price_div") or (p_ex / ex_per_div if ex_per_div > 0 else 0.0))
            return {
                "kind": "unique",
                "name": str(u.get("name") or ""),
                "base_type": str(u.get("base_type") or ""),
                "category": str(u.get("category") or "Unique"),
                "price_ex": p_ex,
                "price_div": p_div,
                "listing_count": u.get("listing_count"),
                "change_pct": float(u.get("change_pct") or 0.0),
                "icon": u.get("icon"),
                "corrupted": bool(u.get("corrupted")),
                "can_open_coach": False,
            }

        def _fmt_mat(name: str, entry: Any) -> dict[str, Any]:
            if isinstance(entry, dict):
                p_ex = float(entry.get("price_ex") or entry.get("value_ex") or 0.0)
                icon = entry.get("icon")
                cat = str(entry.get("category") or "Currency")
            else:
                p_ex = float(entry or 0.0)
                icon = state.economy_index.get_icon(name)
                cat = "Currency"
            p_div = p_ex / ex_per_div if ex_per_div > 0 else 0.0
            return {
                "kind": "material",
                "name": name,
                "base_type": "",
                "category": cat,
                "price_ex": p_ex,
                "price_div": p_div,
                "listing_count": None,
                "change_pct": 0.0,
                "icon": icon,
                "corrupted": False,
                "can_open_coach": False,
            }

        unique_exact: list[dict[str, Any]] = []
        unique_sub: list[dict[str, Any]] = []
        if not is_clipboard or rarity == "unique":
            for u in unique_list:
                if not isinstance(u, dict):
                    continue
                un = str(u.get("name") or "").strip().lower()
                if not un:
                    continue
                if un == q_lower:
                    unique_exact.append(_fmt_unique(u))
                elif q_lower and q_lower in un:
                    unique_sub.append(_fmt_unique(u))

        mat_exact: list[dict[str, Any]] = []
        mat_sub: list[dict[str, Any]] = []
        if not is_clipboard or rarity in ("currency", "normal", ""):
            for m_name, m_val in currency_map.items():
                mn = str(m_name or "").strip().lower()
                if not mn:
                    continue
                if mn == q_lower:
                    mat_exact.append(_fmt_mat(m_name, m_val))
                elif q_lower and q_lower in mn:
                    mat_sub.append(_fmt_mat(m_name, m_val))

        if is_clipboard and rarity == "unique" and (unique_exact or unique_sub):
            ordered = unique_exact + unique_sub
            top = ordered[0]
            return {"found": True, **top, "matches": ordered[:5]}

        if mat_exact or unique_exact:
            ordered = mat_exact + unique_exact + mat_sub + unique_sub
            top = ordered[0]
            return {"found": True, **top, "matches": ordered[:5]}

        if is_clipboard and rarity in ("rare", "magic", "normal"):
            return {
                "found": True,
                "kind": "rare_item",
                "name": str(parsed.get("name") or parsed.get("base_type") or "Rare Item"),
                "base_type": str(parsed.get("base_type") or ""),
                "slot": str(parsed.get("slot") or ""),
                "rarity": str(parsed.get("rarity") or "Rare"),
                "category": str(parsed.get("rarity") or "Rare"),
                "price_ex": 0.0,
                "price_div": 0.0,
                "listing_count": None,
                "change_pct": 0.0,
                "icon": None,
                "corrupted": bool(parsed.get("corrupted")),
                "note": "Rare items vary by roll — open in Item Craft Coach to evaluate & craft.",
                "can_open_coach": True,
                "matches": [],
            }

        ordered = mat_sub + unique_sub
        if ordered:
            ordered.sort(key=lambda x: float(x.get("price_ex") or 0.0), reverse=True)
            top = ordered[0]
            return {"found": True, **top, "matches": ordered[:5]}

        return {
            "found": False,
            "kind": "unknown",
            "name": query_name,
            "base_type": "",
            "category": "",
            "price_ex": 0.0,
            "price_div": 0.0,
            "listing_count": None,
            "change_pct": 0.0,
            "icon": None,
            "can_open_coach": is_clipboard,
            "note": "No matching currency or unique found in the live league cache.",
            "matches": [],
        }
