import type { AnalyzeResponse } from "../types/optimizer";
import { formatPoBDelta } from "../utils/pobFormat";

interface PassiveTreeTabProps {
  data: AnalyzeResponse;
  focusedNodeId: number | null;
  onFocusNode: (nodeId: number) => void;
}

export function PassiveTreeTab({ data, focusedNodeId, onFocusNode }: PassiveTreeTabProps) {
  return (
    <div>
      {data.passive_swaps.length > 0 ? (
        <>
          <div className="section-header">
            <span>Top Point-Neutral Swaps</span>
            <span className="section-header-accent">{data.passive_swaps.length}</span>
          </div>
          <div className="glass-list">
            {data.passive_swaps.slice(0, 8).map((sw, idx) => {
              const dropNames = sw.drop_nodes.map((d) => d.name || `Node ${d.node_id}`).join(", ");
              const d = formatPoBDelta(sw, `+${Math.round(sw.net_score_gain)}`);
              return (
                <button
                  key={`${sw.add_node_id}-${idx}`}
                  type="button"
                  className={`glass-row clickable${focusedNodeId === sw.add_node_id ? " active" : ""}`}
                  onClick={() => onFocusNode(sw.add_node_id)}
                >
                  <div className="row-top">
                    <div>
                      <div className="row-kicker emerald">Swap · {sw.points} pt</div>
                      <div className="row-title">Add {sw.add_name || `Node ${sw.add_node_id}`}</div>
                    </div>
                    <div className="row-metric">
                      <div className="row-delta">{d.primary}</div>
                      {d.secondary && <div className="row-delta-sub">{d.secondary}</div>}
                      <div className="row-price">Net gain</div>
                    </div>
                  </div>
                  <div className="row-sub">
                    Drop <span style={{ color: "#fca5a5" }}>{dropNames || "—"}</span>
                  </div>
                </button>
              );
            })}
          </div>
        </>
      ) : (
        <div className="glass-list" style={{ marginBottom: 8 }}>
          <div className="glass-row" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <span style={{ fontSize: 12, color: "#6ee7b7", fontWeight: 600 }}>
              0 Point-Neutral Swaps — Route Optimal ✓
            </span>
            <span style={{ fontSize: 10.5, color: "var(--text-tertiary)" }}>
              No free respec wins found
            </span>
          </div>
        </div>
      )}

      <div className="section-header">
        <span>Next Level Upgrades (+1–3 pts)</span>
        <span className="section-header-accent" title="Requires extra skill points from leveling up">{data.passive_additions.length} · Extra pts</span>
      </div>
      <div className="glass-list">
        {data.passive_additions.slice(0, 14).map((node) => {
          const pts = node.points_needed ?? node.hops ?? 1;
          const d = formatPoBDelta(node, `+${Math.round(node.score)}`);
          return (
            <button
              key={node.node_id}
              type="button"
              className={`glass-row clickable${focusedNodeId === node.node_id ? " active" : ""}`}
              onClick={() => onFocusNode(node.node_id)}
            >
              <div className="row-top">
                <div>
                  <div className="row-kicker emerald">
                    {node.kind} · +{pts} pt
                  </div>
                  <div className="row-title">{node.name || `Node ${node.node_id}`}</div>
                </div>
                <div className="row-metric">
                  <div className="row-delta">{d.primary}</div>
                  {d.secondary && <div className="row-delta-sub">{d.secondary}</div>}
                  <div className="row-price">{node.pob_verified ? `${pts} pt` : `${node.score_per_point.toFixed(1)}/pt`}</div>
                </div>
              </div>
              {node.stats.length > 0 && (
                <div className="row-sub">{node.stats.slice(0, 2).join(" · ")}</div>
              )}
            </button>
          );
        })}
      </div>

      {data.passive_removals.length > 0 && (
        <>
          <div className="section-header">
            <span>Lowest-Value Allocated Nodes</span>
            <span title="Safe to refund without disconnecting your passive tree">{data.passive_removals.length} · Leaf-safe</span>
          </div>
          <div className="glass-list">
            {data.passive_removals.slice(0, 8).map((node) => (
              <button
                key={node.node_id}
                type="button"
                className={`glass-row clickable${focusedNodeId === node.node_id ? " active" : ""}`}
                onClick={() => onFocusNode(node.node_id)}
              >
                <div className="row-top">
                  <div>
                    <div className="row-kicker coral">Drop Candidate</div>
                    <div className="row-title">{node.name || `Node ${node.node_id}`}</div>
                  </div>
                  <div className="row-metric">
                    <div className="row-delta coral">{Math.round(node.score)}</div>
                    <div className="row-price">Score</div>
                  </div>
                </div>
                {node.stats.length > 0 && (
                  <div className="row-sub">{node.stats.slice(0, 2).join(" · ")}</div>
                )}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
