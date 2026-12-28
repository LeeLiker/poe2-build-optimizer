import { GitCompare, PanelLeftOpen, Sparkles, TrendingUp } from "lucide-react";
import type { AnalyzeResponse, EconomyStatus, GearAuditResponse, InspectorTab } from "../types/optimizer";
import { QuickWinsTab } from "./QuickWinsTab";
import { PassiveTreeTab } from "./PassiveTreeTab";
import { GearUpgradesTab } from "./GearUpgradesTab";
import { ComponentsTab } from "./ComponentsTab";
import { GameIcon, gemColorToFrame } from "./GameIcon";
import { formatCompactNumber } from "../utils/pobFormat";

interface InspectorSheetProps {
  open: boolean;
  onToggleOpen: () => void;
  activeTab: InspectorTab;
  onTabChange: (tab: InspectorTab) => void;
  data: AnalyzeResponse | null;
  economyStatus: EconomyStatus | null;
  maxBudgetDiv: number | null;
  error: string | null;
  analyzing: boolean;
  syncing?: boolean;
  focusedNodeId: number | null;
  onFocusNode: (nodeId: number) => void;
  onSyncEconomy?: () => void;
  onLoadSample: () => void;
  auditData: GearAuditResponse | null;
  auditLoading: boolean;
  workbenchSlot: string | null;
  onRunAudit: () => void;
  onOpenWorkbench: (slot: string) => void;
  onFocusJewel?: (nodeId: number, radius: number, name: string) => void;
  onOpenDiff?: () => void;
  onOpenStudio?: (subTab?: "rates" | "crafts" | "coach" | "market" | "atlas") => void;
}

const TABS: Array<{ id: InspectorTab; label: string }> = [
  { id: "quick", label: "Quick" },
  { id: "tree", label: "Tree" },
  { id: "gear", label: "Gear" },
  { id: "components", label: "Sockets" },
];

function formatHeroStat(stats: Record<string, number | string>): string {
  const es = Number(stats.EnergyShield ?? stats.energy_shield ?? 0);
  const life = Number(stats.Life ?? stats.life ?? 0);
  if (life <= 1 && es > 0) return `ES ${Math.round(es).toLocaleString()}`;
  if (es > life && es > 500) return `ES ${Math.round(es).toLocaleString()}`;
  if (life > 0) return `Life ${Math.round(life).toLocaleString()}`;
  return "Ready";
}

