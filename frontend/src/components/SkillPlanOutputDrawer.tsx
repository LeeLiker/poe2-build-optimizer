import { useEffect, useMemo, useState } from "react";
import {
  Ban,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  ExternalLink,
  MapPin,
  Pin,
  Radio,
  RotateCcw,
  Sparkles,
  X,
} from "lucide-react";
import { GameIcon } from "./GameIcon";
import { poe2dbUrl } from "../utils/poe2db";
import type { PlannerPlanResponse, ProgressionStage } from "../types/planner";

export interface SkillPlanOutputDrawerProps {
  open: boolean;
  onToggleOpen: () => void;
  plan: PlannerPlanResponse;
  stage: ProgressionStage;
  pinnedNodes: number[];
  excludedNodes: number[];
  onRemovePinned: (nodeId: number) => void;
  onRemoveExcluded: (nodeId: number) => void;
  onFocusNode: (nodeId: number) => void;
  onOpenInOptimizer: (exportCode: string) => void;
  onSelectAscendancy?: (className: string, ascendancy: string) => void;
  liveLevel?: number | null;
  liveCharacterName?: string | null;
  onStageChange?: (stage: ProgressionStage) => void;
}

const STAGE_ORDER: ProgressionStage[] = ["lv25", "lv50", "lv75", "lv95"];

function stageForLevel(level: number): ProgressionStage {
  if (level <= 25) return "lv25";
  if (level <= 50) return "lv50";
  if (level <= 75) return "lv75";
  return "lv95";
}

function buildSupportWhy(
  sup: { name: string; description: string; dps_pct?: number | null; pob_verified?: boolean },
  mainSkillName: string
): string {
  if (sup.pob_verified && sup.dps_pct != null && sup.dps_pct > 0) {
    return `PoB2 verified +${sup.dps_pct.toFixed(1)}% DPS boost for ${mainSkillName}.`;
  }
  const clean = (sup.description || "").replace(/\s+/g, " ").trim();
  if (!clean) return `Synergizes with ${mainSkillName} tags and scaling.`;
  const firstClause = clean.split(/[.!?]/)[0].trim();
  return firstClause.length > 96 ? `${firstClause.slice(0, 93)}…` : firstClause;
}

type SubTab = "route" | "gems" | "gear";

