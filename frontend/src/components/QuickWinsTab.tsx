import { ArrowRight, Star } from "lucide-react";
import type { AnalyzeResponse, InspectorTab } from "../types/optimizer";
import { GameIcon, type GameIconFrame } from "./GameIcon";
import { formatPoBDelta } from "../utils/pobFormat";

interface QuickWinsTabProps {
  data: AnalyzeResponse;
  maxBudgetDiv: number | null;
  focusedNodeId: number | null;
  onFocusNode: (nodeId: number) => void;
  onOpenTab: (tab: InspectorTab) => void;
  onOpenWorkbench?: (slot: string) => void;
}

interface QuickActionItem {
  id: string;
  kicker: string;
  tone: "emerald" | "gold" | "coral";
  title: string;
  subtitle: string;
  whyText: string;
  ctaLabel: string;
  deltaLabel: string;
  deltaSub?: string;
  priceLabel: string;
  priceOrb?: string | null;
  icon?: string | null;
  frame: GameIconFrame;
  chips: string[];
  priorityScore: number;
  onClick: () => void;
}

function formatCost(priceDiv: number | null | undefined, priceEx: number | null | undefined): string {
  if (priceDiv !== null && priceDiv !== undefined && priceDiv >= 1) {
    return `${priceDiv.toFixed(1)} div`;
  }
  if (priceEx !== null && priceEx !== undefined && priceEx > 0) {
    return `${Math.round(priceEx)} ex`;
  }
  return "Live";
}

function efficiencyScore(impact: number, priceDiv?: number | null, bonus = 1): number {
  const base = Math.max(1, impact);
  const cost = priceDiv !== null && priceDiv !== undefined && priceDiv > 0 ? Math.max(0.25, priceDiv) : 0.4;
  return (base / Math.sqrt(cost)) * bonus;
}

function gapFixRoute(category: string, title: string): { tab: InspectorTab; label: string } {
  const text = `${category} ${title}`.toLowerCase();
  if (text.includes("socket") || text.includes("rune") || text.includes("anoint") || text.includes("catalyst")) {
    return { tab: "components", label: "Fix in Sockets →" };
  }
  if (text.includes("passive") || text.includes("tree") || text.includes("node") || text.includes("keystone")) {
    return { tab: "tree", label: "Fix in Tree →" };
  }
  return { tab: "gear", label: "Fix in Gear →" };
}

