import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Compass, Search, X } from "lucide-react";
import type {
  AnalyzeResponse,
  BuildDiffResponse,
  TreeVisualNode,
} from "../types/optimizer";
import type { PlannerPlanResponse } from "../types/planner";
import { formatPoBDelta } from "../utils/pobFormat";

export interface TreeOverlayControlsProps {
  appMode: "optimize" | "planner";
  treeNodes: TreeVisualNode[];
  onFlyToNode: (nodeId: number, zoom?: number) => void;
  onFocusNode: (nodeId: number) => void;
  focusedNodeId: number | null;
  // Optimize state
  data: AnalyzeResponse | null;
  showDiff: boolean;
  showDiffOverlay: boolean;
  diffResult: BuildDiffResponse | null;
  recommendedAddCount: number;
  recommendedDropCount: number;
  jewelCount: number;
  rightDrawerOpen?: boolean;
  // Planner state
  plannerPlan: PlannerPlanResponse | null;
  pinnedCount: number;
  excludedCount: number;
  showHeatmap: boolean;
}

interface TourStop {
  key: string;
  nodeId: number;
  kind: "Swap" | "Add" | "Anoint" | "Drop";
  label: string;
  delta: string;
}

const KIND_RANK: Record<TreeVisualNode["kind"], number> = {
  keystone: 0,
  notable: 1,
  socket: 2,
  asc_start: 3,
  class_start: 4,
  small: 5,
};

