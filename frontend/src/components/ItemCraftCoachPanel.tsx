import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ClipboardPaste,
  Dices,
  ExternalLink,
  GitMerge,
  Info,
  Loader2,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Target,
  Undo2,
  Wrench,
  XCircle,
} from "lucide-react";
import { GameIcon } from "./GameIcon";
import { poe2dbUrl } from "../utils/poe2db";
import { loadString, saveString, STORAGE_KEYS } from "../utils/storage";
import {
  analyzeItemCraftCoach,
  createCustomCraft,
  evaluateRecombinator,
  fetchCraftCoachSamples,
  fetchLiveStatus,
  simulateCraftCoach,
} from "../api/studioClient";
import type {
  CraftCoachMode,
  CraftCoachSample,
  CraftCoachStep,
  CraftGoal,
  CraftRecombineResponse,
  CraftSimulateResponse,
  ItemCraftCoachResponse,
} from "../types/studio";

export interface ItemCraftCoachPanelProps {
  onNavigateTab?: (tab: "crafts" | "atlas") => void;
  requestedSampleId?: string | null;
  onSampleConsumed?: () => void;
  requestedItemText?: string | null;
  onItemTextConsumed?: () => void;
}

type DetailTab = "plan" | "sim" | "odds" | "target";

function fmtEx(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return n.toFixed(0);
}

function fmtDiv(n: number): string {
  if (n >= 100) return `${(n / 1000).toFixed(1)}k`;
  return n.toFixed(2);
}

const PHASE_TONE: Record<string, string> = {
  NOW: "emerald",
  NEXT: "sky",
  FIX: "amber",
  FINISH: "coral",
  STOP: "coral",
};

const GOAL_PILLS: { value: CraftGoal; label: string; desc: string }[] = [
  { value: "quick_upgrade", label: "Quick Upgrade", desc: "Cheap orbs only — skip expensive Omens" },
  { value: "endgame_bis", label: "Endgame BiS", desc: "Full Omen & Whittling optimization" },
  { value: "profit_flip", label: "Profit Flip", desc: "Strict margin guard — warns if EV is too tight" },
];

const ARCHETYPE_PILLS: { value: string; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "spell_es", label: "Spell / ES" },
  { value: "attack_bow", label: "Attack / Bow" },
  { value: "melee_life", label: "Melee / Life" },
  { value: "minion", label: "Minion" },
];

const SIM_ACTIONS: { key: string; label: string; title: string }[] = [
  { key: "exalt", label: "Exalt", title: "Add random legal Prefix or Suffix" },
  { key: "sinistral_exalt", label: "Sinistral Exalt", title: "Force random legal Prefix (left side)" },
  { key: "dextral_exalt", label: "Dextral Exalt", title: "Force random legal Suffix (right side)" },
  { key: "whittling", label: "Whittling", title: "Reroll lowest-ilvl unfractured mod" },
  { key: "fracture", label: "Fracture", title: "Fracture 1 random mod (4+ mod Rare)" },
  { key: "annul", label: "Annul", title: "Remove 1 random unfractured mod" },
  { key: "vaal", label: "Vaal", title: "Corrupt item permanently" },
];

function StepCard({ step }: { step: CraftCoachStep }) {
  const phase = step.phase.toUpperCase();
  const tone = PHASE_TONE[phase] ?? "sky";
  return (
    <div className="coach-step-card">
      <div className="coach-step-header">
        <span className="coach-step-num">STEP {step.step_num}</span>
        <span className={`coach-phase-badge coach-phase-${tone}`}>{phase}</span>
      </div>
      <h4 className="coach-step-title">{step.action_title}</h4>
      {step.currencies.length > 0 && (
        <div className="coach-currency-chips">
          {step.currencies.map((c, i) => (
            <span key={i} className="coach-currency-chip">
              <GameIcon src={c.icon ?? undefined} alt={c.name} size="xs" frame="none" />
              {c.qty}× {c.name} ({fmtEx(c.total_ex)} ex)
            </span>
          ))}
        </div>
      )}
      <p className="coach-step-instruction">{step.instruction}</p>
      {step.stop_rule && (
        <div className="coach-stop-rule">
          <AlertTriangle size={13} />
          <strong>Stop if:</strong> {step.stop_rule}
        </div>
      )}
    </div>
  );
}

const LEVEL_PRESETS: { value: number | "live"; label: string }[] = [
  { value: "live", label: "Live" },
  { value: 20, label: "Lv 20" },
  { value: 50, label: "Lv 50" },
  { value: 80, label: "Lv 80" },
];

const ENDGAME_GOAL_PILLS = GOAL_PILLS.filter((gp) => gp.value !== "quick_upgrade");