export function QuickWinsTab({
  data,
  maxBudgetDiv,
  focusedNodeId,
  onFocusNode,
  onOpenTab,
  onOpenWorkbench,
}: QuickWinsTabProps) {
  const actions: QuickActionItem[] = [];
  const currIcons = data.economy.currency_icons || {};
  const orbFor = (pDiv?: number | null, pEx?: number | null) => {
    if (pDiv !== null && pDiv !== undefined && pDiv >= 1) return currIcons["Divine Orb"] || null;
    if (pEx !== null && pEx !== undefined && pEx > 0) return currIcons["Exalted Orb"] || null;
    return null;
  };

  const topAnoint = data.anoint_recommendations[0];
  if (topAnoint) {
    const d = formatPoBDelta(topAnoint, `+${Math.round(topAnoint.score)}`);
    const whyText =
      topAnoint.reasons[0] ||
      "High-impact amulet anoint grants a full notable without spending passive points.";
    actions.push({
      id: `anoint-${topAnoint.node_id}`,
      kicker: "Amulet Anoint",
      tone: "gold",
      title: topAnoint.name,
      subtitle:
        topAnoint.emotion_names && topAnoint.emotion_names.length > 0
          ? topAnoint.emotion_names.join(" + ")
          : topAnoint.recipe.length > 0
            ? topAnoint.recipe.join(" + ")
            : topAnoint.stats.slice(0, 2).join(" · "),
      whyText,
      ctaLabel: "Focus on Tree →",
      deltaLabel: d.primary,
      deltaSub: d.secondary,
      priceLabel: formatCost(topAnoint.price_div, topAnoint.price_ex),
      priceOrb: orbFor(topAnoint.price_div, topAnoint.price_ex),
      icon: topAnoint.emotion_icons?.find(Boolean) || null,
      frame: "rare",
      chips: topAnoint.reasons.slice(0, 2),
      priorityScore: efficiencyScore(topAnoint.score, topAnoint.price_div, 1.25),
      onClick: () => onFocusNode(topAnoint.node_id),
    });
  }

  const topComp =
    data.component_recommendations.find((c) => c.is_empty_socket) ||
    data.component_recommendations[0];
  if (topComp) {
    const d = formatPoBDelta(topComp, `+${Math.round(topComp.score_delta)}`);
    const whyText = topComp.is_empty_socket
      ? `Free empty socket on ${topComp.slot} — guaranteed immediate stats with zero downside.`
      : topComp.reasons[0] || `Upgrades existing socket in ${topComp.slot} for cheap, guaranteed power.`;
    actions.push({
      id: `comp-${topComp.slot}-${topComp.suggested_component}`,
      kicker: topComp.is_empty_socket ? `${topComp.slot} · Empty Socket` : `${topComp.slot} Socket`,
      tone: "emerald",
      title: topComp.suggested_component,
      subtitle: topComp.stats[0] || `Replaces ${topComp.replaces || "empty socket"}`,
      whyText,
      ctaLabel: "Inspect Socket →",
      deltaLabel: d.primary,
      deltaSub: d.secondary,
      priceLabel: formatCost(topComp.price_div, topComp.price_ex),
      priceOrb: orbFor(topComp.price_div, topComp.price_ex),
      icon: topComp.icon || null,
      frame: "glass",
      chips: topComp.replaces ? [`Replace ${topComp.replaces}`] : ["Open Socket"],
      priorityScore: efficiencyScore(topComp.score_delta, topComp.price_div, topComp.is_empty_socket ? 1.55 : 1.1),
      onClick: () => onOpenTab("components"),
    });
  }

  const topSwap = data.passive_swaps[0];
  const topAdd = data.passive_additions[0];
  if (topSwap) {
    const d = formatPoBDelta(topSwap, `+${Math.round(topSwap.net_score_gain)}`);
    const dropNames = topSwap.drop_nodes.map((x) => x.name || `Node ${x.node_id}`).join(", ");
    actions.push({
      id: `swap-${topSwap.add_node_id}`,
      kicker: `Passive Swap · ${topSwap.points} pt`,
      tone: "emerald",
      title: topSwap.add_name || `Node ${topSwap.add_node_id}`,
      subtitle: dropNames ? `Drop ${dropNames}` : "Point-neutral passive upgrade",
      whyText: dropNames
        ? `Point-neutral respec: replaces weaker ${dropNames} for a net DPS/EHP gain.`
        : "Point-neutral swap upgrades tree efficiency with no extra levels needed.",
      ctaLabel: "Focus on Tree →",
      deltaLabel: d.primary,
      deltaSub: d.secondary,
      priceLabel: "Respec",
      icon: null,
      frame: "gem-dex",
      chips: [`${topSwap.drop_nodes.length} node${topSwap.drop_nodes.length === 1 ? "" : "s"} swapped`],
      priorityScore: efficiencyScore(topSwap.net_score_gain, 0.15, 1.35),
      onClick: () => onFocusNode(topSwap.add_node_id),
    });
  } else if (topAdd) {
    const d = formatPoBDelta(topAdd, `+${Math.round(topAdd.score)}`);
    const pts = topAdd.points_needed ?? topAdd.hops ?? 1;
    actions.push({
      id: `add-${topAdd.node_id}`,
      kicker: `Passive Node · +${pts} pt`,
      tone: "emerald",
      title: topAdd.name || `Node ${topAdd.node_id}`,
      subtitle: topAdd.stats.slice(0, 2).join(" · "),
      whyText: topAdd.reasons[0] || `Efficient next passive pickup, only ${pts} point(s) away.`,
      ctaLabel: "Focus on Tree →",
      deltaLabel: d.primary,
      deltaSub: d.secondary,
      priceLabel: `${pts} pt`,
      icon: null,
      frame: "gem-dex",
      chips: topAdd.reasons.slice(0, 2),
      priorityScore: efficiencyScore(topAdd.score / Math.max(1, pts), 0.25, 1.15),
      onClick: () => onFocusNode(topAdd.node_id),
    });
  }

  const topUniq = data.item_recommendations.unique_upgrades[0];
  const topRare = data.item_recommendations.rare_targets[0];
  if (topUniq) {
    const d = formatPoBDelta(topUniq, `+${Math.round(topUniq.score_delta)}`);
    actions.push({
      id: `uniq-${topUniq.slot}-${topUniq.suggested_unique}`,
      kicker: `Unique · ${topUniq.slot}`,
      tone: "gold",
      title: topUniq.suggested_unique,
      subtitle: `Over ${topUniq.current_item} (${topUniq.base_type})`,
      whyText:
        topUniq.reasons[0] ||
        `Direct unique upgrade for ${topUniq.slot} replacing ${topUniq.current_item}.`,
      ctaLabel: "Open Gear Workbench →",
      deltaLabel: d.primary,
      deltaSub: d.secondary,
      priceLabel: formatCost(topUniq.price_div, topUniq.price_ex),
      priceOrb: orbFor(topUniq.price_div, topUniq.price_ex),
      icon: topUniq.icon || null,
      frame: "unique",
      chips: topUniq.reasons.slice(0, 2),
      priorityScore: efficiencyScore(topUniq.score_delta, topUniq.price_div, 1.0),
      onClick: () => {
        onOpenTab("gear");
        onOpenWorkbench?.(topUniq.slot);
      },
    });
  } else if (topRare) {
    actions.push({
      id: `rare-${topRare.slot}`,
      kicker: `Weakest Slot · ${topRare.slot}`,
      tone: "coral",
      title: topRare.current_item,
      subtitle: topRare.priority_mods.slice(0, 3).join(" · "),
      whyText: topRare.reason || `Lowest-scoring gear slot (${topRare.slot}) — biggest room to craft or replace.`,
      ctaLabel: "Open Gear Workbench →",
      deltaLabel: `${Math.round(topRare.current_score)}`,
      priceLabel: "Craft / Buy",
      icon: data.build.equipped_items?.[topRare.slot]?.icon || null,
      frame: "rare",
      chips: ["Priority Upgrade"],
      priorityScore: 1,
      onClick: () => {
        onOpenTab("gear");
        onOpenWorkbench?.(topRare.slot);
      },
    });
  }

  const secondAdd = data.passive_additions.find((a) => !topSwap || a.node_id !== topSwap.add_node_id);
  if (secondAdd && actions.length < 5) {
    const d = formatPoBDelta(secondAdd, `+${Math.round(secondAdd.score)}`);
    const pts = secondAdd.points_needed ?? secondAdd.hops ?? 1;
    actions.push({
      id: `add2-${secondAdd.node_id}`,
      kicker: `Passive Target · +${pts} pt`,
      tone: "emerald",
      title: secondAdd.name || `Node ${secondAdd.node_id}`,
      subtitle: secondAdd.stats.slice(0, 2).join(" · "),
      whyText: secondAdd.reasons[0] || `Strong follow-up passive path (${pts} pt away).`,
      ctaLabel: "Focus on Tree →",
      deltaLabel: d.primary,
      deltaSub: d.secondary,
      priceLabel: `${pts} pt`,
      icon: null,
      frame: "gem-dex",
      chips: secondAdd.reasons.slice(0, 2),
      priorityScore: efficiencyScore(secondAdd.score / Math.max(1, pts), 0.35, 0.9),
      onClick: () => onFocusNode(secondAdd.node_id),
    });
  }

  const sortedActions = [...actions].sort((a, b) => b.priorityScore - a.priorityScore);
  const heroAction = sortedActions[0] || null;
  const followUpActions = sortedActions.slice(1);

  return (
    <div>
      <div className="section-header">
        <span>Upgrade Roadmap</span>
        <span className="section-header-accent">
          {sortedActions.length} within {maxBudgetDiv ? `${maxBudgetDiv} div` : "all budgets"}
        </span>
      </div>

      {sortedActions.length === 0 ? (
        <div className="glass-list">
          <div className="empty-state">No upgrades found under the current budget. Try increasing Max Budget.</div>
        </div>
      ) : (
        <>
          {heroAction && (
            <div className="quick-hero-card">
              <div className="quick-hero-head">
                <span className="quick-hero-badge">
                  <Star size={11} aria-hidden />
                  DO THIS NEXT · #1 PRIORITY
                </span>
                <span className="quick-hero-cost price-with-orb">
                  {heroAction.priceLabel}
                  {heroAction.priceOrb && (
                    <GameIcon src={heroAction.priceOrb} alt="orb" size="xs" frame="none" />
                  )}
                </span>
              </div>

              <div className="row-with-icon" style={{ marginTop: 8 }}>
                <GameIcon src={heroAction.icon} alt={heroAction.title} size="md" frame={heroAction.frame} />
                <div className="row-content-flex">
                  <div className="row-top">
                    <div style={{ minWidth: 0 }}>
                      <div className={`row-kicker ${heroAction.tone}`}>{heroAction.kicker}</div>
                      <div className="quick-hero-title">{heroAction.title}</div>
                    </div>
                    <div className="row-metric">
                      <div className={`row-delta${heroAction.tone === "coral" ? " coral" : ""}`}>
                        {heroAction.deltaLabel}
                      </div>
                      {heroAction.deltaSub && <div className="row-delta-sub">{heroAction.deltaSub}</div>}
                    </div>
                  </div>
                  {heroAction.subtitle && <div className="row-sub">{heroAction.subtitle}</div>}
                </div>
              </div>

              <div className="quick-why-line">
                <strong>WHY:</strong> {heroAction.whyText}
              </div>

              <button type="button" className="quick-hero-cta" onClick={heroAction.onClick}>
                <span>{heroAction.ctaLabel.replace(" →", "")}</span>
                <ArrowRight size={13} aria-hidden />
              </button>
            </div>
          )}

          {followUpActions.length > 0 && (
            <div className="glass-list" style={{ marginTop: 10 }}>
              {followUpActions.map((item, idx) => {
                const isNodeFocused = focusedNodeId !== null && item.id.endsWith(`-${focusedNodeId}`);
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`glass-row clickable${isNodeFocused ? " active" : ""}`}
                    onClick={item.onClick}
                  >
                    <div className="row-with-icon">
                      <span className="quick-step-badge">#{idx + 2}</span>
                      <GameIcon src={item.icon} alt={item.title} size="sm" frame={item.frame} />
                      <div className="row-content-flex">
                        <div className="row-top">
                          <div style={{ minWidth: 0 }}>
                            <div className={`row-kicker ${item.tone}`}>{item.kicker}</div>
                            <div className="row-title">{item.title}</div>
                          </div>
                          <div className="row-metric">
                            <div className={`row-delta${item.tone === "coral" ? " coral" : ""}`}>
                              {item.deltaLabel}
                            </div>
                            {item.deltaSub && <div className="row-delta-sub">{item.deltaSub}</div>}
                            <div className="row-price price-with-orb">
                              {item.priceLabel}
                              {item.priceOrb && (
                                <GameIcon src={item.priceOrb} alt="orb" size="xs" frame="none" />
                              )}
                            </div>
                          </div>
                        </div>
                        <div className="quick-why-compact">
                          <strong>WHY:</strong> {item.whyText}
                        </div>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </>
      )}

      {data.profile.gaps.length > 0 && (
        <>
          <div className="section-header">
            <span>Detected Build Gaps</span>
            <span>{data.profile.gaps.length}</span>
          </div>
          <div className="glass-list">
            {data.profile.gaps.map((gap, idx) => {
              const title = gap.title || gap.label || gap.category;
              const detail = gap.detail || gap.reason || gap.message || "";
              const sev = String(gap.severity).toLowerCase();
              const isHigh = sev === "critical" || sev === "high";
              const fix = gapFixRoute(gap.category, title);
              return (
                <div key={gap.id || idx} className="glass-row">
                  <div className="row-top" style={{ alignItems: "center" }}>
                    <div className="row-title">{title}</div>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                      <span className={`mini-chip ${isHigh ? "coral" : "gold"}`}>
                        {sev === "critical" ? "Critical" : isHigh ? "High" : "Check"}
                      </span>
                      <button
                        type="button"
                        className="gap-fix-btn"
                        onClick={() => onOpenTab(fix.tab)}
                      >
                        {fix.label}
                      </button>
                    </div>
                  </div>
                  {detail && <div className="row-sub">{detail}</div>}
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
