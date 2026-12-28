import type { HoveredTreeNode } from "../types/optimizer";

export interface NodeRecommendation {
  deltaLabel: string;
  hops?: number;
  reason?: string;
  actionKind?: "Upgrade" | "Refund" | "Anoint";
}

export interface PlannerNodeHint {
  synergyPct?: number;
  pinned?: boolean;
  excluded?: boolean;
}

export interface NodePopoverProps {
  hovered: HoveredTreeNode | null;
  recommendation?: NodeRecommendation;
  plannerHint?: PlannerNodeHint;
}

const POPOVER_MARGIN = 12;
const POPOVER_OFFSET = 18;
const POPOVER_WIDTH = 280;
const POPOVER_HEIGHT = 160;

export function NodePopover(props: NodePopoverProps) {
  const { hovered, recommendation, plannerHint } = props;
  if (!hovered) return null;

  const { node, screenX, screenY, status } = hovered;

  // Clamp the popover inside the viewport, flipping to the left near the right edge.
  let left = screenX + POPOVER_OFFSET;
  if (typeof window !== "undefined" && left + POPOVER_WIDTH > window.innerWidth - POPOVER_MARGIN) {
    left = screenX - POPOVER_OFFSET - POPOVER_WIDTH;
  }
  left = clamp(left, POPOVER_MARGIN, (typeof window !== "undefined" ? window.innerWidth : POPOVER_WIDTH + POPOVER_MARGIN * 2) - POPOVER_WIDTH - POPOVER_MARGIN);
  const top = clamp(
    screenY - POPOVER_HEIGHT / 2,
    POPOVER_MARGIN,
    (typeof window !== "undefined" ? window.innerHeight : POPOVER_HEIGHT + POPOVER_MARGIN * 2) - POPOVER_HEIGHT - POPOVER_MARGIN,
  );

  const kindLabel = node.asc
    ? `${node.kind.replace("_", " ")} · ${node.asc}`
    : node.kind.replace("_", " ");

  return (
    <div className="node-popover glass-popover" style={{ left, top }}>
      <div className="popover-head">
        <span className="popover-title">{node.name || "Passive Node"}</span>
        <span className="popover-kind">{kindLabel}</span>
        <span className={`popover-dot ${status}`} />
      </div>
      {node.stats.length > 0 && (
        <ul className="popover-stats">
          {node.stats.map((stat, i) => (
            <li key={i}>{stat}</li>
          ))}
        </ul>
      )}
      {recommendation && (
        <div className="popover-footer">
          {recommendation.actionKind && (
            <span
              className={`popover-action-pill kind-${recommendation.actionKind.toLowerCase()}`}
            >
              {recommendation.actionKind === "Upgrade"
                ? "Recommended Upgrade"
                : recommendation.actionKind === "Refund"
                  ? "Suggested Refund"
                  : "Top Anoint"}
            </span>
          )}
          {recommendation.hops !== undefined && (
            <span className="popover-hops">{recommendation.hops} hops away</span>
          )}
          {recommendation.reason && (
            <span className="popover-reason">
              <strong>WHY:</strong> {recommendation.reason}
            </span>
          )}
          <span className="popover-delta">{recommendation.deltaLabel}</span>
        </div>
      )}
      {plannerHint && (
        <div className={`popover-planner-hint${plannerHint.pinned ? " pinned" : ""}${plannerHint.excluded ? " excluded" : ""}`}>
          {plannerHint.synergyPct !== undefined && plannerHint.synergyPct > 0 && (
            <span>Synergy {plannerHint.synergyPct}% · </span>
          )}
          {plannerHint.pinned
            ? "Pinned · Click to unpin"
            : plannerHint.excluded
              ? "Excluded · Right-click to restore"
              : "Click to Pin · Right-click to Exclude"}
        </div>
      )}
    </div>
  );
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(value, max));
}