import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  Clock,
  Coins,
  Compass,
  ExternalLink,
  HelpCircle,
  Link2,
  Loader2,
  MonitorSmartphone,
  PictureInPicture2,
  Radio,
  RefreshCw,
  Search,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import type { OptimizerMode, PatchStatus } from "../types/optimizer";
import type { AppMode } from "../types/planner";
import type { LiveStatusResponse } from "../types/studio";
import type { RecentBuildEntry } from "../utils/storage";
import { GameIcon } from "./GameIcon";

export interface TopCommandPillProps {
  buildInput: string;
  onBuildInputChange: (v: string) => void;
  onAnalyze: () => void;
  analyzing: boolean;
  mode: OptimizerMode;
  onModeChange: (m: OptimizerMode) => void;
  maxBudgetStr: string;
  onMaxBudgetChange: (v: string) => void;
  leagueName: string;
  exPerDiv: number;
  economyLoaded: boolean;
  syncing: boolean;
  onSync: () => void;
  patchStatus?: PatchStatus | null;
  onForceRecompilePoB?: () => void;
  onLaunchPoBUpdater?: () => void;
  currencyIcons?: Record<string, string>;
  appMode: AppMode;
  onAppModeChange: (m: AppMode) => void;
  onOpenPalette?: () => void;
  liveStatus?: LiveStatusResponse | null;
  onSelectLive?: (payload: {
    character_name?: string;
    pob_file_path?: string;
    bind_to_character?: boolean;
    unbind_character_pob?: boolean;
  }) => void;
  onLoadLiveBuild?: () => void;
  autoSyncPob?: boolean;
  onToggleAutoSyncPob?: () => void;
  onOpenPlannerForChar?: () => void;
  recentBuilds?: RecentBuildEntry[];
  onSelectRecentBuild?: (input: string) => void;
}

const MODES: Array<{ id: OptimizerMode; label: string }> = [
  { id: "balanced", label: "Balanced" },
  { id: "dps", label: "DPS" },
  { id: "defense", label: "Defense" },
];

const QUICK_GUIDES: Record<AppMode, { title: string; bullets: string[] }> = {
  optimize: {
    title: "Optimize Mode — 10-Second Guide",
    bullets: [
      "Click My PoB2 or paste any pobb.in link to highlight upgrades on the full PoE 2 passive tree synced automatically with PoB2 & poe.ninja.",
      "Follow the Health Radar pills & DO THIS NEXT hero card for the highest DPS/EHP per Divine.",
      "Open any slot in Gear Workbench and send it straight to Craft Coach in one click.",
    ],
  },
  planner: {
    title: "Skill Planner — 10-Second Guide",
    bullets: [
      "Pick a main skill or Meta Preset — once built, Setup auto-collapses so the tree gets 2× room.",
      "Click passive nodes to Pin (keep) or right-click to Exclude and dynamically reroute.",
      "Track progress with the persistent Route Checklist synced to your live PoE 2 level.",
    ],
  },
  economy: {
    title: "Economy & Craft — 10-Second Guide",
    bullets: [
      "Pin daily currencies in Rates & Materials and paste any item into Quick Price Check.",
      "Craft Scanner ranks profitable currency, rune, and essence routes with live liquidity.",
      "Item Craft Coach gives a guided DO THIS NEXT plan for any pasted rare or unique.",
    ],
  },
};

