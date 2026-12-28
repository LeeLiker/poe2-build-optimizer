import { useEffect, useState } from "react";
import { BookmarkPlus, Check, Eye, EyeOff, GitCompare, Loader2, Trash2, X } from "lucide-react";
import { compareBuildsApi } from "../api/client";
import type { AnalyzeResponse, BuildDiffResponse, SavedSnapshot } from "../types/optimizer";
import { formatCompactNumber } from "../utils/pobFormat";

export interface BuildDiffDrawerProps {
  open: boolean;
  onClose: () => void;
  currentBuildInput: string;
  currentData: AnalyzeResponse | null;
  diffResult: BuildDiffResponse | null;
  onDiffResult: (res: BuildDiffResponse | null) => void;
  showTreeOverlay: boolean;
  onToggleTreeOverlay: () => void;
  onFocusNode: (nodeId: number) => void;
}

const STORAGE_KEY = "poe2_build_snapshots_v1";
const MAX_SNAPSHOTS = 12;

function loadSnapshots(): SavedSnapshot[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveSnapshots(snapshots: SavedSnapshot[]) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(snapshots));
  } catch {
    // silently fail
  }
}

function deltaColor(value: number): string {
  if (value > 0) return "#34d399";
  if (value < 0) return "#f87171";
  return "#9ca3af";
}