export function TreeOverlayControls({
  appMode,
  treeNodes,
  onFlyToNode,
  onFocusNode,
  focusedNodeId,
  data,
  showDiff,
  showDiffOverlay,
  diffResult,
  recommendedAddCount,
  recommendedDropCount,
  jewelCount,
  rightDrawerOpen,
  plannerPlan,
  pinnedCount,
  excludedCount,
  showHeatmap,
}: TreeOverlayControlsProps) {
  const [searchQuery, setSearchQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [tourIndex, setTourIndex] = useState(0);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const searchWrapRef = useRef<HTMLDivElement | null>(null);

  // Build deduplicated camera tour stops for Optimize mode
  const tourStops = useMemo<TourStop[]>(() => {
    if (appMode !== "optimize" || !data) return [];
    const seen = new Set<number>();
    const stops: TourStop[] = [];
    const push = (stop: TourStop) => {
      if (!stop.nodeId || seen.has(stop.nodeId)) return;
      seen.add(stop.nodeId);
      stops.push(stop);
    };

    for (const s of data.passive_swaps.slice(0, 4)) {
      push({
        key: `swap-${s.add_node_id}`,
        nodeId: s.add_node_id,
        kind: "Swap",
        label: s.add_name || `Node ${s.add_node_id}`,
        delta: formatPoBDelta(s, `+${Math.round(s.net_score_gain)}`).primary,
      });
    }
    for (const a of data.passive_additions.slice(0, 6)) {
      push({
        key: `add-${a.node_id}`,
        nodeId: a.node_id,
        kind: "Add",
        label: a.name || `Node ${a.node_id}`,
        delta: formatPoBDelta(a, `+${Math.round(a.score)}`).primary,
      });
    }
    for (const an of data.anoint_recommendations.slice(0, 2)) {
      push({
        key: `anoint-${an.node_id}`,
        nodeId: an.node_id,
        kind: "Anoint",
        label: an.name || `Node ${an.node_id}`,
        delta: formatPoBDelta(an, `+${Math.round(an.score)}`).primary,
      });
    }
    for (const r of data.passive_removals.slice(0, 3)) {
      push({
        key: `drop-${r.node_id}`,
        nodeId: r.node_id,
        kind: "Drop",
        label: r.name || `Node ${r.node_id}`,
        delta: "Refund",
      });
    }
    return stops;
  }, [appMode, data]);

  // Sync tourIndex when user clicks a node in Inspector that is part of tourStops
  useEffect(() => {
    if (focusedNodeId === null || tourStops.length === 0) return;
    const matchIdx = tourStops.findIndex((s) => s.nodeId === focusedNodeId);
    if (matchIdx >= 0) setTourIndex(matchIdx);
  }, [focusedNodeId, tourStops]);

  useEffect(() => {
    if (tourIndex >= tourStops.length) setTourIndex(0);
  }, [tourIndex, tourStops.length]);

  // '/' shortcut focuses inline tree search; Escape blurs & closes dropdown
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && searchOpen) {
        setSearchOpen(false);
        searchInputRef.current?.blur();
        return;
      }
      if (e.key !== "/") return;
      const tag = (e.target as HTMLElement | null)?.tagName || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      e.preventDefault();
      searchInputRef.current?.focus();
      setSearchOpen(true);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [searchOpen]);

  // Close search dropdown on outside click
  useEffect(() => {
    if (!searchOpen) return;
    const onClick = (e: MouseEvent) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(e.target as Node)) {
        setSearchOpen(false);
      }
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [searchOpen]);

  // Filter tree nodes for inline search
  const searchResults = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (q.length < 2) return [];
    const matches: TreeVisualNode[] = [];
    for (const n of treeNodes) {
      if (!n.name && n.stats.length === 0) continue;
      const hay = `${n.name || ""} ${(n.stats || []).join(" ")}`.toLowerCase();
      if (hay.includes(q)) {
        matches.push(n);
      }
    }
    matches.sort((a, b) => {
      const aNameHit = (a.name || "").toLowerCase().includes(q) ? 0 : 1;
      const bNameHit = (b.name || "").toLowerCase().includes(q) ? 0 : 1;
      if (aNameHit !== bNameHit) return aNameHit - bNameHit;
      return (KIND_RANK[a.kind] ?? 9) - (KIND_RANK[b.kind] ?? 9);
    });
    return matches.slice(0, 8);
  }, [searchQuery, treeNodes]);

  const jumpToStop = (idx: number) => {
    if (tourStops.length === 0) return;
    const wrapped = ((idx % tourStops.length) + tourStops.length) % tourStops.length;
    setTourIndex(wrapped);
    const stop = tourStops[wrapped];
    onFocusNode(stop.nodeId);
    onFlyToNode(stop.nodeId, 0.24);
  };

  const activeStop = tourStops[tourIndex] || null;

  const handleSelectSearchNode = (node: TreeVisualNode) => {
    onFocusNode(node.id);
    onFlyToNode(node.id, 0.24);
    setSearchOpen(false);
  };

  const searchClassName =
    appMode === "planner"
      ? "tree-search-wrap planner-centered"
      : rightDrawerOpen
        ? "tree-search-wrap shifted-left"
        : "tree-search-wrap";

  const showOptimizeDiffLegend = appMode === "optimize" && Boolean(data) && showDiffOverlay && Boolean(diffResult);
  const showOptimizeLegend = appMode === "optimize" && Boolean(data) && showDiff && !showOptimizeDiffLegend;
  const showPlannerLegend = appMode === "planner" && Boolean(plannerPlan);
  const hasAnoint = Boolean(data && data.anoint_recommendations.length > 0);

  return (
    <>
      {/* ─── Inline Passive Tree Search ─── */}
      {treeNodes.length > 0 && (
        <div className={searchClassName} ref={searchWrapRef}>
          <div className={`tree-search-pill glass-pill${searchOpen ? " focused" : ""}`}>
            <Search size={13} className="tree-search-icon" aria-hidden />
            <input
              ref={searchInputRef}
              type="text"
              className="tree-search-input"
              placeholder="Search node or stat… (/)"
              value={searchQuery}
              onFocus={() => setSearchOpen(true)}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setSearchOpen(true);
              }}
              aria-label="Search passive tree node or stat"
            />
            {searchQuery && (
              <button
                type="button"
                className="tree-search-clear"
                onClick={() => {
                  setSearchQuery("");
                  searchInputRef.current?.focus();
                }}
                aria-label="Clear search"
              >
                <X size={12} aria-hidden />
              </button>
            )}
          </div>
          {searchOpen && searchQuery.trim().length >= 2 && (
            <div className="tree-search-dropdown glass-card" role="listbox">
              {searchResults.length === 0 ? (
                <div className="tree-search-empty">No matching nodes found</div>
              ) : (
                searchResults.map((n) => (
                  <button
                    key={n.id}
                    type="button"
                    className="tree-search-item"
                    onClick={() => handleSelectSearchNode(n)}
                  >
                    <div className="tree-search-item-top">
                      <span className="tree-search-item-name">{n.name || `Node ${n.id}`}</span>
                      <span className={`tree-search-kind kind-${n.kind}`}>
                        {n.kind.replace("_", " ")}
                      </span>
                    </div>
                    {n.stats.length > 0 && (
                      <div className="tree-search-item-stat">{n.stats[0]}</div>
                    )}
                  </button>
                ))
              )}
            </div>
          )}
        </div>
      )}

      {/* ─── Optimize Upgrade Camera Tour Bar ─── */}
      {appMode === "optimize" && data && !showOptimizeDiffLegend && activeStop && (
        <div className="tree-tour-bar glass-pill" role="region" aria-label="Recommended passive upgrades tour">
          <button
            type="button"
            className="tree-tour-btn"
            onClick={() => jumpToStop(tourIndex - 1)}
            title="Previous recommended upgrade"
            aria-label="Previous upgrade"
          >
            <ChevronLeft size={13} aria-hidden />
            <span>Prev</span>
          </button>
          <button
            type="button"
            className="tree-tour-center"
            onClick={() => jumpToStop(tourIndex)}
            title={`Focus ${activeStop.label}`}
          >
            <Compass size={12} aria-hidden />
            <span className="tree-tour-count">
              {tourIndex + 1}/{tourStops.length}
            </span>
            <span className={`tree-tour-kind kind-${activeStop.kind.toLowerCase()}`}>
              {activeStop.kind}
            </span>
            <span className="tree-tour-label">{activeStop.label}</span>
            <span className="tree-tour-delta">{activeStop.delta}</span>
          </button>
          <button
            type="button"
            className="tree-tour-btn"
            onClick={() => jumpToStop(tourIndex + 1)}
            title="Next recommended upgrade"
            aria-label="Next upgrade"
          >
            <span>Next</span>
            <ChevronRight size={13} aria-hidden />
          </button>
        </div>
      )}

      {/* ─── Floating Color Legend ─── */}
      {showOptimizeDiffLegend && diffResult && (
        <div className="tree-legend-pill glass-pill">
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#e5b567" }} />
            Shared ({diffResult.tree_diff.shared_nodes.length})
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#34d399" }} />
            Gained ({diffResult.tree_diff.only_b_nodes.length})
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#f87171" }} />
            Removed ({diffResult.tree_diff.only_a_nodes.length})
          </span>
        </div>
      )}

      {showOptimizeLegend && data && (
        <div className="tree-legend-pill glass-pill">
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#e5b567" }} />
            Allocated ({data.build.allocated_count})
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#34d399" }} />
            Add ({recommendedAddCount})
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#f87171" }} />
            Drop ({recommendedDropCount})
          </span>
          {hasAnoint && (
            <span className="legend-item">
              <span className="legend-swatch legend-ring-gold" />
              Anoint
            </span>
          )}
          {jewelCount > 0 && (
            <span className="legend-item">
              <span className="legend-swatch legend-ring-cyan" />
              Jewel Radius ({jewelCount})
            </span>
          )}
        </div>
      )}

      {showPlannerLegend && (
        <div className="tree-legend-pill glass-pill planner-legend">
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#e5b567" }} />
            Route
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#34d399" }} />
            Pinned ({pinnedCount})
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: "#f87171" }} />
            Excluded ({excludedCount})
          </span>
          {showHeatmap && (
            <span className="legend-item">
              <span className="legend-swatch legend-heat" />
              Synergy Heat
            </span>
          )}
        </div>
      )}
    </>
  );
}