export function TopCommandPill(props: TopCommandPillProps) {
  const {
    buildInput,
    onBuildInputChange,
    onAnalyze,
    analyzing,
    mode,
    onModeChange,
    maxBudgetStr,
    onMaxBudgetChange,
    leagueName,
    exPerDiv,
    economyLoaded,
    syncing,
    onSync,
    patchStatus,
    onForceRecompilePoB,
    onLaunchPoBUpdater,
    currencyIcons,
    appMode,
    onAppModeChange,
    onOpenPalette,
    liveStatus,
    onSelectLive,
    onLoadLiveBuild,
    autoSyncPob = true,
    onToggleAutoSyncPob,
    onOpenPlannerForChar,
    recentBuilds = [],
    onSelectRecentBuild,
  } = props;
  const [liveOpen, setLiveOpen] = useState(false);
  const [recentOpen, setRecentOpen] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [patchOpen, setPatchOpen] = useState(false);
  const liveRef = useRef<HTMLDivElement | null>(null);
  const recentRef = useRef<HTMLDivElement | null>(null);
  const guideRef = useRef<HTMLDivElement | null>(null);
  const patchRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!liveOpen && !recentOpen && !guideOpen && !patchOpen) return;
    const onDocClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (liveOpen && liveRef.current && !liveRef.current.contains(target)) {
        setLiveOpen(false);
      }
      if (recentOpen && recentRef.current && !recentRef.current.contains(target)) {
        setRecentOpen(false);
      }
      if (guideOpen && guideRef.current && !guideRef.current.contains(target)) {
        setGuideOpen(false);
      }
      if (patchOpen && patchRef.current && !patchRef.current.contains(target)) {
        setPatchOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [liveOpen, recentOpen, guideOpen, patchOpen]);

  const treeLabel =
    patchStatus?.tree_version && patchStatus.tree_version !== "unknown"
      ? patchStatus.tree_version.replace(/_/g, ".")
      : "—";
  const patchNeedsAttention = Boolean(
    patchStatus?.pob_update_available || patchStatus?.compiled_stale || patchStatus?.last_error
  );

  const divIcon = currencyIcons?.["Divine Orb"];
  const exIcon = currencyIcons?.["Exalted Orb"];
  const guide = QUICK_GUIDES[appMode];

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    onAnalyze();
  }

  return (
    <div className="top-command-wrap">
      <form className="top-command-pill glass-pill" onSubmit={handleSubmit}>
        <div className="glass-segmented">
          <button
            type="button"
            className={`glass-seg-btn${appMode === "optimize" ? " active" : ""}`}
            onClick={() => onAppModeChange("optimize")}
            title="Optimize mode"
            aria-label="Optimize mode"
          >
            <Sparkles size={14} aria-hidden />
            <span>Optimize</span>
          </button>
          <button
            type="button"
            className={`glass-seg-btn${appMode === "planner" ? " active" : ""}`}
            onClick={() => onAppModeChange("planner")}
            title="Skill Planner mode"
            aria-label="Skill Planner mode"
          >
            <Compass size={14} aria-hidden />
            <span>Skill Planner</span>
          </button>
          <button
            type="button"
            className={`glass-seg-btn${appMode === "economy" ? " active" : ""}`}
            onClick={() => onAppModeChange("economy")}
            title="Economy & Craft Studio"
            aria-label="Economy & Craft Studio"
          >
            <TrendingUp size={14} aria-hidden />
            <span>Economy &amp; Craft</span>
          </button>
        </div>
        <div className="command-divider" />
        {appMode === "optimize" ? (
          <>
            <div className="command-input-group" ref={recentRef}>
              <Link2 size={15} className="command-input-icon" aria-hidden />
              <input
                className="command-input"
                placeholder="Paste pobb.in or PoB2 code"
                value={buildInput}
                onChange={(e) => onBuildInputChange(e.target.value)}
              />
              {recentBuilds.length > 0 && onSelectRecentBuild && (
                <div className="recent-anchor">
                  <button
                    type="button"
                    className="recent-trigger-btn"
                    onClick={() => setRecentOpen((v) => !v)}
                    title="Recent analyzed builds"
                    aria-label="Recent analyzed builds"
                  >
                    <Clock size={13} aria-hidden />
                  </button>
                  {recentOpen && (
                    <div className="recent-popover glass-card">
                      <div className="live-section-label">Recent Builds</div>
                      <div className="recent-list">
                        {recentBuilds.map((entry) => (
                          <button
                            key={entry.input}
                            type="button"
                            className="recent-item-btn"
                            onClick={() => {
                              setRecentOpen(false);
                              onSelectRecentBuild(entry.input);
                            }}
                          >
                            <span className="recent-item-label">{entry.label}</span>
                            <span className="recent-item-url">{entry.input.slice(0, 32)}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
            <button
              type="submit"
              className="glass-btn-primary"
              disabled={analyzing}
              title="Analyze build"
              aria-label="Analyze build"
            >
              {analyzing ? (
                <Loader2 size={15} className="spin" aria-hidden />
              ) : (
                <Sparkles size={15} aria-hidden />
              )}
              <span>{analyzing ? "Analyzing" : "Analyze"}</span>
            </button>
            {onLoadLiveBuild && (
              <button
                type="button"
                className="my-pob-btn"
                disabled={analyzing}
                onClick={onLoadLiveBuild}
                title="Load and analyze your active / local PoB2 build in one click"
                aria-label="Load My PoB2 Build"
              >
                <MonitorSmartphone size={13} aria-hidden />
                <span>My PoB2</span>
              </button>
            )}
            <div className="command-divider" />
            <div className="glass-segmented">
              {MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className={`glass-seg-btn${mode === m.id ? " active" : ""}`}
                  onClick={() => onModeChange(m.id)}
                  title={`Optimize for ${m.label}`}
                  aria-label={`Optimize for ${m.label}`}
                >
                  {m.label}
                </button>
              ))}
            </div>
            <div className="budget-pill">
              {divIcon ? (
                <GameIcon src={divIcon} alt="Divine Orb" size="sm" frame="none" />
              ) : (
                <Coins size={14} aria-hidden />
              )}
              <input
                type="number"
                min="0"
                step="1"
                className="budget-input"
                placeholder="All"
                value={maxBudgetStr}
                onChange={(e) => onMaxBudgetChange(e.target.value)}
                title="Max budget in divines"
                aria-label="Max budget in divines"
              />
              <span>div</span>
            </div>
          </>
        ) : (
          <div className="planner-mode-caption">
            {appMode === "economy"
              ? "Live Economy, Craft EV & Atlas Profit"
              : "Skill-First Route & PoB2 Planner"}
          </div>
        )}
        <div className="league-chip" title={`League: ${leagueName}`}>
          <span className={economyLoaded ? "status-dot" : "status-dot offline"} />
          <span>{leagueName}</span>
          {exPerDiv > 0 && (
            <span className="price-with-orb">
              &middot; {Math.round(exPerDiv)}
              {exIcon ? <GameIcon src={exIcon} alt="Exalted Orb" size="xs" frame="none" /> : " ex"}
            </span>
          )}
        </div>
        {liveStatus && (
          <div className="live-pill-anchor" ref={liveRef}>
            <button
              type="button"
              className={`live-game-pill${liveStatus.client_txt_found ? " online" : ""}`}
              onClick={() => setLiveOpen((v) => !v)}
              title="Live Steam Client.txt context & active build sync"
            >
              <span className={liveStatus.client_txt_found ? "status-dot" : "status-dot offline"} />
              <Radio size={12} aria-hidden />
              <span>
                {liveStatus.client_txt_found
                  ? `${liveStatus.character_name} · Lv ${liveStatus.level}`
                  : "PoE2 Offline"}
              </span>
            </button>
            {liveOpen && (
              <div className="live-popover glass-card">
                <div className="live-popover-header">
                  <strong>Live Steam Tracker</strong>
                  <span className="live-mode-tag">
                    {liveStatus.context_mode === "town_hideout"
                      ? "Town / Hideout"
                      : liveStatus.context_mode === "endgame_map"
                        ? "Endgame Map"
                        : liveStatus.context_mode === "trial"
                          ? "Trial"
                          : "Leveling"}
                  </span>
                </div>
                <div className="live-popover-meta">
                  <div>
                    Zone: <strong>{liveStatus.zone_name || "—"}</strong>{" "}
                    {liveStatus.act_label ? `(${liveStatus.act_label})` : ""}
                  </div>
                  {liveStatus.account_name && (
                    <div>Account: <strong>{liveStatus.account_name}</strong></div>
                  )}
                  <div>
                    Overlay Build: <strong>{liveStatus.active_build_label || "None"}</strong>
                  </div>
                  {liveStatus.live_maps_per_hour > 0 && (
                    <div>Speed: <strong>{liveStatus.live_maps_per_hour.toFixed(1)} maps/hr</strong></div>
                  )}
                </div>
                {liveStatus.seen_characters.length > 0 && (
                  <div className="live-popover-section">
                    <span className="live-section-label">Active Character</span>
                    <div className="live-pill-row">
                      <button
                        type="button"
                        className={`live-choice-pill${!liveStatus.pinned_character ? " active" : ""}`}
                        onClick={() => onSelectLive?.({ character_name: "" })}
                        title="Automatically detect character switch from Client.txt"
                      >
                        Auto
                      </button>
                      {liveStatus.seen_characters.map((ch) => (
                        <button
                          key={ch.name}
                          type="button"
                          className={`live-choice-pill${ch.name === liveStatus.character_name ? " active" : ""}`}
                          onClick={() => onSelectLive?.({ character_name: ch.name })}
                        >
                          {ch.name}{ch.level > 0 ? ` · Lv ${ch.level}` : ""}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {liveStatus.character_name && liveStatus.character_name !== "Unknown" && (
                  <div className="live-popover-section">
                    <div className="live-popover-header">
                      <span className="live-section-label">PoB2 Tree Sync ({liveStatus.character_name})</span>
                      {onToggleAutoSyncPob && (
                        <button
                          type="button"
                          className={`live-choice-pill${autoSyncPob ? " active" : ""}`}
                          onClick={onToggleAutoSyncPob}
                          title="Automatically reload passive tree when PoB2 saves or character changes"
                        >
                          Auto: {autoSyncPob ? "ON" : "OFF"}
                        </button>
                      )}
                    </div>
                    {liveStatus.character_pob_linked ? (
                      <div className="live-pill-row" style={{ alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                        <span style={{ fontSize: 11, color: "#7ee787" }}>
                          ✓ {liveStatus.character_pob_name}.xml (Ctrl+S auto-reload)
                        </span>
                        <button
                          type="button"
                          className="live-choice-pill"
                          onClick={() =>
                            onSelectLive?.({
                              character_name: liveStatus.character_name,
                              unbind_character_pob: true,
                            })
                          }
                          title="Unlink this PoB2 XML file from active character"
                        >
                          Unlink
                        </button>
                      </div>
                    ) : (
                      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                        <span style={{ fontSize: 11, color: "rgba(255,255,255,0.68)", lineHeight: 1.35 }}>
                          {liveStatus.character_pob_hint ||
                            `Save ${liveStatus.character_name}.xml in PoB2 or link an existing file below.`}
                        </span>
                        {onOpenPlannerForChar && (
                          <button
                            type="button"
                            className="live-choice-pill"
                            onClick={() => {
                              setLiveOpen(false);
                              onOpenPlannerForChar();
                            }}
                          >
                            Plan in Skill Planner
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                )}
                {liveStatus.local_pob_builds.length > 0 && (
                  <div className="live-popover-section">
                    <span className="live-section-label">
                      Local PoB2 Builds (click to link to {liveStatus.character_name || "character"})
                    </span>
                    <div className="live-pill-row">
                      {liveStatus.local_pob_builds.slice(0, 6).map((b) => {
                        const isLinked = liveStatus.character_pob_path === b.path;
                        return (
                          <button
                            key={b.path}
                            type="button"
                            className={`live-choice-pill${isLinked || liveStatus.active_build_label === b.name ? " active" : ""}`}
                            onClick={() =>
                              onSelectLive?.({
                                pob_file_path: b.path,
                                bind_to_character: true,
                              })
                            }
                            title={`Link ${b.name}.xml to ${liveStatus.character_name || "active character"}`}
                          >
                            {isLinked ? "★ " : ""}{b.name}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
                {liveStatus.client_txt_path && (
                  <div className="live-path-hint" title={liveStatus.client_txt_path}>
                    {liveStatus.client_txt_path}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
        <button
          type="button"
          className="palette-trigger-btn"
          onClick={() => window.open("/?overlay=1", "_blank", "noopener")}
          title="Open In-Game Overlay Preview"
          aria-label="Open Overlay Preview"
        >
          <PictureInPicture2 size={12} aria-hidden />
          <span>Overlay</span>
        </button>
        <div className="live-pill-anchor" ref={guideRef}>
          <button
            type="button"
            className="glass-btn-ghost guide-btn"
            onClick={() => setGuideOpen((v) => !v)}
            title="Quick Guide for current mode"
            aria-label="Quick Guide"
          >
            <HelpCircle size={15} aria-hidden />
          </button>
          {guideOpen && (
            <div className="guide-popover glass-card" role="dialog" aria-label={guide.title}>
              <div className="live-popover-header">
                <strong>{guide.title}</strong>
              </div>
              <ul className="guide-list">
                {guide.bullets.map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
        {onOpenPalette && (
          <button
            type="button"
            className="palette-trigger-btn"
            onClick={onOpenPalette}
            title="Quick Jump & Command Palette (Ctrl+K)"
            aria-label="Open Command Palette"
          >
            <Search size={12} aria-hidden />
            <span>⌘K</span>
          </button>
        )}
        {patchStatus && (
          <div className="live-pill-anchor" ref={patchRef}>
            <button
              type="button"
              className={`patch-pill-btn${patchNeedsAttention ? " warn" : ""}`}
              onClick={() => setPatchOpen((v) => !v)}
              title={
                patchStatus.pob_update_available
                  ? `PoB2 update available: ${patchStatus.upstream_pob_version}`
                  : `PoB2 ${patchStatus.pob_version} · Tree ${treeLabel} · Auto-Sync`
              }
              aria-label="Patch and auto-sync status"
            >
              <span className={`patch-dot ${patchNeedsAttention ? "warn" : "ok"}`} />
              <span>v{patchStatus.pob_version !== "unknown" ? patchStatus.pob_version : "?"}</span>
            </button>
            {patchOpen && (
              <div className="patch-popover glass-card" role="dialog" aria-label="Patch & Auto-Sync">
                <div className="live-popover-header">
                  <strong>Patch &amp; Auto-Sync</strong>
                  <span className="live-mode-tag">
                    {patchStatus.auto_watch_enabled ? "Auto-Watch ON" : "Standby"}
                  </span>
                </div>
                <div className="live-popover-meta">
                  <div>
                    PoB2 Local: <strong>{patchStatus.pob_version}</strong>
                    {patchStatus.upstream_pob_version && (
                      <>
                        {" "}· Latest: <strong>{patchStatus.upstream_pob_version}</strong>
                      </>
                    )}
                  </div>
                  {patchStatus.pob_update_available && (
                    <div className="patch-alert-line">
                      Update available on GitHub ({patchStatus.upstream_pob_version})
                    </div>
                  )}
                  <div>
                    Passive Tree: <strong>{treeLabel}</strong> ({patchStatus.tree_nodes.toLocaleString()} nodes)
                  </div>
                  <div>
                    League: <strong>{patchStatus.league || leagueName}</strong>
                    {patchStatus.economy_age_minutes !== null && (
                      <> · {Math.round(patchStatus.economy_age_minutes)}m ago</>
                    )}
                  </div>
                  <div>
                    Data State:{" "}
                    <strong style={{ color: patchStatus.compiled_stale ? "#fcd34d" : "#86efac" }}>
                      {patchStatus.compiled_stale ? `Stale (${patchStatus.stale_reason})` : "Up to date"}
                    </strong>
                  </div>
                  {patchStatus.last_sync_summary && (
                    <div className="patch-summary-line">{patchStatus.last_sync_summary}</div>
                  )}
                  {patchStatus.last_error && (
                    <div className="patch-error-line">{patchStatus.last_error}</div>
                  )}
                </div>
                <div className="patch-actions">
                  <button
                    type="button"
                    className="patch-action-btn primary"
                    disabled={syncing}
                    onClick={() => onSync()}
                  >
                    {syncing ? "Syncing..." : "Sync Patch & League"}
                  </button>
                  {onForceRecompilePoB && (
                    <button
                      type="button"
                      className="patch-action-btn"
                      disabled={syncing}
                      onClick={() => onForceRecompilePoB()}
                    >
                      Force Recompile PoB2
                    </button>
                  )}
                  {patchStatus.pob_update_available && (
                    <div className="patch-action-row">
                      {patchStatus.pob_update_exe_available && onLaunchPoBUpdater && (
                        <button
                          type="button"
                          className="patch-action-btn warn"
                          onClick={() => onLaunchPoBUpdater()}
                        >
                          Launch PoB2 Updater
                        </button>
                      )}
                      <a
                        className="patch-action-link"
                        href={patchStatus.pob_releases_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Releases <ExternalLink size={11} aria-hidden />
                      </a>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
        <button
          type="button"
          className="glass-btn-ghost"
          onClick={onSync}
          disabled={syncing}
          title="Sync PoB2 patch & live league economy"
          aria-label="Sync PoB2 patch & live league economy"
        >
          <RefreshCw size={15} className={syncing ? "spin" : undefined} aria-hidden />
        </button>
      </form>
    </div>
  );
}