function signedPercent(a: number, b: number): string {
  if (a === 0 && b === 0) return "0%";
  if (a === 0) return "+∞";
  const pct = ((b - a) / Math.abs(a)) * 100;
  const sign = pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(1)}%`;
}

function signedDelta(a: number, b: number): string {
  const d = b - a;
  if (d === 0) return "0";
  const sign = d > 0 ? "+" : "";
  return `${sign}${formatCompactNumber(d)}`;
}

export function BuildDiffDrawer({
  open,
  onClose,
  currentBuildInput,
  currentData,
  diffResult,
  onDiffResult,
  showTreeOverlay,
  onToggleTreeOverlay,
  onFocusNode,
}: BuildDiffDrawerProps) {
  const [snapshots, setSnapshots] = useState<SavedSnapshot[]>([]);
  const [buildBInput, setBuildBInput] = useState("");
  const [labelInput, setLabelInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showUnchangedGear, setShowUnchangedGear] = useState(false);

  useEffect(() => {
    setSnapshots(loadSnapshots());
  }, []);

  useEffect(() => {
    if (!open) {
      setError(null);
      setLoading(false);
    }
  }, [open]);

  if (!open) return null;

  const handleSaveSnapshot = () => {
    if (!currentData) return;
    const snap: SavedSnapshot = {
      id: String(Date.now()),
      label:
        labelInput.trim() ||
        `${currentData.build.ascendancy || currentData.build.class_name} Lv${currentData.build.level}`,
      created_at: Date.now(),
      build_input: currentBuildInput,
      class_name: currentData.build.class_name,
      ascendancy: currentData.build.ascendancy,
      level: currentData.build.level,
      main_skill: currentData.build.main_skill,
      dps: currentData.pob_baseline?.dps ?? 0,
      ehp: currentData.pob_baseline?.ehp ?? 0,
      es: currentData.pob_baseline?.es ?? 0,
    };
    const updated = [snap, ...snapshots].slice(0, MAX_SNAPSHOTS);
    setSnapshots(updated);
    saveSnapshots(updated);
    setLabelInput("");
  };

  const handleDeleteSnapshot = (id: string) => {
    const updated = snapshots.filter((s) => s.id !== id);
    setSnapshots(updated);
    saveSnapshots(updated);
  };

  const handleCompare = async (target: string) => {
    if (!target.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await compareBuildsApi({
        build_a_input: currentBuildInput,
        build_b_input: target,
        use_pob_engine: true,
      });
      onDiffResult(res);
    } catch (e: any) {
      setError(e?.message || "Comparison failed. Check your inputs.");
    } finally {
      setLoading(false);
    }
  };

  const handleLoadSnapshot = (snap: SavedSnapshot) => {
    setBuildBInput(snap.build_input);
    handleCompare(snap.build_input);
  };

  const dr = diffResult;

  return (
    <div className="diff-drawer glass-sheet" role="dialog" aria-label="Build Diff Drawer">
      {/* Header */}
      <div className="diff-header">
        <div className="diff-title-row">
          <div style={{ minWidth: 0 }}>
            <h2 className="diff-title" style={{ display: "flex", alignItems: "center", gap: 8, margin: 0 }}>
              <GitCompare size={17} />
              Build Diff &amp; Snapshots
            </h2>
            <div className="diff-subtitle">Compare live PoB2 builds or saved snapshots</div>
          </div>
          <button className="diff-close-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>
      </div>

      {/* Body */}
      <div className="diff-body">
        {/* Error Banner */}
        {error && (
          <div className="error-banner" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
            <span>{error}</span>
            <button className="diff-btn-ghost" onClick={() => setError(null)} aria-label="Dismiss error">
              <X size={14} />
            </button>
          </div>
        )}

        {/* Build B Input Section */}
        <div className="diff-section">
          <h3 className="diff-section-title">Compare Against (Build B)</h3>
          <textarea
            className="diff-textarea"
            placeholder="Paste pobb.in URL, PoB2 export code, or raw XML..."
            value={buildBInput}
            onChange={(e) => setBuildBInput(e.target.value)}
            rows={3}
          />
          <div className="diff-input-row" style={{ marginTop: 8 }}>
            <button
              className="diff-btn-primary"
              disabled={loading || !currentBuildInput.trim() || !buildBInput.trim()}
              onClick={() => void handleCompare(buildBInput)}
              style={{ width: "100%", justifyContent: "center" }}
            >
              {loading ? <Loader2 size={15} className="spin" /> : <GitCompare size={15} />}
              <span>{loading ? "Comparing..." : "Compare Builds"}</span>
            </button>
          </div>
        </div>

        {/* Saved Snapshots */}
        <div className="diff-section">
          <h3 className="diff-section-title">Saved Snapshots</h3>
          <div className="diff-input-row" style={{ marginBottom: 8 }}>
            <input
              className="diff-input"
              placeholder="Snapshot label (optional)"
              value={labelInput}
              onChange={(e) => setLabelInput(e.target.value)}
            />
            <button
              className="diff-btn-ghost"
              disabled={!currentData}
              onClick={handleSaveSnapshot}
              title="Save current build as snapshot"
            >
              <BookmarkPlus size={14} />
              <span>Save</span>
            </button>
          </div>
          {snapshots.length === 0 && (
            <p className="diff-empty">No saved snapshots yet. Analyze a build and save it above.</p>
          )}
          <div className="diff-snap-list">
            {snapshots.map((snap) => (
              <div key={snap.id} className="diff-snap-row">
                <div className="diff-snap-meta">
                  <span className="diff-snap-name">{snap.label}</span>
                  <span className="diff-snap-sub">
                    {snap.ascendancy || snap.class_name} Lv{snap.level}
                    {snap.main_skill ? ` · ${snap.main_skill}` : ""}
                  </span>
                  <span className="diff-snap-sub">
                    DPS {formatCompactNumber(snap.dps)} · EHP {formatCompactNumber(snap.ehp)} · ES{" "}
                    {formatCompactNumber(snap.es)}
                  </span>
                </div>
                <div className="diff-snap-actions">
                  <button
                    className="diff-btn-ghost"
                    onClick={() => handleLoadSnapshot(snap)}
                    title="Load & Compare"
                  >
                    Load
                  </button>
                  <button
                    className="diff-btn-ghost"
                    onClick={() => handleDeleteSnapshot(snap.id)}
                    title="Delete snapshot"
                    aria-label="Delete snapshot"
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Diff Results */}
        {dr && (
          <>
            {/* Results Header */}
            <div className="diff-section">
              <div className="diff-title-row" style={{ marginBottom: 8 }}>
                <div style={{ minWidth: 0 }}>
                  <div className="diff-snap-name">
                    {dr.build_a_meta.ascendancy || dr.build_a_meta.class_name} Lv{dr.build_a_meta.level} →{" "}
                    {dr.build_b_meta.ascendancy || dr.build_b_meta.class_name} Lv{dr.build_b_meta.level}
                  </div>
                  <div className="diff-subtitle">
                    {dr.build_a_meta.allocated_count} → {dr.build_b_meta.allocated_count} passives
                  </div>
                </div>
                {dr.pob_verified && (
                  <span className="diff-badge-verified">
                    <Check size={11} /> PoB2 Verified
                  </span>
                )}
              </div>
              <button
                className={`diff-overlay-btn${showTreeOverlay ? " active" : ""}`}
                onClick={onToggleTreeOverlay}
                style={{ width: "100%", justifyContent: "center" }}
              >
                {showTreeOverlay ? <EyeOff size={14} /> : <Eye size={14} />}
                <span>{showTreeOverlay ? "Hide Tree Diff" : "Show Diff on Tree"}</span>
              </button>
            </div>

            {/* Hero Delta KPI Strip */}
            <div className="diff-section">
              <div className="diff-kpi-grid">
                {(["dps", "ehp", "es"] as const).map((key) => {
                  const st = dr.stats_diff?.[key] ?? { a: 0, b: 0, delta: 0, pct: 0 };
                  const cls = st.delta > 0 ? "diff-pos" : st.delta < 0 ? "diff-neg" : "diff-neu";
                  return (
                    <div key={key} className="diff-kpi">
                      <span className="diff-kpi-label">{key.toUpperCase()}</span>
                      <span className={`diff-kpi-val ${cls}`} style={{ color: deltaColor(st.delta) }}>
                        {signedPercent(st.a, st.b)}
                      </span>
                      <span className="diff-kpi-sub">{signedDelta(st.a, st.b)}</span>
                    </div>
                  );
                })}
              </div>

              {/* Resistance & Attribute Delta Pills */}
              {(() => {
                const pairs: Array<[string, string]> = [
                  ["Fire", "fire_res"],
                  ["Cold", "cold_res"],
                  ["Light", "lightning_res"],
                  ["Chaos", "chaos_res"],
                  ["Str", "str"],
                  ["Dex", "dex"],
                  ["Int", "int"],
                  ["Spirit", "spirit"],
                ];
                const nonZero = pairs
                  .map(([label, key]) => ({ label, delta: dr.stats_diff?.[key]?.delta ?? 0 }))
                  .filter((p) => p.delta !== 0);
                if (nonZero.length === 0) return null;
                return (
                  <div className="diff-pill-row" style={{ marginTop: 10 }}>
                    {nonZero.map((p) => (
                      <span key={p.label} className={`diff-chip ${p.delta > 0 ? "emerald" : "coral"}`}>
                        {p.label} {p.delta > 0 ? "+" : ""}
                        {p.delta}
                      </span>
                    ))}
                  </div>
                );
              })()}
            </div>

            {/* Tree Diff Summary & Clickable Notables */}
            <div className="diff-section">
              <h3 className="diff-section-title">Passive Tree Diff</h3>
              <div className="diff-pill-row">
                <span className="diff-chip gold">Shared ({dr.tree_diff.shared_nodes.length})</span>
                <span className="diff-chip emerald">Gained ({dr.tree_diff.only_b_nodes.length})</span>
                <span className="diff-chip coral">Removed ({dr.tree_diff.only_a_nodes.length})</span>
              </div>

              {(dr.tree_diff.only_b_notables.length > 0 || dr.tree_diff.only_a_notables.length > 0) && (
                <div className="diff-node-list" style={{ marginTop: 10 }}>
                  {dr.tree_diff.only_b_notables.map((n) => (
                    <button
                      key={`b-${n.id}`}
                      className="diff-node-btn add"
                      onClick={() => onFocusNode(n.id)}
                    >
                      + {n.name}
                    </button>
                  ))}
                  {dr.tree_diff.only_a_notables.map((n) => (
                    <button
                      key={`a-${n.id}`}
                      className="diff-node-btn drop"
                      onClick={() => onFocusNode(n.id)}
                    >
                      − {n.name}
                    </button>
                  ))}
                </div>
              )}
            </div>

            {/* Skill Diff */}
            {dr.skill_diff && (
              <div className="diff-section">
                <h3 className="diff-section-title">Skill &amp; Support Diff</h3>
                {dr.skill_diff.main_skill_changed ? (
                  <div className="diff-mod-line" style={{ marginBottom: 6 }}>
                    Main: {dr.skill_diff.main_skill_a || "None"} → {dr.skill_diff.main_skill_b || "None"}
                  </div>
                ) : (
                  <div className="diff-subtitle" style={{ marginBottom: 6 }}>
                    Main Skill unchanged: {dr.skill_diff.main_skill_a || "None"}
                  </div>
                )}
                {(dr.skill_diff.supports_added.length > 0 || dr.skill_diff.supports_removed.length > 0) && (
                  <div className="diff-pill-row">
                    {dr.skill_diff.supports_added.map((s, i) => (
                      <span key={`as-${i}`} className="diff-chip emerald">+ {s}</span>
                    ))}
                    {dr.skill_diff.supports_removed.map((s, i) => (
                      <span key={`rs-${i}`} className="diff-chip coral">− {s}</span>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Gear Diff */}
            {dr.gear_diff && dr.gear_diff.length > 0 && (
              <div className="diff-section">
                <div className="diff-gear-head" style={{ marginBottom: 8 }}>
                  <h3 className="diff-section-title" style={{ margin: 0 }}>Gear Diff</h3>
                  <button
                    className="diff-btn-ghost"
                    onClick={() => setShowUnchangedGear((v) => !v)}
                  >
                    {showUnchangedGear ? "Hide unchanged" : "Show unchanged"}
                  </button>
                </div>
                <div className="diff-gear-list">
                  {dr.gear_diff
                    .filter((slot) => showUnchangedGear || slot.status !== "unchanged")
                    .map((slot, idx) => {
                      const addedMods = slot.added_mods ?? [];
                      const removedMods = slot.removed_mods ?? [];
                      return (
                        <div key={`${slot.slot}-${idx}`} className="diff-gear-card">
                          <div className="diff-gear-head">
                            <span className="diff-snap-name">{slot.slot}</span>
                            <span className="diff-status-badge">{slot.status}</span>
                          </div>
                          {slot.item_a && slot.item_b && (
                            <div className="diff-mod-line">
                              {slot.item_a.name} → {slot.item_b.name}
                            </div>
                          )}
                          {!slot.item_a && slot.item_b && (
                            <div className="diff-mod-line diff-pos">+ {slot.item_b.name}</div>
                          )}
                          {slot.item_a && !slot.item_b && (
                            <div className="diff-mod-line diff-neg">− {slot.item_a.name}</div>
                          )}
                          {(addedMods.length > 0 || removedMods.length > 0) && (
                            <div className="diff-pill-row" style={{ marginTop: 6 }}>
                              {addedMods.slice(0, 6).map((m, mi) => (
                                <span key={`am-${mi}`} className="diff-chip emerald">+ {m}</span>
                              ))}
                              {removedMods.slice(0, 6).map((m, mi) => (
                                <span key={`rm-${mi}`} className="diff-chip coral">− {m}</span>
                              ))}
                            </div>
                          )}
                        </div>
                      );
                    })}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export default BuildDiffDrawer;