export function ItemCraftCoachPanel({
  onNavigateTab,
  requestedSampleId,
  onSampleConsumed,
  requestedItemText,
  onItemTextConsumed,
}: ItemCraftCoachPanelProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const [mode, setMode] = useState<"character_leveling" | "endgame_trading" | "recombine">("endgame_trading");
  const [levelPreset, setLevelPreset] = useState<number | "live">("live");
  const [liveCharInfo, setLiveCharInfo] = useState<{
    name: string;
    level: number;
    area_level: number;
    act_label: string;
  } | null>(null);
  const [detailTab, setDetailTab] = useState<DetailTab>("plan");
  const [craftGoal, setCraftGoal] = useState<CraftGoal>(() => {
    const saved = loadString(STORAGE_KEYS.craftGoal, "endgame_bis");
    return saved === "quick_upgrade" || saved === "endgame_bis" || saved === "profit_flip"
      ? saved
      : "endgame_bis";
  });
  const [editorOpen, setEditorOpen] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);

  const [samples, setSamples] = useState<CraftCoachSample[]>([]);
  const [itemText, setItemText] = useState("");
  const [prevItemText, setPrevItemText] = useState<string | null>(null);
  const [lastAnalyzedSlot, setLastAnalyzedSlot] = useState<string | null>(null);
  const [undoStack, setUndoStack] = useState<string[]>([]);
  const [archetype, setArchetype] = useState("auto");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<ItemCraftCoachResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeSampleId, setActiveSampleId] = useState<string | null>(null);

  const [simLoading, setSimLoading] = useState<string | null>(null);
  const [simResult, setSimResult] = useState<CraftSimulateResponse | null>(null);
  const [simError, setSimError] = useState<string | null>(null);

  const [leftText, setLeftText] = useState("");
  const [rightText, setRightText] = useState("");
  const [recombLoading, setRecombLoading] = useState(false);
  const [recombResult, setRecombResult] = useState<CraftRecombineResponse | null>(null);
  const [recombError, setRecombError] = useState<string | null>(null);
  const externalRequestRef = useRef(Boolean(requestedItemText?.trim() || requestedSampleId));

  async function runAnalysis(
    text: string,
    trackDiff = true,
    overridePrev?: string | null,
    goalOverride?: CraftGoal,
    archOverride?: string,
    modeOverride?: CraftCoachMode,
    levelOverride?: number | "live"
  ) {
    if (!text.trim()) return;
    setLoading(true);
    setError(null);
    const prevToSend = overridePrev !== undefined ? overridePrev : trackDiff ? prevItemText : null;
    const activeMode: CraftCoachMode =
      modeOverride ?? (mode === "character_leveling" ? "character_leveling" : "endgame_trading");
    const chosenLvl = levelOverride ?? levelPreset;
    const effLvl =
      typeof chosenLvl === "number"
        ? chosenLvl
        : liveCharInfo?.level || liveCharInfo?.area_level || null;
    const isCharLow = activeMode === "character_leveling" && (effLvl ?? 80) < 65;
    try {
      const res = await analyzeItemCraftCoach({
        item_text: text,
        archetype: archOverride ?? archetype,
        budget_tier: activeMode === "character_leveling" ? (isCharLow ? "budget" : "mid") : "endgame",
        craft_goal: isCharLow ? "quick_upgrade" : (goalOverride ?? craftGoal),
        coach_mode: activeMode,
        character_level: activeMode === "character_leveling" ? effLvl : undefined,
        context_mode: activeMode === "character_leveling" ? (isCharLow ? "leveling" : "endgame_map") : "endgame_map",
        previous_item_text: prevToSend || undefined,
      });
      setResult(res);
      setLastAnalyzedSlot(res.parsed.slot);
      setPrevItemText(trackDiff ? text : null);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Analysis failed");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const ls = await fetchLiveStatus();
        if (!cancelled && ls) {
          setLiveCharInfo({
            name: ls.character_name || "",
            level: ls.level || 0,
            area_level: ls.area_level || 0,
            act_label: ls.act_label || "",
          });
        }
      } catch {
        /* silent read-only fallback */
      }
      try {
        const data = await fetchCraftCoachSamples();
        const fetched = Array.isArray(data) ? data : data.items;
        if (cancelled) return;
        setSamples(fetched);
        if (!externalRequestRef.current) {
          const preset = fetched.find((s) => s.id === "rare_4mod_es_chest") ?? fetched[0];
          if (preset) {
            setItemText(preset.item_text);
            setActiveSampleId(preset.id);
            runAnalysis(preset.item_text, false, null, craftGoal);
          }
        }
        setLeftText(
          "Item Class: Wands\nRarity: Rare\nStorm Bite\nDueling Wand\n--------\nItem Level: 82\n--------\n+78% increased Spell Damage\n+19% increased Cast Speed\n"
        );
        setRightText(
          "Item Class: Wands\nRarity: Rare\nDoom Spire\nDueling Wand\n--------\nItem Level: 82\n--------\n+3 to Level of all Spell Skills\n+34% to Lightning Resistance\n"
        );
      } catch {
        /* silent */
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!requestedSampleId || samples.length === 0) return;
    externalRequestRef.current = true;
    const found = samples.find((s) => s.id === requestedSampleId);
    if (found) {
      setMode("endgame_trading");
      setItemText(found.item_text);
      setActiveSampleId(found.id);
      setEditorOpen(false);
      runAnalysis(found.item_text, false, null);
    }
    onSampleConsumed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestedSampleId, samples]);

  useEffect(() => {
    if (!requestedItemText || !requestedItemText.trim()) return;
    externalRequestRef.current = true;
    setMode("endgame_trading");
    setItemText(requestedItemText);
    setActiveSampleId("");
    setEditorOpen(false);
    setSimResult(null);
    setSimError(null);
    runAnalysis(requestedItemText, false, null);
    onItemTextConsumed?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestedItemText]);

  function openPasteEditor() {
    setEditorOpen(true);
    setTimeout(() => textareaRef.current?.focus(), 60);
  }

  function handleGoalChange(nextGoal: CraftGoal) {
    setCraftGoal(nextGoal);
    saveString(STORAGE_KEYS.craftGoal, nextGoal);
    setSimResult(null);
    if (itemText.trim()) {
      runAnalysis(itemText, false, null, nextGoal);
    }
  }

  function handleArchetypeChange(nextArch: string) {
    setArchetype(nextArch);
    if (itemText.trim()) {
      runAnalysis(itemText, false, null, craftGoal, nextArch);
    }
  }

  function handleSampleClick(sample: CraftCoachSample) {
    setItemText(sample.item_text);
    setActiveSampleId(sample.id);
    setSimResult(null);
    setSimError(null);
    setUndoStack([]);
    setEditorOpen(false);
    setDetailTab("plan");
    runAnalysis(sample.item_text, false, null);
  }

  function handleAnalyze() {
    const keepDiff =
      result != null && lastAnalyzedSlot != null && itemText.trim() !== (prevItemText ?? "").trim();
    setEditorOpen(false);
    runAnalysis(itemText, keepDiff, keepDiff ? prevItemText : null);
  }

  function handleResetSession() {
    setPrevItemText(null);
    setSimResult(null);
    setUndoStack([]);
    if (itemText.trim()) {
      runAnalysis(itemText, false, null);
    }
  }

  async function handleSimulate(action: string) {
    if (!itemText.trim()) return;
    setSimLoading(action);
    setSimError(null);
    try {
      const res = await simulateCraftCoach({
        item_text: itemText,
        action,
        archetype,
        trials: 100,
      });
      setSimResult(res);
    } catch (e: unknown) {
      setSimError(e instanceof Error ? e.message : "Simulation failed");
    } finally {
      setSimLoading(null);
    }
  }

  function handleApplySimRoll() {
    if (!simResult?.new_item_text) return;
    const oldText = itemText;
    setUndoStack((prev) => [...prev, oldText]);
    setItemText(simResult.new_item_text);
    setSimResult(null);
    runAnalysis(simResult.new_item_text, true, oldText);
  }

  function handleUndoRoll() {
    if (undoStack.length === 0) return;
    const restored = undoStack[undoStack.length - 1];
    setUndoStack((prev) => prev.slice(0, -1));
    setItemText(restored);
    setSimResult(null);
    runAnalysis(restored, false, null);
  }

  async function handleSaveToScanner() {
    if (!result) return;
    try {
      await createCustomCraft({
        name: `Coach: ${result.parsed.name || result.parsed.base_type}`,
        category: "Custom",
        inputs: [{ name: "Craft Materials (Exalt equiv.)", qty: 1, price_ex: Math.max(1, result.estimated_craft_cost_ex) }],
        outcomes: [{ name: `Finished ${result.parsed.base_type}`, prob: 1.0, value_ex: Math.max(1, result.estimated_finished_value_ex) }],
        cycle_sec: 45,
        notes: result.summary_reason,
      });
      setSavedNotice(true);
      setTimeout(() => setSavedNotice(false), 3000);
    } catch {
      /* silent */
    }
  }

  async function handleRecombine() {
    if (!leftText.trim() || !rightText.trim()) return;
    setRecombLoading(true);
    setRecombError(null);
    try {
      const res = await evaluateRecombinator({ left_item_text: leftText, right_item_text: rightText, archetype });
      setRecombResult(res);
    } catch (e: unknown) {
      setRecombError(e instanceof Error ? e.message : "Recombinator analysis failed");
    } finally {
      setRecombLoading(false);
    }
  }

  function handleModeSwitch(nextMode: "character_leveling" | "endgame_trading" | "recombine") {
    setMode(nextMode);
    if (nextMode !== "recombine" && itemText.trim()) {
      runAnalysis(itemText, false, null, craftGoal, archetype, nextMode);
    }
  }

  function handleLevelPresetChange(nextLvl: number | "live") {
    setLevelPreset(nextLvl);
    if (itemText.trim()) {
      runAnalysis(itemText, false, null, craftGoal, archetype, "character_leveling", nextLvl);
    }
  }

  const guided = result?.guided;
  const nextMove = guided?.next_move;
  const cvb = guided?.craft_vs_buy;

  return (
    <div className="coach-panel">
      {/* ─── Streamlined Top Bar ─────────────────────────────────── */}
      <div className="coach-topbar glass-card">
        <div className="coach-topbar-row">
          <div className="coach-mode-strip">
            <button
              type="button"
              className={`coach-mode-btn ${mode === "character_leveling" ? "active" : ""}`}
              onClick={() => handleModeSwitch("character_leveling")}
            >
              <Target size={13} /> Character &amp; Level
            </button>
            <button
              type="button"
              className={`coach-mode-btn ${mode === "endgame_trading" ? "active" : ""}`}
              onClick={() => handleModeSwitch("endgame_trading")}
            >
              <Wrench size={13} /> Endgame Trading
            </button>
            <button
              type="button"
              className={`coach-mode-btn ${mode === "recombine" ? "active" : ""}`}
              onClick={() => handleModeSwitch("recombine")}
            >
              <GitMerge size={13} /> Recombinator
            </button>
          </div>

          {mode !== "recombine" && (
            <>
              {mode === "character_leveling" ? (
                <div className="coach-level-strip" title="Check item usability & safe budget for character level">
                  <span className="coach-goal-lbl">Level:</span>
                  {LEVEL_PRESETS.map((lp) => {
                    const liveSuffix =
                      lp.value === "live" && liveCharInfo
                        ? ` (${liveCharInfo.level || liveCharInfo.area_level || "?"})`
                        : "";
                    return (
                      <button
                        key={String(lp.value)}
                        type="button"
                        className={`coach-goal-pill ${levelPreset === lp.value ? "active" : ""}`}
                        onClick={() => handleLevelPresetChange(lp.value)}
                      >
                        {lp.label}{liveSuffix}
                      </button>
                    );
                  })}
                </div>
              ) : (
                <div className="coach-goal-strip" title="Adapt endgame trading advice to your goal">
                  <span className="coach-goal-lbl">Goal:</span>
                  {ENDGAME_GOAL_PILLS.map((gp) => (
                    <button
                      key={gp.value}
                      type="button"
                      title={gp.desc}
                      className={`coach-goal-pill ${craftGoal === gp.value ? "active" : ""}`}
                      onClick={() => handleGoalChange(gp.value)}
                    >
                      {gp.label}
                    </button>
                  ))}
                </div>
              )}
              <button type="button" className="coach-paste-cta" onClick={openPasteEditor}>
                <ClipboardPaste size={13} /> Paste New / Updated Item
              </button>
            </>
          )}
        </div>

        {mode !== "recombine" && samples.length > 0 && (
          <div className="coach-samples-row">
            <span className="coach-goal-lbl">Examples:</span>
            {samples.map((s) => (
              <button
                key={s.id}
                type="button"
                className={`coach-pill ${activeSampleId === s.id ? "active" : ""}`}
                onClick={() => handleSampleClick(s)}
              >
                {s.label}
              </button>
            ))}
            <button type="button" className="coach-edit-toggle" onClick={() => setEditorOpen((v) => !v)}>
              {editorOpen ? "Hide Raw Text ▴" : "Edit Raw Text ▾"}
            </button>
          </div>
        )}

        {mode !== "recombine" && editorOpen && (
          <div className="coach-collapsible-editor">
            <textarea
              ref={textareaRef}
              className="coach-textarea"
              rows={7}
              placeholder="Ctrl+V paste a PoE 2 Ctrl+C item here…"
              value={itemText}
              onChange={(e) => {
                setItemText(e.target.value);
                setActiveSampleId(null);
              }}
            />
            <div className="coach-controls-row">
              <div className="coach-archetype-pills">
                {ARCHETYPE_PILLS.map((p) => (
                  <button
                    key={p.value}
                    type="button"
                    className={`coach-pill ${archetype === p.value ? "active" : ""}`}
                    onClick={() => handleArchetypeChange(p.value)}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className="coach-analyze-btn"
                onClick={handleAnalyze}
                disabled={loading || !itemText.trim()}
              >
                {loading ? <Loader2 size={14} className="spin" /> : <Sparkles size={14} />}
                Analyze Item
              </button>
            </div>
          </div>
        )}

        {error && (
          <div className="coach-error">
            <XCircle size={15} /> {error}
          </div>
        )}
      </div>

      {/* ─── Recombinator Mode ───────────────────────────────────── */}
      {mode === "recombine" ? (
        <div className="coach-recomb-wrap">
          <div className="coach-input-card glass-card">
            <div className="coach-recomb-header">
              <h3 className="coach-section-title">
                <GitMerge size={18} /> PoE 2 Recombinator Evaluator
              </h3>
              <button
                type="button"
                className="coach-pill"
                onClick={() => {
                  setLeftText("Item Class: Boots\nRarity: Rare\nWind Runner\nSandals\n--------\nItem Level: 82\n--------\n35% increased Movement Speed\n+14 to Light Radius\n");
                  setRightText("Item Class: Boots\nRarity: Rare\nFrost Step\nSandals\n--------\nItem Level: 82\n--------\n+92 to maximum Energy Shield\n+39% to Fire Resistance\n");
                }}
              >
                Load Boots Example
              </button>
            </div>
            <div className="coach-recomb-grid">
              <div>
                <div className="coach-recomb-label">Left Base (Ctrl+C)</div>
                <textarea className="coach-textarea" rows={7} value={leftText} onChange={(e) => setLeftText(e.target.value)} />
              </div>
              <div>
                <div className="coach-recomb-label">Right Base (Ctrl+C)</div>
                <textarea className="coach-textarea" rows={7} value={rightText} onChange={(e) => setRightText(e.target.value)} />
              </div>
            </div>
            <div className="coach-controls-row">
              <button type="button" className="coach-analyze-btn" onClick={handleRecombine} disabled={recombLoading}>
                {recombLoading ? <Loader2 size={15} className="spin" /> : <GitMerge size={15} />}
                Evaluate Recombinator
              </button>
            </div>
            {recombError && <div className="coach-error">{recombError}</div>}
          </div>

          {recombResult && (
            <div className={`coach-verdict-card ${recombResult.compatible && recombResult.verdict === "RECOMBINE" ? "coach-tone-emerald" : recombResult.compatible ? "coach-tone-amber" : "coach-tone-coral"}`}>
              <div className="coach-verdict-header">
                <span className="coach-verdict-badge">{recombResult.verdict}</span>
                <span className="coach-verdict-meta">
                  {recombResult.slot} · Survival Est. {recombResult.success_chance_pct.toFixed(1)}%
                  {recombResult.expected_attempts ? ` · Avg ${recombResult.expected_attempts} attempts` : ""}
                </span>
              </div>
              <p className="coach-summary-reason">{recombResult.reason}</p>
              <div className="coach-recomb-targets">
                {recombResult.combined_targets.map((t, i) => (
                  <span key={i} className="coach-missing-pill">
                    [{t.source}] {t.text} ({t.tier_label}, ilvl {t.ilvl_req})
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      ) : loading && !result ? (
        <div className="studio-loading">
          <Loader2 size={24} className="studio-spin" />
        </div>
      ) : result ? (
        <div className="coach-results">
          {/* Live Session Step Diff Banner */}
          {result.step_diff && (
            <div className="coach-diff-banner">
              <div className="coach-diff-left">
                <span className={`coach-diff-decision ${result.step_diff.decision.includes("ABORT") ? "abort" : result.step_diff.decision.includes("STOP") ? "stop" : "go"}`}>
                  {result.step_diff.decision}
                </span>
                <span className="coach-diff-summary">{result.step_diff.summary}</span>
                {result.step_diff.added_mods.map((m, i) => (
                  <span key={`a-${i}`} className="coach-diff-chip added">+ {m.text}</span>
                ))}
                {result.step_diff.removed_mods.map((m, i) => (
                  <span key={`r-${i}`} className="coach-diff-chip removed">- {m.text}</span>
                ))}
              </div>
              <button type="button" className="coach-pill" onClick={handleResetSession}>
                <RotateCcw size={12} /> Reset
              </button>
            </div>
          )}

          {/* ─── Dedicated Mode Summary Card (Character & Level vs Endgame Trading) ─── */}
          {mode === "character_leveling" && result.character_mode && (
            <div className="coach-mode-card coach-char-card glass-card">
              <div className="coach-mode-header">
                <span className="coach-verdict-badge">
                  <Target size={12} /> Character &amp; Level
                </span>
                <span className="coach-verdict-meta">
                  {result.character_mode.character_name || result.character_mode.active_build_label || "Active Character"}
                  {" · "}Lv {result.character_mode.character_level || "Auto"} ({result.character_mode.context_mode})
                </span>
                <span className={result.character_mode.usable_now ? "coach-badge-usable" : "coach-badge-locked"}>
                  {result.character_mode.usable_now ? "Usable Now" : `Needs +${result.character_mode.level_gap} Lvls`}
                </span>
                <span className="coach-pill">
                  ilvl {result.character_mode.ilvl} · {result.character_mode.locked_t1_count} locked T1
                </span>
                <span className="coach-pill">
                  Cap: {fmtEx(result.character_mode.recommended_budget_cap_ex)} ex
                </span>
                {result.pob_delta && (result.pob_delta.dps_pct !== undefined || result.pob_delta.ehp_pct !== undefined) && (
                  <span className="coach-pill">
                    PoB2: DPS {(result.pob_delta.dps_pct ?? 0) >= 0 ? "+" : ""}{(result.pob_delta.dps_pct ?? 0).toFixed(1)}%
                    {" / "}EHP {(result.pob_delta.ehp_pct ?? 0) >= 0 ? "+" : ""}{(result.pob_delta.ehp_pct ?? 0).toFixed(1)}%
                  </span>
                )}
              </div>
              <p className="coach-summary-reason">{result.character_mode.summary}</p>
              <div className="coach-currency-chips">
                <span className="coach-goal-lbl">Safe Currencies:</span>
                {result.character_mode.safe_currencies.map((sc, i) => (
                  <span key={i} className="coach-currency-chip">{sc}</span>
                ))}
                {result.character_mode.priority_stats.length > 0 && (
                  <>
                    <span className="coach-goal-lbl">Priority:</span>
                    {result.character_mode.priority_stats.map((ps, i) => (
                      <span key={`ps-${i}`} className="coach-pill">{ps}</span>
                    ))}
                  </>
                )}
              </div>
            </div>
          )}

          {mode === "endgame_trading" && result.endgame_trading_mode && (
            <div className="coach-mode-card coach-trade-card glass-card">
              <div className="coach-mode-header">
                <span className="coach-verdict-badge">
                  <Wrench size={12} /> {result.endgame_trading_mode.trade_verdict.replace(/_/g, " ")}
                </span>
                <span className="coach-verdict-meta">
                  {result.endgame_trading_mode.league} · ilvl {result.endgame_trading_mode.ilvl}
                  {result.endgame_trading_mode.ilvl_endgame_ready ? " (Endgame Ready)" : " (Low Base)"}
                </span>
                {result.endgame_trading_mode.similar_trade_url && (
                  <a
                    className="coach-trade-link"
                    href={result.endgame_trading_mode.similar_trade_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <ExternalLink size={12} /> Open Trade Search
                  </a>
                )}
              </div>
              <div className="coach-mode-grid">
                <div className="coach-trade-metric">
                  <span>EV Cost</span>
                  <strong>{fmtDiv(result.endgame_trading_mode.ev_cost_div)} div</strong>
                  <small>{fmtEx(result.endgame_trading_mode.ev_cost_ex)} ex</small>
                </div>
                <div className="coach-trade-metric">
                  <span>Finished Value</span>
                  <strong>{fmtDiv(result.endgame_trading_mode.finished_value_div)} div</strong>
                  <small>{fmtEx(result.endgame_trading_mode.finished_value_ex)} ex</small>
                </div>
                <div className="coach-trade-metric">
                  <span>Net Margin / ROI</span>
                  <strong>
                    {result.endgame_trading_mode.net_margin_div >= 0 ? "+" : ""}
                    {fmtDiv(result.endgame_trading_mode.net_margin_div)} div
                  </strong>
                  <small>{result.endgame_trading_mode.roi_pct >= 0 ? "+" : ""}{result.endgame_trading_mode.roi_pct}% ROI</small>
                </div>
                <div className="coach-trade-metric">
                  <span>Keeper Hit (P / S)</span>
                  <strong>
                    {result.endgame_trading_mode.keeper_prefix_hit_pct.toFixed(1)}% / {result.endgame_trading_mode.keeper_suffix_hit_pct.toFixed(1)}%
                  </strong>
                  <small>
                    Any: {result.endgame_trading_mode.any_tier_prefix_hit_pct.toFixed(1)}% / {result.endgame_trading_mode.any_tier_suffix_hit_pct.toFixed(1)}%
                  </small>
                </div>
                <div className="coach-trade-metric">
                  <span>Fracture</span>
                  <strong>{result.endgame_trading_mode.fracture_verdict}</strong>
                  <small>
                    {result.endgame_trading_mode.funding_minutes != null
                      ? `~${result.endgame_trading_mode.funding_minutes}m farm`
                      : "Atlas ready"}
                  </small>
                </div>
              </div>
            </div>
          )}

          {/* ─── HERO CARD: Craft Stepper + DO THIS NEXT ─────────── */}
          <div className={`coach-hero-card coach-tone-${result.verdict_tone}`}>
            {guided?.stage_progress && (
              <div className="coach-stepper" aria-label="Crafting Progress">
                {guided.stage_progress.map((st, idx) => (
                  <div key={st.key} className={`coach-step-node st-${st.status}`}>
                    <span className="coach-step-dot">{st.status === "done" ? "✓" : idx + 1}</span>
                    <span className="coach-step-label">{st.label}</span>
                  </div>
                ))}
              </div>
            )}

            <div className="coach-hero-main">
              <div className="coach-hero-top">
                <span className="coach-verdict-badge">{result.verdict}</span>
                <span className="coach-next-kicker">DO THIS NEXT</span>
                <h2 className="coach-next-headline">{nextMove?.headline || result.summary_reason}</h2>
              </div>

              {nextMove?.currencies && nextMove.currencies.length > 0 && (
                <div className="coach-currency-chips">
                  {nextMove.currencies.map((c, i) => (
                    <span key={i} className="coach-currency-chip coach-chip-lg">
                      <GameIcon src={c.icon ?? undefined} alt={c.name} size="xs" frame="none" />
                      <strong>{c.qty}× {c.name}</strong>
                      <span className="coach-chip-price">({fmtEx(c.total_ex)} ex)</span>
                    </span>
                  ))}
                </div>
              )}

              <div className="coach-explain-rows">
                <div className="coach-explain-row">
                  <span className="coach-explain-key why">WHY</span>
                  <span>{nextMove?.why || result.summary_reason}</span>
                </div>
                {nextMove?.stop_if && (
                  <div className="coach-explain-row">
                    <span className="coach-explain-key stop">STOP IF</span>
                    <span>{nextMove.stop_if}</span>
                  </div>
                )}
              </div>

              {nextMove?.mechanic_tips && nextMove.mechanic_tips.length > 0 && (
                <div className="coach-jargon-row">
                  {nextMove.mechanic_tips.map((tip, i) => (
                    <span key={i} className="coach-jargon-chip">
                      <Info size={12} /> {tip}
                    </span>
                  ))}
                </div>
              )}

              <div className="coach-hero-ctas">
                {nextMove?.primary_action && (
                  <button
                    type="button"
                    className="coach-primary-cta"
                    disabled={simLoading !== null}
                    onClick={() => handleSimulate(nextMove.primary_action!)}
                  >
                    {simLoading ? <Loader2 size={14} className="spin" /> : <Dices size={14} />}
                    Test This Move Virtually (Free)
                  </button>
                )}
                <button type="button" className="coach-secondary-cta" onClick={openPasteEditor}>
                  <ClipboardPaste size={14} /> Paste Result After Crafting
                </button>
                {undoStack.length > 0 && (
                  <button type="button" className="coach-pill" onClick={handleUndoRoll}>
                    <Undo2 size={12} /> Undo ({undoStack.length})
                  </button>
                )}
              </div>

              {simResult && (
                <div className="coach-sim-result">
                  <div className="coach-sim-summary">
                    <span className={`coach-diff-decision ${simResult.hit_keeper ? "stop" : "go"}`}>
                      {simResult.action.toUpperCase()}
                    </span>
                    <strong>{simResult.outcome_summary}</strong>
                    <span className="coach-sim-cost">
                      Hit {simResult.monte_carlo.keeper_hit_pct.toFixed(1)}% · Brick {simResult.monte_carlo.brick_pct.toFixed(1)}%
                    </span>
                    <button type="button" className="coach-apply-btn" onClick={handleApplySimRoll}>
                      Apply Roll
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Craft vs Buy & Bridge Strip */}
            <div className="coach-cvb-strip">
              <div className="coach-cvb-text">
                {cvb ? (
                  <span>
                    <strong className={cvb.recommendation === "BUY" ? "studio-negative" : "studio-positive"}>
                      {cvb.recommendation === "BUY" ? "BUY BETTER" : cvb.recommendation === "USE_AS_IS" ? "USE AS-IS" : "CRAFT EV"}:
                    </strong>{" "}
                    {cvb.headline}
                  </span>
                ) : (
                  <span>
                    Est. {fmtDiv(result.estimated_craft_cost_div)} div → {fmtDiv(result.estimated_finished_value_div)} div
                  </span>
                )}
                {result.funding_bridge?.fastest_strategy?.name && (
                  <span className="coach-bridge-inline">
                    · Fund in <strong>{Math.round(result.funding_bridge.fastest_strategy.minutes_needed)} min</strong> ({result.funding_bridge.fastest_strategy.name})
                  </span>
                )}
              </div>
              <div className="coach-cvb-actions">
                {(result.similar_trade_url || result.target_upgrade.build_target?.trade_url) && (
                  <a
                    href={result.similar_trade_url || result.target_upgrade.build_target?.trade_url || "#"}
                    target="_blank"
                    rel="noreferrer"
                    className="coach-trade-btn"
                  >
                    Trade2 <ExternalLink size={11} />
                  </a>
                )}
                <button type="button" className="coach-pill" onClick={handleSaveToScanner}>
                  {savedNotice ? "Saved ✓" : "Save to Scanner"}
                </button>
                {onNavigateTab && (
                  <button type="button" className="coach-bridge-btn" onClick={() => onNavigateTab("atlas")}>
                    Open Atlas Profit <ArrowRight size={12} />
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* ─── 2-Column Workspace: PoE 2 Item Card + 4 Clean Tabs ─── */}
          <div className="coach-workspace">
            {/* LEFT: Authentic PoE 2 Visual Item Tooltip */}
            <div className={`coach-poe-tooltip rar-${result.parsed.rarity.toLowerCase()}`}>
              <div className="coach-tt-header">
                <div className="coach-tt-name">{result.parsed.name || result.parsed.base_type}</div>
                <div className="coach-tt-base">{result.parsed.base_type}</div>
                <div className="coach-tt-meta">
                  <span>{result.parsed.rarity}</span>
                  <span>·</span>
                  <span>ilvl {result.parsed.item_level}</span>
                  <span>·</span>
                  <span>{result.parsed.prefix_count}/3P {result.parsed.suffix_count}/3S</span>
                  {result.parsed.corrupted && <span className="coach-tt-corr">Corrupted</span>}
                </div>
              </div>

              {result.pool_odds && result.pool_odds.ilvl_breakpoints.locked_t1_mods.length > 0 && (
                <div className="coach-tt-bp-warn">
                  <ShieldAlert size={12} />
                  ilvl {result.parsed.item_level} locks {result.pool_odds.ilvl_breakpoints.locked_t1_mods.length} T1 mod(s)
                </div>
              )}

              <div className="coach-tt-mods">
                {(guided?.tooltip_lines || []).map((ln, idx) =>
                  ln.is_open ? (
                    <button
                      key={idx}
                      type="button"
                      className="coach-tt-line open"
                      onClick={() => setDetailTab("odds")}
                      title={ln.hint}
                    >
                      <span className="coach-tt-text">
                        + Open {ln.side} Slot
                        {ln.target_hint && <small>Hunt: {ln.target_hint}</small>}
                      </span>
                      <span className="coach-tt-badge tone-open">
                        {ln.hit_pct != null ? `${ln.hit_pct.toFixed(0)}% hit` : "OPEN"}
                      </span>
                    </button>
                  ) : (
                    <div
                      key={idx}
                      className={`coach-tt-line ${ln.whittling_arrow ? "whittling" : ""}`}
                      title={ln.hint}
                    >
                      <span className="coach-tt-text">
                        <span className="coach-tt-side">{ln.side === "Prefix" ? "P" : "S"}</span>
                        {ln.text}
                        {ln.whittling_arrow && (
                          <small className="coach-wt-note">← Whittling removes ONLY this</small>
                        )}
                      </span>
                      <span className={`coach-tt-badge tone-${ln.tone}`}>{ln.badge}</span>
                    </div>
                  )
                )}
              </div>

              {result.warnings.length > 0 && (
                <div className="coach-tt-warnings">
                  {result.warnings.map((w, i) => (
                    <div key={i} className="coach-warning-chip">
                      <ShieldAlert size={11} /> {w}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* RIGHT: Progressive Disclosure 4 Sub-Tabs */}
            <div className="coach-details-col">
              <div className="coach-detail-tabs">
                {(
                  [
                    ["plan", "Action Plan"],
                    ["sim", "Virtual Roll"],
                    ["odds", "Odds & ilvl"],
                    ["target", "Target & Advanced"],
                  ] as const
                ).map(([k, lbl]) => (
                  <button
                    key={k}
                    type="button"
                    className={`coach-dtab-btn ${detailTab === k ? "active" : ""}`}
                    onClick={() => setDetailTab(k)}
                  >
                    {lbl}
                  </button>
                ))}
              </div>

              <div className="coach-detail-body glass-card">
                {detailTab === "plan" && (
                  <div className="coach-steps-list">
                    {result.steps.map((s) => (
                      <StepCard key={s.step_num} step={s} />
                    ))}
                    <div className="coach-finisher-strip">
                      <span className="coach-finisher-kind">{result.target_upgrade.finisher.kind}</span>
                      <strong>{result.target_upgrade.finisher.title}</strong>
                      <span className="coach-finisher-detail">{result.target_upgrade.finisher.detail}</span>
                    </div>
                  </div>
                )}

                {detailTab === "sim" && (
                  <div className="coach-sim-panel">
                    <p className="coach-summary-reason">
                      Test any orb virtually — <strong>zero real currency spent</strong>. Includes 100-trial Monte Carlo odds.
                    </p>
                    <div className="coach-sim-buttons">
                      {SIM_ACTIONS.map((sa) => (
                        <button
                          key={sa.key}
                          type="button"
                          title={sa.title}
                          className="coach-sim-btn"
                          disabled={simLoading !== null}
                          onClick={() => handleSimulate(sa.key)}
                        >
                          {simLoading === sa.key && <Loader2 size={12} className="spin" />}
                          {sa.label}
                        </button>
                      ))}
                    </div>
                    {simError && <div className="coach-error">{simError}</div>}
                    {simResult && (
                      <div className="coach-sim-result">
                        <div className="coach-sim-summary">
                          <strong>{simResult.outcome_summary}</strong>
                          <span className="coach-sim-cost">
                            {fmtEx(simResult.action_cost_ex)} ex ({fmtDiv(simResult.action_cost_div)} div)
                          </span>
                        </div>
                        <div className="coach-sim-mc">
                          <span className="studio-positive">Hit {simResult.monte_carlo.keeper_hit_pct.toFixed(1)}%</span>
                          <span>Avg Cost {fmtDiv(simResult.monte_carlo.avg_cost_div)} div</span>
                          <span className="studio-negative">Brick {simResult.monte_carlo.brick_pct.toFixed(1)}%</span>
                          <button type="button" className="coach-apply-btn" onClick={handleApplySimRoll}>
                            Apply Roll to Item
                          </button>
                        </div>
                      </div>
                    )}
                    {undoStack.length > 0 && (
                      <button type="button" className="coach-pill" onClick={handleUndoRoll}>
                        <Undo2 size={12} /> Undo Last Virtual Roll ({undoStack.length})
                      </button>
                    )}
                  </div>
                )}

                {detailTab === "odds" && result.pool_odds && (
                  <div className="coach-odds-panel">
                    <div className="coach-odds-metrics">
                      <div className="coach-odds-pill">
                        <span className="coach-cost-label">Prefix Hit</span>
                        <strong>{result.pool_odds.open_prefix_hit_pct.toFixed(1)}%</strong>
                        <small>{result.pool_odds.expected_prefix_attempts ? `~${result.pool_odds.expected_prefix_attempts} att` : "—"}</small>
                      </div>
                      <div className="coach-odds-pill">
                        <span className="coach-cost-label">Suffix Hit</span>
                        <strong>{result.pool_odds.open_suffix_hit_pct.toFixed(1)}%</strong>
                        <small>{result.pool_odds.expected_suffix_attempts ? `~${result.pool_odds.expected_suffix_attempts} att` : "—"}</small>
                      </div>
                      <div className="coach-odds-pill">
                        <span className="coach-cost-label">Expected EV</span>
                        <strong>{fmtDiv(result.pool_odds.expected_ev_cost_div)} div</strong>
                        <small>{fmtEx(result.pool_odds.expected_ev_cost_ex)} ex</small>
                      </div>
                    </div>
                    <div className="coach-bp-note">
                      <strong>{result.pool_odds.ilvl_breakpoints.note}</strong>
                      {result.pool_odds.ilvl_breakpoints.locked_t1_mods.length > 0 && (
                        <div className="coach-bp-pills">
                          {result.pool_odds.ilvl_breakpoints.locked_t1_mods.map((lm, i) => (
                            <span key={i} className="coach-warning-chip">
                              Locked: {lm.stat} (needs ilvl {lm.required_ilvl})
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                    <div className="coach-target-affix-grid">
                      <div>
                        <div className="coach-target-affix-heading">Top Open Prefixes</div>
                        {result.pool_odds.top_possible_prefixes.map((m, i) => (
                          <div key={i} className="coach-pool-row">
                            <span className={m.matches_target ? "studio-positive" : ""}>{m.line}</span>
                            <small>ilvl {m.tier_ilvl} · {m.prob_pct.toFixed(2)}%</small>
                          </div>
                        ))}
                      </div>
                      <div>
                        <div className="coach-target-affix-heading">Top Open Suffixes</div>
                        {result.pool_odds.top_possible_suffixes.map((m, i) => (
                          <div key={i} className="coach-pool-row">
                            <span className={m.matches_target ? "studio-positive" : ""}>{m.line}</span>
                            <small>ilvl {m.tier_ilvl} · {m.prob_pct.toFixed(2)}%</small>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                )}

                {detailTab === "target" && (
                  <div className="coach-target-panel">
                    <div className="coach-target-links">
                      <span className="coach-recommended-base">
                        <Target size={12} /> Ideal Base: {result.target_upgrade.recommended_base}
                      </span>
                      <a href={poe2dbUrl(result.target_upgrade.recommended_base)} target="_blank" rel="noreferrer" className="poe2db-link">
                        PoE2DB ↗
                      </a>
                    </div>
                    <div className="coach-target-affix-grid">
                      <div>
                        <h5 className="coach-target-affix-heading">Ideal 3 Prefixes</h5>
                        {result.target_upgrade.target_prefixes.map((a, i) => (
                          <div key={i} className="coach-target-affix-row">
                            <span className="coach-target-stat">{a.stat}</span>
                            <span className="coach-target-ilvl">ilvl {a.min_ilvl} · {a.essence_hint}</span>
                          </div>
                        ))}
                      </div>
                      <div>
                        <h5 className="coach-target-affix-heading">Ideal 3 Suffixes</h5>
                        {result.target_upgrade.target_suffixes.map((a, i) => (
                          <div key={i} className="coach-target-affix-row">
                            <span className="coach-target-stat">{a.stat}</span>
                            <span className="coach-target-ilvl">ilvl {a.min_ilvl} · {a.essence_hint}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                    {result.advanced_options?.fracture_ev.available && (
                      <div className="coach-adv-box">
                        <strong>Fracturing Orb EV:</strong>{" "}
                        {result.advanced_options.fracture_ev.verdict} (
                        {result.advanced_options.fracture_ev.hit_chance_pct}% hit ·{" "}
                        {fmtDiv(result.advanced_options.fracture_ev.orb_cost_div ?? 0)} div/orb)
                      </div>
                    )}
                    {result.advanced_options?.annul_options && result.advanced_options.annul_options.length > 0 && (
                      <div>
                        <div className="coach-target-affix-heading">Annulment vs Whittling</div>
                        {result.advanced_options.annul_options.map((ao, i) => (
                          <div key={i} className="coach-pool-row">
                            <span>
                              {ao.name} {ao.cheaper_than_whittling && <em className="studio-positive">(Cheaper)</em>}
                            </span>
                            <small>{fmtDiv(ao.cost_div)} div · {ao.save_chance_pct}%</small>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="coach-empty-wrap glass-card">
          <CheckCircle2 size={20} /> Pick an example or paste a PoE 2 item to start guided crafting.
        </div>
      )}
    </div>
  );
}

export default ItemCraftCoachPanel;
