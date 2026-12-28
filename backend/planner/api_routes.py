"""FastAPI route definitions for the planner subsystem."""

from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from backend.pob_data.skill_catalog import load_skill_catalog, search_skills
from backend.planner.skill_dna import analyze_skill_kit
from backend.planner.pob_exporter import generate_full_plan


def _ensure_skill_catalog(state: Any) -> dict[str, Any]:
    """Load and cache the skill catalog on *state* if not already present."""
    catalog = getattr(state, "skill_catalog", None)
    if catalog is None:
        catalog = load_skill_catalog(
            state.compiled_dir / "skill_catalog.json",
            pob_dir=state.pob_dir,
        )
        state.skill_catalog = catalog
    return catalog


class AnalyzeKitRequest(BaseModel):
    """Request body for skill-kit analysis."""

    main_skill: str = Field(..., min_length=1)
    secondary_skills: list[str] = Field(default_factory=list)
    defense_pref: Literal["auto", "es_ci", "life_evasion", "life_armour"] = "auto"
    playstyle: Literal["auto", "hit_crit", "dot_ailment", "mana_stack"] = "auto"


class PlannerPlanRequest(BaseModel):
    """Request body for full build planning."""

    main_skill: str = Field(..., min_length=1)
    secondary_skills: list[str] = Field(default_factory=list)
    class_name: str | None = None
    ascendancy: str | None = None
    target_level: int = Field(default=95, ge=20, le=100)
    defense_pref: Literal["auto", "es_ci", "life_evasion", "life_armour"] = "auto"
    playstyle: Literal["auto", "hit_crit", "dot_ailment", "mana_stack"] = "auto"
    pinned_nodes: list[int] = Field(default_factory=list)
    excluded_nodes: list[int] = Field(default_factory=list)
    use_pob_engine: bool = True


def register_planner_routes(app: FastAPI, state: Any) -> None:
    """Register all planner-related endpoints on *app*."""

    @app.get("/api/planner/skills")
    async def get_skills(
        q: str = Query(default=""),
        category: str = Query(default="all"),
        limit: int = Query(default=60, ge=1, le=200),
    ) -> dict[str, Any]:
        """Search the skill catalog."""
        catalog = _ensure_skill_catalog(state)
        items = search_skills(catalog, query=q, category=category, limit=limit)
        return {"total": len(items), "items": items}

    @app.post("/api/planner/analyze-kit")
    async def post_analyze_kit(req: AnalyzeKitRequest) -> dict[str, Any]:
        """Analyze a skill kit and return DNA / archetype info."""
        if not getattr(state, "compiled", None):
            raise HTTPException(status_code=503, detail="Compiled data not loaded")
        catalog = _ensure_skill_catalog(state)
        try:
            result = analyze_skill_kit(
                req.main_skill,
                req.secondary_skills,
                catalog,
                state.compiled["tree"],
                defense_pref=req.defense_pref,
                playstyle=req.playstyle,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return result

    @app.post("/api/planner/plan")
    async def post_plan(req: PlannerPlanRequest) -> dict[str, Any]:
        """Generate a full build plan."""
        if not getattr(state, "compiled", None):
            raise HTTPException(status_code=503, detail="Compiled data not loaded")
        catalog = _ensure_skill_catalog(state)
        trade_stats: dict[str, str] | None = None
        if hasattr(state, "ensure_affixes"):
            try:
                _, trade_stats = state.ensure_affixes()
            except Exception:
                trade_stats = None
        try:
            result = generate_full_plan(
                main_skill=req.main_skill,
                secondary_skills=req.secondary_skills,
                catalog=catalog,
                compiled_data=state.compiled,
                economy_index=state.economy_index,
                engine=state.pob_engine if req.use_pob_engine else None,
                class_name=req.class_name,
                ascendancy=req.ascendancy,
                target_level=req.target_level,
                defense_pref=req.defense_pref,
                playstyle=req.playstyle,
                pinned_nodes=req.pinned_nodes,
                excluded_nodes=req.excluded_nodes,
                use_pob_engine=req.use_pob_engine,
                trade_stats=trade_stats,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        # Auto-sync Skill Plan to shared Live Session for zero-paste Overlay Next Nodes!
        live_session = getattr(state, "live_session", None)
        if live_session is not None:
            try:
                rt = result.get("route") or {}
                export_code = str(result.get("export_code") or "")
                raw_xml = ""
                if export_code:
                    from backend.pob_parser import decode_pob_code
                    try:
                        raw_xml = decode_pob_code(export_code)
                    except Exception:
                        raw_xml = ""
                live_session.set_active_build(
                    source="web_plan",
                    label=f"{req.main_skill} · {rt.get('ascendancy', '')}",
                    build_input=export_code,
                    raw_xml=raw_xml,
                    plan_summary={
                        "main_skill": req.main_skill,
                        "class_name": rt.get("class_name", ""),
                        "ascendancy": rt.get("ascendancy", ""),
                        "target_level": rt.get("target_level", req.target_level),
                        "milestones": rt.get("milestones") or [],
                        "ascendancy_order": rt.get("ascendancy_order") or [],
                    },
                )
            except Exception:
                pass

        return result