export function SkillPlanOutputDrawer({
  open,
  onToggleOpen,
  plan,
  stage,
  pinnedNodes,
  excludedNodes,
  onRemovePinned,
  onRemoveExcluded,
  onFocusNode,
  onOpenInOptimizer,
  onSelectAscendancy,
  liveLevel,
  liveCharacterName,
  onStageChange,
}: SkillPlanOutputDrawerProps) {
  const [subTab, setSubTab] = useState<SubTab>("route");
  const [copied, setCopied] = useState(false);

  const checklistKey = `poe2_planner_chk_${plan.kit_analysis.main_skill.name}_${plan.route.ascendancy}`;
  const [checkedIds, setCheckedIds] = useState<Record<number, boolean>>(() => {
    try {
      const raw = window.localStorage.getItem(checklistKey);
      return raw ? (JSON.parse(raw) as Record<number, boolean>) : {};
    } catch {
      return {};
    }
  });

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(checklistKey);
      setCheckedIds(raw ? (JSON.parse(raw) as Record<number, boolean>) : {});
    } catch {
      setCheckedIds({});
    }
  }, [checklistKey]);

  const toggleChecked = (nodeId: number) => {
    setCheckedIds((prev) => {
      const next = { ...prev, [nodeId]: !prev[nodeId] };
      if (!next[nodeId]) delete next[nodeId];
      try {
        window.localStorage.setItem(checklistKey, JSON.stringify(next));
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  };

  const resetChecklist = () => {
    setCheckedIds({});
    try {
      window.localStorage.removeItem(checklistKey);
    } catch {
      // Ignore storage errors
    }
  };

  const stageIdx = STAGE_ORDER.indexOf(stage);

  const stagePts = useMemo(() => {
    const s = plan.route.stages[stage];
    return s
      ? { main_points: s.main_points, ascendancy_points: s.ascendancy_points }
      : { main_points: 0, ascendancy_points: 0 };
  }, [plan.route.stages, stage]);

  const ascendancySteps = useMemo(() => {
    if (plan.route.ascendancy_order && plan.route.ascendancy_order.length > 0) {
      return plan.route.ascendancy_order;
    }
    return plan.route.milestones
      .filter((m) => m.kind === "ascendancy")
      .map((m, idx) => ({
        trial: idx + 1,
        points: Math.min(8, (idx + 1) * 2),
        node_id: m.node_id,
        name: m.name,
        stats: m.stats,
        stage: m.stage,
      }));
  }, [plan.route.ascendancy_order, plan.route.milestones]);

  const visibleMilestones = useMemo(
    () =>
      plan.route.milestones.filter(
        (m) =>
          STAGE_ORDER.indexOf(m.stage) <= stageIdx &&
          (ascendancySteps.length === 0 || m.kind !== "ascendancy")
      ),
    [plan.route.milestones, stageIdx, ascendancySteps.length]
  );

  const handleCopy = () => {
    navigator.clipboard.writeText(plan.export_code).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    });
  };

  if (!open) {
    return (
      <button
        className="planner-output-collapsed glass-pill"
        onClick={onToggleOpen}
      >
        <ChevronLeft size={14} />
        <span>Build Output</span>
      </button>
    );
  }

  return (
    <aside className="planner-output-drawer">
      {/* ─── Header ─── */}
      <div className="planner-output-header">
        <div className="planner-output-header-left">
          <h3 className="planner-output-title">
            {plan.route.class_name} · {plan.route.ascendancy}
          </h3>
          <p className="planner-output-subline">
            Lv {stage.replace("lv", "")} · {stagePts.main_points} main /{" "}
            {stagePts.ascendancy_points} asc · <span style={{ color: "#6ee7b7" }}>Connected ✓</span>
          </p>
          {plan.pob_baseline?.dps != null && (
            <div className="planner-output-pob-strip">
              <span className="planner-output-pob-stats">
                DPS {Math.round(plan.pob_baseline.dps).toLocaleString()} · EHP{" "}
                {Math.round(plan.pob_baseline.ehp ?? 0).toLocaleString()} · ES{" "}
                {Math.round(plan.pob_baseline.es ?? 0).toLocaleString()}
              </span>
              {plan.optimization_summary?.pob_optimized ? (
                <span className="planner-output-pob-pill" title={`PoB2 auto-optimized (${plan.optimization_summary.swaps_applied} swaps applied in ${plan.optimization_summary.rounds} rounds)`}>
                  {plan.optimization_summary.swaps_applied > 0
                    ? `Auto-Opt ${plan.optimization_summary.dps_gain_pct >= 0 ? "+" : ""}${plan.optimization_summary.dps_gain_pct.toFixed(1)}% DPS${
                        plan.optimization_summary.ehp_gain_pct != null && Math.abs(plan.optimization_summary.ehp_gain_pct) >= 0.1
                          ? ` · ${plan.optimization_summary.ehp_gain_pct >= 0 ? "+" : ""}${plan.optimization_summary.ehp_gain_pct.toFixed(1)}% EHP`
                          : ""
                      }`
                    : "PoB2 Optimal ✓"}
                </span>
              ) : (
                <span className="planner-output-pob-pill">PoB2 Verified</span>
              )}
            </div>
          )}
          {onSelectAscendancy && plan.kit_analysis.recommended_ascendancies.length > 1 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 4, marginTop: 6 }}>
              {plan.kit_analysis.recommended_ascendancies.slice(0, 3).map((rec) => {
                const active = rec.ascendancy === plan.route.ascendancy;
                return (
                  <button
                    key={rec.ascendancy}
                    type="button"
                    className={`planner-asc-pill${active ? " active" : ""}`}
                    onClick={() => onSelectAscendancy(rec.class_name, rec.ascendancy)}
                    title={`Switch to ${rec.class_name} · ${rec.ascendancy}`}
                  >
                    {rec.ascendancy}
                  </button>
                );
              })}
            </div>
          )}
        </div>
        <button
          className="planner-output-collapse-btn"
          onClick={onToggleOpen}
          aria-label="Collapse drawer"
        >
          <ChevronRight size={16} />
        </button>
      </div>

      {/* ─── Segmented Sub-tabs ─── */}
      <div className="planner-output-tabs">
        {(["route", "gems", "gear"] as const).map((t) => (
          <button
            key={t}
            className={`planner-output-tab${subTab === t ? " active" : ""}`}
            onClick={() => setSubTab(t)}
          >
            {t === "route" ? "Route" : t === "gems" ? "Gems" : "Gear & Trade"}
          </button>
        ))}
      </div>

      {/* ─── Scrollable Body ─── */}
      <div className="planner-output-scroll">
        {/* ──────── Route Tab ──────── */}
        {subTab === "route" && (
          <div className="planner-output-section">
            {liveLevel && liveLevel > 0 && (() => {
              const targetStage = stageForLevel(liveLevel);
              return (
                <div className="planner-live-sync-bar">
                  <span className="planner-live-sync-text">
                    <Radio size={11} aria-hidden />
                    Live: <strong>{liveCharacterName || "Character"}</strong> (Lv {liveLevel}) · Focus{" "}
                    <strong>{targetStage.replace("lv", "Lv ")}</strong>
                  </span>
                  {onStageChange && stage !== targetStage && (
                    <button
                      type="button"
                      className="planner-live-sync-btn"
                      onClick={() => onStageChange(targetStage)}
                    >
                      Sync Stage
                    </button>
                  )}
                </div>
              );
            })()}
            {plan.route.stage_balance?.[stage] && (() => {
              const sb = plan.route.stage_balance![stage];
              return (
                <div className="planner-balance-card" aria-label={`Stage ${stage} offense/defense balance`}>
                  <div className="planner-balance-row">
                    <span className="planner-balance-off">
                      Offense {sb.offense_pct}% ({sb.offense_notables})
                    </span>
                    <span className="planner-balance-def">
                      Defense {sb.defense_pct}% ({sb.defense_notables})
                    </span>
                  </div>
                  <div className="planner-balance-track">
                    <div className="planner-balance-fill-off" style={{ width: `${sb.offense_pct}%` }} />
                    <div className="planner-balance-fill-def" style={{ width: `${sb.defense_pct}%` }} />
                  </div>
                </div>
              );
            })()}
            {ascendancySteps.length > 0 && (
              <div className="planner-asc-trials-card" aria-label="Ascendancy Trial Order">
                <div className="planner-asc-trials-header">
                  <span className="planner-asc-trials-title">
                    Ascendancy Order · {plan.route.ascendancy}
                  </span>
                  <span className="planner-asc-trials-pts">
                    {stagePts.ascendancy_points}/8 pts
                  </span>
                </div>
                <ul className="planner-asc-trials-list">
                  {ascendancySteps.map((step) => {
                    const unlocked = STAGE_ORDER.indexOf(step.stage) <= stageIdx;
                    const isChecked = Boolean(checkedIds[step.node_id]);
                    return (
                      <li
                        key={step.node_id}
                        className={`planner-asc-trial-row${unlocked ? "" : " locked"}${isChecked ? " checked" : ""}`}
                        onClick={() => onFocusNode(step.node_id)}
                        role="button"
                        tabIndex={0}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") onFocusNode(step.node_id);
                        }}
                      >
                        <div className="planner-asc-trial-top">
                          <button
                            type="button"
                            className={`planner-chk-btn${isChecked ? " checked" : ""}`}
                            onClick={(e) => {
                              e.stopPropagation();
                              toggleChecked(step.node_id);
                            }}
                            aria-label={isChecked ? `Unmark ${step.name}` : `Mark ${step.name} allocated`}
                            title="Toggle allocated"
                          >
                            {isChecked && <Check size={10} aria-hidden />}
                          </button>
                          <span className="planner-asc-trial-badge">
                            T{step.trial} · {step.points}pts
                          </span>
                          <span className="planner-asc-trial-name">{step.name}</span>
                          <span className="planner-asc-trial-stage">
                            {step.stage.replace("lv", "Lv ")}
                          </span>
                          <a
                            href={poe2dbUrl(step.name)}
                            target="_blank"
                            rel="noreferrer"
                            className="poe2db-link"
                            onClick={(e) => e.stopPropagation()}
                          >
                            PoE2DB ↗
                          </a>
                        </div>
                        {step.stats.length > 0 && (
                          <div className="planner-why-chip">
                            <strong>WHY:</strong> {step.stats[0]}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
            {(pinnedNodes.length > 0 || excludedNodes.length > 0) && (
              <div className="planner-output-chips">
                {pinnedNodes.map((id) => (
                  <span key={`pin-${id}`} className="planner-chip planner-chip-pinned">
                    <Pin size={12} />
                    <span className="planner-chip-id">{id}</span>
                    <button
                      className="planner-chip-remove"
                      onClick={() => onRemovePinned(id)}
                      aria-label={`Remove pinned node ${id}`}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))}
                {excludedNodes.map((id) => (
                  <span key={`exc-${id}`} className="planner-chip planner-chip-excluded">
                    <Ban size={12} />
                    <span className="planner-chip-id">{id}</span>
                    <button
                      className="planner-chip-remove"
                      onClick={() => onRemoveExcluded(id)}
                      aria-label={`Remove excluded node ${id}`}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))}
              </div>
            )}

            {(() => {
              const allIds = [
                ...ascendancySteps.map((s) => s.node_id),
                ...visibleMilestones.map((m) => m.node_id),
              ];
              const totalCount = allIds.length;
              const doneCount = allIds.filter((id) => checkedIds[id]).length;
              const pct = totalCount > 0 ? Math.round((doneCount / totalCount) * 100) : 0;
              return totalCount > 0 ? (
                <div className="planner-checklist-bar">
                  <div className="planner-checklist-top">
                    <span>
                      Allocated Checklist: <strong>{doneCount} / {totalCount}</strong>
                    </span>
                    {doneCount > 0 && (
                      <button
                        type="button"
                        className="planner-checklist-reset"
                        onClick={resetChecklist}
                        title="Reset checklist"
                      >
                        <RotateCcw size={10} aria-hidden /> Reset
                      </button>
                    )}
                  </div>
                  <div className="planner-checklist-track">
                    <div className="planner-checklist-fill" style={{ width: `${pct}%` }} />
                  </div>
                </div>
              ) : null;
            })()}

            <ul className="planner-milestone-list">
              {visibleMilestones.map((m) => {
                const isChecked = Boolean(checkedIds[m.node_id]);
                return (
                  <li
                    key={m.node_id}
                    className={`planner-milestone-item${isChecked ? " checked" : ""}`}
                    onClick={() => onFocusNode(m.node_id)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") onFocusNode(m.node_id);
                    }}
                  >
                    <button
                      type="button"
                      className={`planner-chk-btn${isChecked ? " checked" : ""}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleChecked(m.node_id);
                      }}
                      aria-label={isChecked ? `Unmark ${m.name}` : `Mark ${m.name} allocated`}
                      title="Toggle allocated"
                    >
                      {isChecked && <Check size={10} aria-hidden />}
                    </button>
                    <span className={`planner-kind-badge planner-kind-${m.kind}`}>
                      {m.kind}
                    </span>
                    <span className="planner-milestone-name">{m.name}</span>
                    <span className="planner-milestone-stage">{m.stage.replace("lv", "Lv ")}</span>
                    {m.stats.length > 0 && (
                      <span className="planner-milestone-stat">{m.stats[0]}</span>
                    )}
                    <MapPin size={14} className="planner-milestone-pin" />
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {/* ──────── Gems Tab ──────── */}
        {subTab === "gems" && (
          <div className="planner-output-section">
            {/* Main Skill */}
            <div className="planner-gem-card planner-gem-main">
              <GameIcon src={plan.kit_analysis.main_skill.icon ?? undefined} alt={plan.kit_analysis.main_skill.name} size="md" />
              <div className="planner-gem-info">
                <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                  <strong className="planner-gem-name">
                    {plan.kit_analysis.main_skill.name}
                  </strong>
                  <a href={poe2dbUrl(plan.kit_analysis.main_skill.name)} target="_blank" rel="noreferrer" className="poe2db-link">
                    PoE2DB ↗
                  </a>
                </div>
                <p className="planner-gem-desc">
                  {plan.kit_analysis.main_skill.description}
                </p>
              </div>
            </div>

            {/* Top 5 Support Gems */}
            {plan.supports.length > 0 && (
              <>
                <h4 className="planner-output-heading">
                  <Sparkles size={14} /> Support Gems
                </h4>
                <ul className="planner-support-list">
                  {plan.supports.slice(0, 5).map((s) => (
                    <li key={s.game_id} className="planner-gem-card">
                      <GameIcon src={s.icon ?? undefined} alt={s.name} size="sm" />
                      <div className="planner-gem-info">
                        <div className="planner-gem-title-row">
                          <strong className="planner-gem-name">{s.name}</strong>
                          {s.dps_pct !== null && (
                            <span className="planner-badge planner-badge-emerald">
                              +{s.dps_pct.toFixed(1)}% DPS
                            </span>
                          )}
                          {s.pob_verified && (
                            <span className="planner-badge planner-badge-sky">PoB2</span>
                          )}
                          <a href={poe2dbUrl(s.name)} target="_blank" rel="noreferrer" className="poe2db-link">
                            PoE2DB ↗
                          </a>
                        </div>
                        <p className="planner-gem-desc">{s.description}</p>
                        <div className="planner-why-chip">
                          <strong>WHY:</strong>{" "}
                          {buildSupportWhy(s, plan.kit_analysis.main_skill.name)}
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )}

            {/* Secondary Skills */}
            {plan.secondary_links && plan.secondary_links.length > 0 ? (
              <>
                <h4 className="planner-output-heading">
                  <Sparkles size={14} /> Secondary Links
                </h4>
                <ul className="planner-secondary-list">
                  {plan.secondary_links.map((link) => (
                    <li key={link.skill_name} className="planner-secondary-item">
                      <div className="planner-secondary-header">
                        <GameIcon src={link.icon ?? undefined} alt={link.skill_name} size="sm" />
                        <strong>{link.skill_name}</strong>
                        <span className="planner-spirit-cost">
                          {link.spirit_cost} spirit
                        </span>
                      </div>
                      {link.supports.length > 0 && (
                        <div className="planner-support-pills">
                          {link.supports.map((sup) => (
                            <span key={sup.name} className="planner-support-pill">
                              <GameIcon src={sup.icon ?? undefined} alt={sup.name} size="xs" />
                              {sup.name}
                            </span>
                          ))}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            ) : plan.kit_analysis.secondary_skills.length > 0 ? (
              <>
                <h4 className="planner-output-heading">
                  <Sparkles size={14} /> Secondary Skills
                </h4>
                <ul className="planner-support-list">
                  {plan.kit_analysis.secondary_skills.map((s) => (
                    <li key={s.name} className="planner-gem-card">
                      <GameIcon src={s.icon ?? undefined} alt={s.name} size="sm" />
                      <div className="planner-gem-info">
                        <strong className="planner-gem-name">{s.name}</strong>
                        <p className="planner-gem-desc">{s.description}</p>
                        <div className="planner-why-chip">
                          <strong>WHY:</strong>{" "}
                          {buildSupportWhy(s, plan.kit_analysis.main_skill.name)}
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            ) : null}
          </div>
        )}

        {/* ──────── Gear & Trade Tab ──────── */}
        {subTab === "gear" && (
          <div className="planner-output-section">
            {/* Slot Priorities */}
            {plan.gear_blueprint.slots.length > 0 && (
              <>
                <h4 className="planner-output-heading">Slot Priorities</h4>
                <ul className="planner-slot-list">
                  {plan.gear_blueprint.slots.map((slot) => (
                    <li key={slot.slot} className="planner-slot-item">
                      <div className="planner-slot-header">
                        <GameIcon src={slot.icon ?? undefined} alt={slot.slot} size="xs" frame="glass" />
                        <strong className="planner-slot-name">{slot.slot}</strong>
                        {slot.recommended_base && (
                          <span className="planner-base-pill">
                            {slot.recommended_base}
                          </span>
                        )}
                        {slot.trade_url && (
                          <a
                            href={slot.trade_url}
                            target="_blank"
                            rel="noreferrer"
                            className="planner-trade-link"
                          >
                            <ExternalLink size={12} />
                            Trade2
                            {slot.matched_filter_count != null &&
                              slot.matched_filter_count > 0 &&
                              ` (${slot.matched_filter_count})`}
                          </a>
                        )}
                      </div>
                      {slot.recommended_rune && (slot.sockets ?? 0) > 0 && (
                        <div className="planner-slot-rune-row">
                          <GameIcon src={slot.recommended_rune.icon ?? undefined} alt={slot.recommended_rune.name} size="xs" frame="none" />
                          <span>
                            {slot.sockets}× socket · <strong>{slot.recommended_rune.name}</strong>
                          </span>
                        </div>
                      )}
                      {slot.priority_stats.length > 0 && (
                        <div className="planner-stat-chips">
                          {slot.priority_stats.map((stat) => (
                            <span key={stat} className="planner-stat-chip">
                              {stat}
                            </span>
                          ))}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}

            {/* Synergistic Uniques */}
            {plan.gear_blueprint.synergistic_uniques.length > 0 && (
              <>
                <h4 className="planner-output-heading">Synergistic Uniques</h4>
                <ul className="planner-unique-list">
                  {plan.gear_blueprint.synergistic_uniques.map((u) => {
                    const priceLabel =
                      u.price_div != null && u.price_div >= 0.5
                        ? `${u.price_div.toFixed(2)} div`
                        : u.price_ex != null
                          ? `${Math.round(u.price_ex)} ex`
                          : u.price_div != null
                            ? `${u.price_div.toFixed(3)} div`
                            : "";
                    return (
                      <li key={u.name} className="planner-unique-item">
                        <GameIcon src={u.icon ?? undefined} alt={u.name} size="sm" />
                        <span className="planner-unique-name" title={u.name}>
                          {u.name}
                        </span>
                        <a href={poe2dbUrl(u.name)} target="_blank" rel="noreferrer" className="poe2db-link">
                          PoE2DB ↗
                        </a>
                        {priceLabel && (
                          <span className="planner-price-pill">{priceLabel}</span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </>
            )}

            {/* Recommended Anoints */}
            {plan.gear_blueprint.recommended_anoints.length > 0 && (
              <>
                <h4 className="planner-output-heading">Recommended Anoints</h4>
                <ul className="planner-anoint-list">
                  {plan.gear_blueprint.recommended_anoints.map((a) => (
                    <li key={a.node_id} className="planner-anoint-item">
                      <button
                        className="planner-anoint-name-btn"
                        onClick={() => onFocusNode(a.node_id)}
                      >
                        {a.name}
                      </button>
                      <a href={poe2dbUrl(a.name)} target="_blank" rel="noreferrer" className="poe2db-link">
                        PoE2DB ↗
                      </a>
                      <span className="planner-anoint-recipe" style={{ display: "inline-flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
                        {a.recipe.map((em, ei) => (
                          <span key={`${em}-${ei}`} style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                            {a.emotion_icons?.[ei] && <GameIcon src={a.emotion_icons[ei] ?? undefined} alt={em} size="xs" frame="none" />}
                            {em}
                            {ei < a.recipe.length - 1 ? " +" : ""}
                          </span>
                        ))}
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            )}

            {/* Runes & Soul Cores */}
            {plan.gear_blueprint.recommended_runes.length > 0 && (
              <>
                <h4 className="planner-output-heading">Runes & Soul Cores</h4>
                <ul className="planner-rune-list">
                  {plan.gear_blueprint.recommended_runes.map((r) => (
                    <li key={r.name} className="planner-rune-item" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <GameIcon src={r.icon ?? undefined} alt={r.name} size="sm" frame="glass" />
                      <div style={{ display: "flex", flexDirection: "column", minWidth: 0, flex: 1 }}>
                        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                          <strong className="planner-rune-name">{r.name}</strong>
                          <a href={poe2dbUrl(r.name)} target="_blank" rel="noreferrer" className="poe2db-link">
                            PoE2DB ↗
                          </a>
                        </div>
                        <span className="planner-rune-slot">{r.slot}</span>
                        {r.stats.length > 0 && (
                          <span className="planner-rune-stat">{r.stats[0]}</span>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </div>

      {/* ─── Sticky Footer ─── */}
      <div className="planner-output-footer">
        <button className="planner-output-copy-btn" onClick={handleCopy}>
          {copied ? <Check size={14} /> : <Copy size={14} />}
          <span>{copied ? "Copied!" : "Copy PoB2 Code"}</span>
        </button>
        <button
          className="planner-output-primary-btn glass-btn-primary"
          onClick={() => onOpenInOptimizer(plan.export_code)}
        >
          Open in Optimizer
        </button>
      </div>
    </aside>
  );
}