export function InspectorSheet({
  open,
  onToggleOpen,
  activeTab,
  onTabChange,
  data,
  economyStatus,
  maxBudgetDiv,
  error,
  analyzing,
  focusedNodeId,
  onFocusNode,
  onLoadSample,
  auditData,
  auditLoading,
  workbenchSlot,
  onRunAudit,
  onOpenWorkbench,
  onFocusJewel,
  onOpenDiff,
  onOpenStudio,
}: InspectorSheetProps) {
  const emptySocketCount = data
    ? data.component_recommendations.filter((c) => c.is_empty_socket).length
    : 0;
  const missingAnoint = Boolean(
    data &&
      !data.build.equipped_items?.Amulet?.anoint &&
      data.anoint_recommendations.length > 0
  );
  const resItems: Array<{ label: string; value: number; minOk: number }> = [];
  if (data?.pob_baseline) {
    const b = data.pob_baseline;
    if (typeof b.fire_res === "number") resItems.push({ label: "Fire", value: b.fire_res, minOk: 75 });
    if (typeof b.cold_res === "number") resItems.push({ label: "Cold", value: b.cold_res, minOk: 75 });
    if (typeof b.lightning_res === "number") resItems.push({ label: "Light", value: b.lightning_res, minOk: 75 });
    if (typeof b.chaos_res === "number") resItems.push({ label: "Chaos", value: b.chaos_res, minOk: 0 });
  }
  const hasHealthRadar = Boolean(
    data && (resItems.length > 0 || emptySocketCount > 0 || missingAnoint || data.profile.gaps.length > 0)
  );
  return (
    <>
      {!open && (
        <button
          type="button"
          className="sheet-restore-btn glass-pill"
          onClick={onToggleOpen}
          title="Show Inspector"
        >
          <PanelLeftOpen size={15} />
          <span>{data ? `${data.build.ascendancy || data.build.class_name}` : "Inspector"}</span>
        </button>
      )}

      <aside className={`inspector-sheet glass-sheet${open ? "" : " collapsed"}`}>
        <div className="inspector-header">
          {data ? (
            <>
              <div className="inspector-title-row">
                <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
                  <GameIcon
                    src={data.build.main_skill_icon}
                    alt={data.build.main_skill || "Skill"}
                    size="md"
                    frame="gem-int"
                    title={data.build.main_skill}
                  />
                  <div style={{ minWidth: 0 }}>
                    <h1 className="inspector-title">
                      Lv {data.build.level} {data.build.ascendancy || data.build.class_name}
                    </h1>
                    <div className="inspector-subtitle-row" style={{ marginTop: 1 }}>
                      <span>
                        {data.build.class_name} · {data.build.main_skill || "Main Skill"}
                      </span>
                    </div>
                  </div>
                </div>
                <div style={{ textAlign: "right", flexShrink: 0 }}>
                  <div className="inspector-stat-hero">
                    {formatHeroStat(data.build.player_stats)}
                  </div>
                  <div style={{ fontSize: 11.5, color: "var(--text-secondary)", fontVariantNumeric: "tabular-nums" }}>
                    {data.build.allocated_count} Passives
                  </div>
                </div>
              </div>

              {(data.build.main_supports_detail?.length ?? 0) > 0 && (
                <div className="gem-strip" aria-label="Main skill and support links">
                  <GameIcon
                    src={data.build.main_skill_icon}
                    alt={data.build.main_skill || "Skill"}
                    size="sm"
                    frame="gem-int"
                    title={`${data.build.main_skill} (Main Skill)`}
                  />
                  <span className="gem-strip-link" />
                  {data.build.main_supports_detail!.map((sup, idx) => (
                    <GameIcon
                      key={`${sup.name}-${idx}`}
                      src={sup.icon}
                      alt={sup.name}
                      size="sm"
                      frame={gemColorToFrame(sup.color)}
                      title={`Support: ${sup.name}`}
                    />
                  ))}
                </div>
              )}

              {data.pob_baseline && (
                <div
                  className="pob-baseline-strip"
                  title={`Calculated by ${data.pob_baseline.engine} in ${data.pob_baseline.eval_ms ?? 0}ms`}
                >
                  <div className="pob-baseline-metrics">
                    <span className="pob-metric">
                      <span className="pob-metric-label">DPS</span>
                      <span className="pob-metric-val">{formatCompactNumber(data.pob_baseline.dps)}</span>
                    </span>
                    <span className="pob-metric">
                      <span className="pob-metric-label">EHP</span>
                      <span className="pob-metric-val">{formatCompactNumber(data.pob_baseline.ehp)}</span>
                    </span>
                    <span className="pob-metric">
                      <span className="pob-metric-label">ES</span>
                      <span className="pob-metric-val">{formatCompactNumber(data.pob_baseline.es)}</span>
                    </span>
                  </div>
                  <span className="pob-verified-tag">PoB2 Verified</span>
                </div>
              )}

              {hasHealthRadar && (
                <div className="health-radar-bar" aria-label="Build health diagnosis">
                  {resItems.map((r) => {
                    const ok = r.value >= r.minOk;
                    return (
                      <button
                        key={r.label}
                        type="button"
                        className={`health-pill ${ok ? "ok" : "warn"}`}
                        onClick={() => onTabChange("gear")}
                        title={ok ? `${r.label} Resistance OK` : `${r.label} Resistance uncapped (target ${r.minOk}%) — click to open Gear`}
                      >
                        {r.label} {Math.round(r.value)}%{ok ? "" : <span className="health-warn-icon" aria-hidden="true">⚠</span>}
                      </button>
                    );
                  })}
                  {emptySocketCount > 0 && (
                    <button
                      type="button"
                      className="health-pill warn"
                      onClick={() => onTabChange("components")}
                      title="Empty rune/soul core sockets detected — click to fill"
                    >
                      Empty Sockets: {emptySocketCount}
                    </button>
                  )}
                  {missingAnoint && (
                    <button
                      type="button"
                      className="health-pill gold"
                      onClick={() => onTabChange("components")}
                      title="Amulet has no anoint — click to see top anoints"
                    >
                      Missing Anoint
                    </button>
                  )}
                  {data.profile.gaps.length > 0 && (
                    <button
                      type="button"
                      className="health-pill warn"
                      onClick={() => onTabChange("quick")}
                      title="Click to inspect detected build gaps"
                    >
                      Build Gaps: {data.profile.gaps.length}
                    </button>
                  )}
                </div>
              )}

              <div className="tag-row">
                {(data.profile.keystones || []).slice(0, 2).map((ks) => (
                  <span key={ks} className="meta-pill">
                    {ks}
                  </span>
                ))}
                {onOpenDiff && (
                  <button
                    type="button"
                    className="meta-pill"
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 4,
                      cursor: "pointer",
                      background: "rgba(52, 211, 153, 0.14)",
                      borderColor: "rgba(52, 211, 153, 0.35)",
                      color: "#6ee7b7",
                    }}
                    onClick={onOpenDiff}
                    title="Compare builds & saved snapshots"
                  >
                    <GitCompare size={11} />
                    <span>Compare / Snapshots</span>
                  </button>
                )}
                {onOpenStudio && (
                  <button
                    type="button"
                    className="meta-pill"
                    style={{
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 4,
                      cursor: "pointer",
                      background: "rgba(229, 181, 103, 0.14)",
                      borderColor: "rgba(229, 181, 103, 0.38)",
                      color: "#f3d08f",
                    }}
                    onClick={() => onOpenStudio("rates")}
                    title="Open live Economy & Craft Studio"
                  >
                    <TrendingUp size={11} />
                    <span>Economy &amp; Craft ↗</span>
                  </button>
                )}
              </div>
            </>
          ) : (
            <>
              <div className="inspector-title-row">
                <h1 className="inspector-title">PoE 2 Optimizer</h1>
                <span className="meta-pill emerald">v1.0 Tree</span>
              </div>
              <div className="inspector-subtitle-row">
                <span>Real PoB2 tree & live league pricing</span>
              </div>
            </>
          )}

          <div className="inspector-tabs-wrap">
            <div className="inspector-tabs" role="tablist">
              {TABS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === t.id}
                  className={`inspector-tab-btn${activeTab === t.id ? " active" : ""}`}
                  onClick={() => onTabChange(t.id)}
                >
                  {t.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="inspector-body">
          {error && <div className="error-banner">{error}</div>}

          {!data && (
            <div className="glass-list">
              <div className="empty-state">
                <p style={{ margin: "0 0 12px" }}>
                  Paste a <strong>pobb.in</strong> link or <strong>PoB2</strong> export code in the top bar to highlight passive swaps, anoints, runes, and gear upgrades directly on the in-game tree.
                </p>
                <button
                  type="button"
                  className="glass-btn-primary"
                  disabled={analyzing}
                  onClick={onLoadSample}
                >
                  <Sparkles size={14} />
                  <span>{analyzing ? "Analyzing..." : "Load Sample Build"}</span>
                </button>
              </div>
            </div>
          )}

          {data && activeTab === "quick" && (
            <QuickWinsTab
              data={data}
              maxBudgetDiv={maxBudgetDiv}
              focusedNodeId={focusedNodeId}
              onFocusNode={onFocusNode}
              onOpenTab={onTabChange}
              onOpenWorkbench={onOpenWorkbench}
            />
          )}

          {data && activeTab === "tree" && (
            <PassiveTreeTab
              data={data}
              focusedNodeId={focusedNodeId}
              onFocusNode={onFocusNode}
            />
          )}

          {data && activeTab === "gear" && (
            <GearUpgradesTab
              recommendations={data.item_recommendations}
              equippedItems={data.build.equipped_items}
              exPerDiv={data.economy.ex_per_div}
              currencyIcons={data.economy.currency_icons || economyStatus?.currency_icons}
              auditData={auditData}
              auditLoading={auditLoading}
              workbenchSlot={workbenchSlot}
              accessories={data.accessories}
              onRunAudit={onRunAudit}
              onOpenWorkbench={onOpenWorkbench}
              onFocusJewel={onFocusJewel}
            />
          )}

          {data && activeTab === "components" && (
            <ComponentsTab
              anoints={data.anoint_recommendations}
              components={data.component_recommendations}
              catalysts={data.catalyst_recommendations}
              onFocusNode={onFocusNode}
              currencyIcons={data.economy.currency_icons || economyStatus?.currency_icons}
            />
          )}
        </div>
      </aside>
    </>
  );
}
