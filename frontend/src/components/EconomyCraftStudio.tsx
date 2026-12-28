import { useEffect, useState } from "react";
import {
  ArrowUpDown,
  ClipboardPaste,
  Flame,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
  Star,
  Store,
  TrendingDown,
  TrendingUp,
  Wrench,
  X,
  Zap,
} from "lucide-react";
import { GameIcon } from "./GameIcon";
import { ItemCraftCoachPanel } from "./ItemCraftCoachPanel";
import { poe2dbUrl } from "../utils/poe2db";
import { loadJson, saveJson, STORAGE_KEYS } from "../utils/storage";
import {
  fetchStudioOverview,
  fetchStudioMaterials,
  fetchStudioUniques,
  fetchStudioCrafts,
  createCustomCraft,
  deleteCustomCraft,
  toggleCraftWatchlist,
  fetchAtlasProfit,
  computeHybridAtlas,
  fetchAtlasSession,
  startAtlasSession,
  logAtlasDrop,
  logAtlasMap,
  stopAtlasSession,
  quickPriceCheck,
} from "../api/studioClient";
import type {
  StudioOverviewResponse,
  StudioMaterialsResponse,
  StudioUniquesResponse,
  StudioCraftsResponse,
  StudioAtlasResponse,
  StudioCraftRoute,
  StudioMaterialItem,
  StudioUniqueItem,
  StudioAtlasStrategy,
  HybridAtlasResponse,
  AtlasSessionSummary,
  QuickPriceCheckResponse,
} from "../types/studio";

export interface EconomyCraftStudioProps {
  syncing: boolean;
  onSync: () => void;
  refreshToken?: number;
  requestedSubTab?: "rates" | "crafts" | "coach" | "market" | "atlas" | null;
  onSubTabHandled?: () => void;
  requestedCoachItemText?: string | null;
  onCoachItemConsumed?: () => void;
}

type SubTab = "rates" | "crafts" | "coach" | "market" | "atlas";

const SUB_TABS: { key: SubTab; label: string }[] = [
  { key: "rates", label: "Rates & Materials" },
  { key: "crafts", label: "Craft Scanner" },
  { key: "coach", label: "Item Craft Coach" },
  { key: "market", label: "Item Market" },
  { key: "atlas", label: "Atlas Profit" },
];

const SORT_OPTIONS_MATERIALS = [
  { value: "price_desc", label: "Price ↓" },
  { value: "price_asc", label: "Price ↑" },
  { value: "name", label: "Name" },
  { value: "volume_desc", label: "Volume ↓" },
];

const SORT_OPTIONS_CRAFTS = [
  { value: "profit_desc", label: "Profit ↓" },
  { value: "div_hr_desc", label: "Div/Hr ↓" },
  { value: "roi_desc", label: "ROI ↓" },
  { value: "cost_asc", label: "Cost ↑" },
];

const SORT_OPTIONS_UNIQUES = [
  { value: "price_desc", label: "Price ↓" },
  { value: "price_asc", label: "Price ↑" },
  { value: "listings_desc", label: "Listings ↓" },
  { value: "change_desc", label: "Change ↓" },
];

const TABLET_TIERS: { value: "alch_go" | "mid" | "juiced"; label: string }[] = [
  { value: "alch_go", label: "Alch & Go" },
  { value: "mid", label: "Mid Juice" },
  { value: "juiced", label: "Juiced" },
];

const BUDGET_FILTERS: { value: number; label: string }[] = [
  { value: 0, label: "All Budgets" },
  { value: 2, label: "≤ 2 div" },
  { value: 10, label: "≤ 10 div" },
  { value: 25, label: "25+ div" },
];

const HYBRID_MECHANICS: { id: string; label: string }[] = [
  { id: "breach", label: "Breach" },
  { id: "delirium", label: "Delirium" },
  { id: "ritual", label: "Ritual" },
  { id: "expedition", label: "Expedition" },
  { id: "boss_irradiated", label: "Irradiated Boss" },
];

function riskColor(level: string): string {
  const l = level.toLowerCase();
  if (l === "low") return "studio-risk-low";
  if (l === "medium") return "studio-risk-medium";
  return "studio-risk-high";
}

function formatPrice(ex: number, div: number): string {
  if (div >= 1) return `${div.toFixed(2)} div`;
  return `${Math.round(ex)} ex`;
}

export function EconomyCraftStudio({
  syncing,
  onSync,
  refreshToken,
  requestedSubTab,
  onSubTabHandled,
  requestedCoachItemText,
  onCoachItemConsumed,
}: EconomyCraftStudioProps) {
  const [activeTab, setActiveTab] = useState<SubTab>("rates");

  useEffect(() => {
    if (requestedSubTab) {
      setActiveTab(requestedSubTab);
      onSubTabHandled?.();
    }
  }, [requestedSubTab, onSubTabHandled]);

  // Overview
  const [overview, setOverview] = useState<StudioOverviewResponse | null>(null);
  const [, setOverviewLoading] = useState(false);
  const [, setOverviewError] = useState<string | null>(null);

  // Materials
  const [materials, setMaterials] = useState<StudioMaterialsResponse | null>(null);
  const [materialsLoading, setMaterialsLoading] = useState(false);
  const [materialsError, setMaterialsError] = useState<string | null>(null);
  const [matCategory, setMatCategory] = useState("");
  const [matSearch, setMatSearch] = useState("");
  const [matSort, setMatSort] = useState("price_desc");

  // Uniques
  const [uniques, setUniques] = useState<StudioUniquesResponse | null>(null);
  const [uniquesLoading, setUniquesLoading] = useState(false);
  const [uniquesError, setUniquesError] = useState<string | null>(null);
  const [uniqCategory, setUniqCategory] = useState("");
  const [uniqSearch, setUniqSearch] = useState("");
  const [uniqSort, setUniqSort] = useState("price_desc");

  // Crafts
  const [crafts, setCrafts] = useState<StudioCraftsResponse | null>(null);
  const [craftsLoading, setCraftsLoading] = useState(false);
  const [craftsError, setCraftsError] = useState<string | null>(null);
  const [craftSort, setCraftSort] = useState("profit_desc");
  const [craftCategory, setCraftCategory] = useState("");
  const [craftSearch, setCraftSearch] = useState("");
  const [deterministicOnly, setDeterministicOnly] = useState(false);
  const [profitableOnly, setProfitableOnly] = useState(false);
  const [highLiqOnly, setHighLiqOnly] = useState(false);
  const [watchedOnly, setWatchedOnly] = useState(false);
  const [craftBatch, setCraftBatch] = useState(1);
  const [craftBudgetDiv, setCraftBudgetDiv] = useState(0);
  const [spreadRate, setSpreadRate] = useState(0);
  const [craftRefresh, setCraftRefresh] = useState(0);
  const [showCustomForm, setShowCustomForm] = useState(false);
  const [customName, setCustomName] = useState("");
  const [customCat, setCustomCat] = useState("Custom");
  const [customIn1, setCustomIn1] = useState("Exalted Orb");
  const [customIn1Qty, setCustomIn1Qty] = useState(10);
  const [customIn1Price, setCustomIn1Price] = useState(1);
  const [customOut1, setCustomOut1] = useState("Finished Item");
  const [customOut1Val, setCustomOut1Val] = useState(25);
  const [coachSampleReq, setCoachSampleReq] = useState<string | null>(null);
  const [coachDirectText, setCoachDirectText] = useState<string | null>(null);
  const [pinnedMaterials, setPinnedMaterials] = useState<string[]>(() =>
    loadJson<string[]>(STORAGE_KEYS.pinnedMaterials, [
      "Divine Orb",
      "Exalted Orb",
      "Chaos Orb",
      "Omen of Whittling",
      "Perfect Exalted Orb",
    ])
  );
  const [qpcInput, setQpcInput] = useState("");
  const [qpcRawText, setQpcRawText] = useState("");
  const [qpcLoading, setQpcLoading] = useState(false);
  const [qpcResult, setQpcResult] = useState<QuickPriceCheckResponse | null>(null);
  const [qpcError, setQpcError] = useState<string | null>(null);

  const togglePinMaterial = (name: string) => {
    setPinnedMaterials((prev) => {
      const next = prev.includes(name) ? prev.filter((x) => x !== name) : [...prev, name];
      saveJson(STORAGE_KEYS.pinnedMaterials, next);
      return next;
    });
  };

  const runQuickPriceCheck = async (rawText: string) => {
    const trimmed = rawText.trim();
    if (!trimmed) return;
    setQpcRawText(trimmed);
    setQpcLoading(true);
    setQpcError(null);
    try {
      const res = await quickPriceCheck(trimmed);
      setQpcResult(res);
    } catch (err) {
      setQpcError(err instanceof Error ? err.message : "Price check failed");
    } finally {
      setQpcLoading(false);
    }
  };

  const handlePasteAndCheck = async () => {
    try {
      const clip = await navigator.clipboard.readText();
      if (clip && clip.trim()) {
        setQpcInput(clip.trim().split("\n")[0]);
        await runQuickPriceCheck(clip.trim());
        return;
      }
    } catch {
      // Clipboard API unavailable — fall back to input box
    }
    if (qpcInput.trim()) {
      await runQuickPriceCheck(qpcInput.trim());
    }
  };

  const renderQuickPriceCheckBar = () => (
    <div className="qpc-wrap">
      <div className="qpc-bar">
        <Search size={14} className="qpc-icon" aria-hidden />
        <input
          type="text"
          className="qpc-input"
          placeholder="Quick Price Check: type currency/unique or paste PoE 2 item (Ctrl+V)…"
          value={qpcInput}
          onChange={(e) => setQpcInput(e.target.value)}
          onPaste={(e) => {
            const pasted = e.clipboardData.getData("text");
            if (pasted && pasted.includes("\n")) {
              e.preventDefault();
              setQpcInput(pasted.trim().split("\n").slice(0, 3).join(" · "));
              void runQuickPriceCheck(pasted);
            }
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void runQuickPriceCheck(qpcInput);
            }
          }}
        />
        <button
          type="button"
          className="qpc-btn"
          onClick={() => void handlePasteAndCheck()}
          disabled={qpcLoading}
          title="Read from clipboard and price check immediately"
        >
          <ClipboardPaste size={13} aria-hidden />
          <span>Paste &amp; Check</span>
        </button>
        <button
          type="button"
          className="qpc-btn primary"
          onClick={() => void runQuickPriceCheck(qpcInput)}
          disabled={qpcLoading || !qpcInput.trim()}
        >
          {qpcLoading ? <Loader2 size={13} className="studio-spin" /> : <span>Check</span>}
        </button>
      </div>
      {qpcError && <div className="qpc-error">{qpcError}</div>}
      {qpcResult && (
        <div className="qpc-result-card">
          <div className="qpc-result-main">
            {qpcResult.icon && <GameIcon src={qpcResult.icon} alt={qpcResult.name} size="md" />}
            <div className="qpc-result-info">
              <div className="qpc-result-title-row">
                <strong>{qpcResult.name}</strong>
                {qpcResult.category && <span className="studio-cat-badge">{qpcResult.category}</span>}
                {qpcResult.corrupted && <span className="studio-warning-chip">Corrupted</span>}
              </div>
              {qpcResult.base_type && <span className="qpc-sub">{qpcResult.base_type}</span>}
              {qpcResult.note && <span className="qpc-note">{qpcResult.note}</span>}
            </div>
            <div className="qpc-result-price">
              {qpcResult.found && qpcResult.kind !== "rare_item" ? (
                <>
                  <span className="qpc-price-hero">{formatPrice(qpcResult.price_ex, qpcResult.price_div)}</span>
                  <span className="qpc-price-sub">
                    {Math.round(qpcResult.price_ex)} ex
                    {qpcResult.listing_count != null ? ` · ${qpcResult.listing_count} listings` : ""}
                    {qpcResult.change_pct !== 0
                      ? ` · ${qpcResult.change_pct > 0 ? "+" : ""}${qpcResult.change_pct.toFixed(1)}%`
                      : ""}
                  </span>
                </>
              ) : !qpcResult.found ? (
                <span className="qpc-price-sub">Not found</span>
              ) : null}
            </div>
            {qpcResult.can_open_coach && qpcRawText && (
              <button
                type="button"
                className="coach-bridge-btn"
                onClick={() => {
                  setCoachDirectText(qpcRawText);
                  setActiveTab("coach");
                }}
              >
                <Wrench size={13} aria-hidden />
                <span>Open in Craft Coach →</span>
              </button>
            )}
            <button
              type="button"
              className="qpc-close"
              onClick={() => setQpcResult(null)}
              aria-label="Dismiss price check result"
            >
              <X size={14} aria-hidden />
            </button>
          </div>
        </div>
      )}
    </div>
  );
  const [expandedCrafts, setExpandedCrafts] = useState<Record<string, boolean>>({});
  const [feeRate, setFeeRate] = useState(2);

  // Atlas
  const [atlas, setAtlas] = useState<StudioAtlasResponse | null>(null);
  const [atlasLoading, setAtlasLoading] = useState(false);
  const [atlasError, setAtlasError] = useState<string | null>(null);
  const [mapsPerHour, setMapsPerHour] = useState(12);
  const [tabletTier, setTabletTier] = useState<"alch_go" | "mid" | "juiced">("mid");
  const [completionRate, setCompletionRate] = useState(100);
  const [budgetDiv, setBudgetDiv] = useState(0);
  const [useLivePace, setUseLivePace] = useState(false);
  const [expandedAtlas, setExpandedAtlas] = useState<Record<string, boolean>>({});
  const [showHybrid, setShowHybrid] = useState(false);
  const [hybridMechanics, setHybridMechanics] = useState<string[]>(["breach", "delirium"]);
  const [towerOverlaps, setTowerOverlaps] = useState(2);
  const [hybridPlan, setHybridPlan] = useState<HybridAtlasResponse | null>(null);
  const [farmSession, setFarmSession] = useState<AtlasSessionSummary | null>(null);

  // Fetch overview
  useEffect(() => {
    let cancelled = false;
    setOverviewLoading(true);
    setOverviewError(null);
    fetchStudioOverview()
      .then((data) => {
        if (!cancelled) setOverview(data);
      })
      .catch((err: Error) => {
        if (!cancelled) setOverviewError(err.message);
      })
      .finally(() => {
        if (!cancelled) setOverviewLoading(false);
      });
    return () => { cancelled = true; };
  }, [refreshToken]);

  // Fetch materials
  useEffect(() => {
    let cancelled = false;
    setMaterialsLoading(true);
    setMaterialsError(null);
    fetchStudioMaterials({
      category: matCategory || undefined,
      q: matSearch || undefined,
      sort_by: matSort,
    })
      .then((data) => {
        if (!cancelled) setMaterials(data);
      })
      .catch((err: Error) => {
        if (!cancelled) setMaterialsError(err.message);
      })
      .finally(() => {
        if (!cancelled) setMaterialsLoading(false);
      });
    return () => { cancelled = true; };
  }, [matCategory, matSearch, matSort, refreshToken]);

  // Fetch uniques
  useEffect(() => {
    let cancelled = false;
    setUniquesLoading(true);
    setUniquesError(null);
    fetchStudioUniques({
      category: uniqCategory || undefined,
      q: uniqSearch || undefined,
      sort_by: uniqSort,
    })
      .then((data) => {
        if (!cancelled) setUniques(data);
      })
      .catch((err: Error) => {
        if (!cancelled) setUniquesError(err.message);
      })
      .finally(() => {
        if (!cancelled) setUniquesLoading(false);
      });
    return () => { cancelled = true; };
  }, [uniqCategory, uniqSearch, uniqSort, refreshToken]);

  // Fetch crafts
  useEffect(() => {
    let cancelled = false;
    setCraftsLoading(true);
    setCraftsError(null);
    fetchStudioCrafts({
      fee_rate: Math.min(0.5, Math.max(0, feeRate / 100)),
      spread_rate: Math.min(0.3, Math.max(0, spreadRate / 100)),
      batch_size: craftBatch,
      budget_div: craftBudgetDiv,
      sort_by: craftSort,
    })
      .then((data) => {
        if (!cancelled) setCrafts(data);
      })
      .catch((err: Error) => {
        if (!cancelled) setCraftsError(err.message);
      })
      .finally(() => {
        if (!cancelled) setCraftsLoading(false);
      });
    return () => { cancelled = true; };
  }, [craftSort, feeRate, spreadRate, craftBatch, craftBudgetDiv, craftRefresh, refreshToken]);

  async function handleToggleWatch(routeId: string) {
    try {
      await toggleCraftWatchlist({ route_id: routeId, min_roi_pct: 10 });
      setCraftRefresh((v) => v + 1);
    } catch { /* silent */ }
  }

  async function handleCreateCustom(e: React.FormEvent) {
    e.preventDefault();
    if (!customName.trim()) return;
    try {
      await createCustomCraft({
        name: customName.trim(),
        category: customCat,
        inputs: [{ name: customIn1.trim() || "Exalted Orb", qty: Number(customIn1Qty) || 1, price_ex: Number(customIn1Price) || 1 }],
        outcomes: [{ name: customOut1.trim() || "Result", prob: 1.0, value_ex: Number(customOut1Val) || 0 }],
        cycle_sec: 15,
      });
      setCustomName("");
      setShowCustomForm(false);
      setCraftRefresh((v) => v + 1);
    } catch { /* silent */ }
  }

  async function handleDeleteCustom(routeId: string) {
    try {
      await deleteCustomCraft(routeId);
      setCraftRefresh((v) => v + 1);
    } catch { /* silent */ }
  }

  // Fetch atlas
  useEffect(() => {
    let cancelled = false;
    setAtlasLoading(true);
    setAtlasError(null);
    fetchAtlasProfit({
      maps_per_hour: mapsPerHour,
      tablet_tier: tabletTier,
      completion_rate: completionRate,
      budget_div: budgetDiv,
      use_live_pace: useLivePace,
    })
      .then((data) => {
        if (!cancelled) setAtlas(data);
      })
      .catch((err: Error) => {
        if (!cancelled) setAtlasError(err.message);
      })
      .finally(() => {
        if (!cancelled) setAtlasLoading(false);
      });
    return () => { cancelled = true; };
  }, [mapsPerHour, tabletTier, completionRate, budgetDiv, useLivePace, refreshToken]);

  // Fetch hybrid tower plan when open
  useEffect(() => {
    if (!showHybrid) return;
    let cancelled = false;
    computeHybridAtlas({
      mechanics: hybridMechanics,
      tower_overlaps: towerOverlaps,
      maps_per_hour: mapsPerHour,
      completion_rate: completionRate,
    })
      .then((d) => { if (!cancelled) setHybridPlan(d); })
      .catch(() => { /* silent */ });
    return () => { cancelled = true; };
  }, [showHybrid, hybridMechanics, towerOverlaps, mapsPerHour, completionRate, refreshToken]);

  // Fetch farm session status when atlas tab opens
  useEffect(() => {
    if (activeTab !== "atlas") return;
    fetchAtlasSession().then(setFarmSession).catch(() => {});
  }, [activeTab, refreshToken]);

  function toggleHybridMechanic(id: string) {
    setHybridMechanics((prev) => {
      if (prev.includes(id)) {
        return prev.length > 1 ? prev.filter((x) => x !== id) : prev;
      }
      return prev.length >= 3 ? [...prev.slice(1), id] : [...prev, id];
    });
  }

  async function handleStartSession(s: StudioAtlasStrategy) {
    try {
      const sum = await startAtlasSession({
        strategy_id: s.id,
        strategy_name: s.name,
        expected_div_hr: s.div_per_hour,
      });
      setFarmSession(sum);
    } catch { /* silent */ }
  }

  async function handleLogDrop(name: string, qty: number, unitEx?: number) {
    try {
      const sum = await logAtlasDrop({ name, qty, unit_ex: unitEx });
      setFarmSession(sum);
    } catch { /* silent */ }
  }

  async function handleLogMap() {
    try {
      const sum = await logAtlasMap(1);
      setFarmSession(sum);
    } catch { /* silent */ }
  }

  async function handleStopSession() {
    try {
      const sum = await stopAtlasSession();
      setFarmSession(sum);
    } catch { /* silent */ }
  }

  const categories = overview?.category_summary?.map((c) => c.category) ?? [];
  const _matCategories = materials?.categories ?? [];
  void _matCategories;
  const uniqCategories = uniques?.categories ?? [];

  return (
    <div className="studio-shell">
      {/* ─── Top Hero Bar ─── */}
      <div className="studio-hero">
        <div className="studio-hero-left">
          {overview && (
            <span className="studio-league-badge">{overview.league}</span>
          )}
          <h1 className="studio-hero-title">
            <Sparkles size={20} />
            Live Economy &amp; Craft Studio
          </h1>
          {overview && (
            <span className="studio-hero-counts">
              {overview.counts.materials} materials · {overview.counts.uniques} uniques
            </span>
          )}
        </div>

        <div className="studio-hero-center">
          {overview && (
            <>
              <span className="studio-rate-pill">
                1 Div = {Math.round(overview.rates.ex_per_div)} ex
              </span>
              <span className="studio-rate-pill">
                1 Div = {overview.rates.chaos_per_div.toFixed(1)} c
              </span>
              <span className="studio-rate-pill">
                1 c = {overview.rates.ex_per_chaos.toFixed(1)} ex
              </span>
            </>
          )}
        </div>

        <div className="studio-hero-right">
          <div className="studio-subtabs">
            {SUB_TABS.map((t) => (
              <button
                key={t.key}
                className={`studio-subtab-btn ${activeTab === t.key ? "active" : ""}`}
                onClick={() => setActiveTab(t.key)}
              >
                {t.label}
              </button>
            ))}
          </div>
          <button className="studio-sync-btn" onClick={onSync} disabled={syncing}>
            {syncing ? <Loader2 size={16} className="studio-spin" /> : <RefreshCw size={16} />}
            Sync
          </button>
        </div>
      </div>

      {/* ─── Sub-Tab Content ─── */}
      <div className="studio-content">
        {/* ====== TAB 1: Rates & Materials ====== */}
        {activeTab === "rates" && (
          <div className="studio-tab-panel">
            {renderQuickPriceCheckBar()}

            {/* Pinned Watchlist Strip */}
            {pinnedMaterials.length > 0 && (() => {
              const allKnown = new Map<string, { name: string; price_ex: number; price_div: number; icon: string | null }>();
              for (const h of overview?.highlights || []) {
                allKnown.set(h.name, { name: h.name, price_ex: h.price_ex, price_div: h.price_div, icon: h.icon ?? null });
              }
              for (const m of materials?.items || []) {
                allKnown.set(m.name, { name: m.name, price_ex: m.price_ex, price_div: m.price_div, icon: m.icon ?? null });
              }
              const pinnedCards = pinnedMaterials.map((n) => allKnown.get(n)).filter(Boolean) as Array<{ name: string; price_ex: number; price_div: number; icon: string | null }>;
              return pinnedCards.length > 0 ? (
                <div className="studio-pinned-strip" aria-label="Pinned Watchlist">
                  <span className="studio-pinned-label">
                    <Star size={12} aria-hidden /> Pinned
                  </span>
                  {pinnedCards.map((p) => (
                    <div key={p.name} className="studio-pinned-chip">
                      <GameIcon src={p.icon} alt={p.name} size="xs" frame="none" />
                      <span className="studio-pinned-name">{p.name}</span>
                      <strong className="studio-pinned-price">{formatPrice(p.price_ex, p.price_div)}</strong>
                      <button
                        type="button"
                        className="studio-pinned-unpin"
                        onClick={() => togglePinMaterial(p.name)}
                        title={`Unpin ${p.name}`}
                        aria-label={`Unpin ${p.name}`}
                      >
                        <X size={10} aria-hidden />
                      </button>
                    </div>
                  ))}
                </div>
              ) : null;
            })()}

            {/* Highlights Strip */}
            {overview && overview.highlights.length > 0 && (
              <div className="studio-highlights-strip">
                {overview.highlights.map((h) => (
                  <div key={h.name} className="studio-highlight-card">
                    <GameIcon src={h.icon} alt={h.name} size="md" />
                    <span className="studio-highlight-name">{h.name}</span>
                    <span className="studio-highlight-price">
                      {formatPrice(h.price_ex, h.price_div)}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {/* Category Pills + Search + Sort */}
            <div className="studio-controls-row">
              <div className="studio-category-pills">
                <button
                  className={`studio-cat-pill ${matCategory === "" ? "active" : ""}`}
                  onClick={() => setMatCategory("")}
                >
                  All
                </button>
                {categories.map((c) => (
                  <button
                    key={c}
                    className={`studio-cat-pill ${matCategory === c ? "active" : ""}`}
                    onClick={() => setMatCategory(c)}
                  >
                    {c}
                  </button>
                ))}
              </div>
              <div className="studio-search-box">
                <Search size={14} />
                <input
                  type="text"
                  placeholder="Search materials…"
                  value={matSearch}
                  onChange={(e) => setMatSearch(e.target.value)}
                />
              </div>
              <div className="studio-sort-select">
                <ArrowUpDown size={14} />
                <select value={matSort} onChange={(e) => setMatSort(e.target.value)}>
                  {SORT_OPTIONS_MATERIALS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Materials Table */}
            {materialsError && <div className="studio-error">{materialsError}</div>}
            {materialsLoading && (
              <div className="studio-loading"><Loader2 size={24} className="studio-spin" /></div>
            )}
            {materials && (
              <div className="studio-glass-table">
                <table>
                  <thead>
                    <tr>
                      <th style={{ width: 32 }}></th>
                      <th></th>
                      <th>Name</th>
                      <th>Category</th>
                      <th>Exalt</th>
                      <th>Divine</th>
                    </tr>
                  </thead>
                  <tbody>
                    {materials.items.map((item: StudioMaterialItem) => {
                      const isPinned = pinnedMaterials.includes(item.name);
                      return (
                        <tr key={item.name}>
                          <td>
                            <button
                              type="button"
                              className={`studio-pin-btn${isPinned ? " pinned" : ""}`}
                              onClick={() => togglePinMaterial(item.name)}
                              title={isPinned ? `Unpin ${item.name}` : `Pin ${item.name} to top`}
                              aria-label={isPinned ? `Unpin ${item.name}` : `Pin ${item.name}`}
                            >
                              <Star size={13} fill={isPinned ? "currentColor" : "none"} aria-hidden />
                            </button>
                          </td>
                          <td><GameIcon src={item.icon} alt={item.name} size="sm" /></td>
                          <td className="studio-item-name">
                            <span>{item.name}</span>{" "}
                            <a href={poe2dbUrl(item.name)} target="_blank" rel="noreferrer" className="poe2db-link">
                              PoE2DB ↗
                            </a>
                          </td>
                          <td><span className="studio-cat-badge">{item.category}</span></td>
                          <td className="studio-price-ex">{Math.round(item.price_ex)}</td>
                          <td className="studio-price-div">{item.price_div.toFixed(2)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* ====== TAB 2: Craft Scanner ====== */}
        {activeTab === "crafts" && (
          <div className="studio-tab-panel">
            <div className="studio-controls-row">
              <div className="studio-category-pills">
                {["", "Breach", "Delirium", "Runes", "UncutGems", "Essences", "Ritual", "UniqueChase", "Custom"].map((cat) => (
                  <button
                    key={cat || "all"}
                    className={`studio-cat-pill ${craftCategory === cat ? "active" : ""}`}
                    onClick={() => setCraftCategory(cat)}
                  >
                    {cat || "All"}
                  </button>
                ))}
                <button
                  type="button"
                  className={`studio-cat-pill studio-verified-toggle ${deterministicOnly ? "active" : ""}`}
                  onClick={() => setDeterministicOnly((v) => !v)}
                  title="Show only 100% deterministic arbitrage routes"
                >
                  Verified Only (100%)
                </button>
                <button
                  type="button"
                  className={`studio-cat-pill ${profitableOnly ? "active" : ""}`}
                  onClick={() => setProfitableOnly((v) => !v)}
                >
                  Profitable Only
                </button>
                <button
                  type="button"
                  className={`studio-cat-pill ${highLiqOnly ? "active" : ""}`}
                  onClick={() => setHighLiqOnly((v) => !v)}
                >
                  High Liquidity
                </button>
                <button
                  type="button"
                  className={`studio-cat-pill ${watchedOnly ? "active" : ""}`}
                  onClick={() => setWatchedOnly((v) => !v)}
                >
                  ★ Watchlist
                </button>
              </div>
            </div>

            <div className="studio-controls-row">
              <div className="studio-search-box">
                <Search size={14} />
                <input
                  type="text"
                  placeholder="Search craft routes…"
                  value={craftSearch}
                  onChange={(e) => setCraftSearch(e.target.value)}
                />
              </div>
              <div className="studio-sort-select">
                <ArrowUpDown size={14} />
                <select value={craftSort} onChange={(e) => setCraftSort(e.target.value)}>
                  {SORT_OPTIONS_CRAFTS.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
              <div className="studio-tier-pills">
                {[1, 10, 50].map((b) => (
                  <button
                    key={b}
                    type="button"
                    className={`studio-tier-pill ${craftBudgetDiv === 0 && craftBatch === b ? "active" : ""}`}
                    onClick={() => { setCraftBudgetDiv(0); setCraftBatch(b); }}
                  >
                    ×{b}
                  </button>
                ))}
                {[5, 20].map((bd) => (
                  <button
                    key={`bd-${bd}`}
                    type="button"
                    className={`studio-tier-pill ${craftBudgetDiv === bd ? "active" : ""}`}
                    onClick={() => setCraftBudgetDiv(bd)}
                  >
                    {bd} div
                  </button>
                ))}
              </div>
              <label className="studio-fee-input">
                Fee %
                <input
                  type="number"
                  min={0}
                  max={50}
                  value={feeRate}
                  onChange={(e) => setFeeRate(Number(e.target.value))}
                />
              </label>
              <label className="studio-fee-input">
                Spread %
                <input
                  type="number"
                  min={0}
                  max={30}
                  value={spreadRate}
                  onChange={(e) => setSpreadRate(Number(e.target.value))}
                />
              </label>
              <button
                type="button"
                className={`studio-cat-pill studio-verified-toggle ${showCustomForm ? "active" : ""}`}
                onClick={() => setShowCustomForm((v) => !v)}
              >
                + Custom Recipe
              </button>
            </div>

            {showCustomForm && (
              <form className="studio-custom-form" onSubmit={handleCreateCustom}>
                <input placeholder="Recipe Name (e.g. Bulk Splinter Flip)" value={customName} onChange={(e) => setCustomName(e.target.value)} required />
                <input placeholder="Category" value={customCat} onChange={(e) => setCustomCat(e.target.value)} style={{ width: 95 }} />
                <input placeholder="Input Name" value={customIn1} onChange={(e) => setCustomIn1(e.target.value)} />
                <input type="number" step="0.1" placeholder="Qty" value={customIn1Qty} onChange={(e) => setCustomIn1Qty(Number(e.target.value))} style={{ width: 70 }} />
                <input type="number" step="0.1" placeholder="Unit ex" value={customIn1Price} onChange={(e) => setCustomIn1Price(Number(e.target.value))} style={{ width: 75 }} />
                <input placeholder="Outcome Name" value={customOut1} onChange={(e) => setCustomOut1(e.target.value)} />
                <input type="number" step="0.1" placeholder="Sell ex" value={customOut1Val} onChange={(e) => setCustomOut1Val(Number(e.target.value))} style={{ width: 80 }} />
                <button type="submit" className="coach-bridge-btn">Save Recipe</button>
              </form>
            )}

            {crafts?.alerts && crafts.alerts.length > 0 && (
              <div className="studio-alert-banner">
                <Sparkles size={14} />
                <span><strong>Watchlist Alerts:</strong></span>
                {crafts.alerts.map((al) => (
                  <span key={al.id} className="studio-verdict-pill studio-verdict-profit">
                    ★ {al.name}: +{al.roi_pct.toFixed(1)}% ({al.div_per_hour.toFixed(1)} div/hr)
                  </span>
                ))}
              </div>
            )}

            {craftsError && <div className="studio-error">{craftsError}</div>}
            {craftsLoading && (
              <div className="studio-loading"><Loader2 size={24} className="studio-spin" /></div>
            )}
            {crafts && (
              <div className="studio-craft-grid">
                {crafts.items
                  .filter(
                    (r) =>
                      (!deterministicOnly || r.verification_tier === "deterministic") &&
                      (!profitableOnly || Number(r.net_profit_ex ?? 0) > 0) &&
                      (!highLiqOnly || r.liquidity_tier === "High") &&
                      (!watchedOnly || Boolean(r.watched)) &&
                      (!craftCategory || r.category === craftCategory) &&
                      (!craftSearch.trim() ||
                        r.name.toLowerCase().includes(craftSearch.toLowerCase()) ||
                        r.inputs.some((i) => i.name.toLowerCase().includes(craftSearch.toLowerCase())))
                  )
                  .map((route: StudioCraftRoute) => {
                    const costEx = Number(route.total_cost_ex ?? 0);
                    const evEx = Number(route.expected_value_ex ?? 0);
                    const netEx = Number(route.net_profit_ex ?? 0);
                    const roi = Number(route.roi_pct ?? 0);
                    const maxBar = Math.max(costEx, evEx, 1);
                    const costPct = Math.min(100, (costEx / maxBar) * 100);
                    const evPct = Math.min(100, (evEx / maxBar) * 100);
                    const isOpen = Boolean(expandedCrafts[route.id]);
                    const tier = route.verification_tier ?? "estimate";
                    const tierLabel =
                      tier === "deterministic"
                        ? "Verified 100%"
                        : tier === "empirical"
                          ? "Empirical Odds"
                          : "Market Est.";
                    const verdict = route.verdict ?? (roi >= 3 ? "PROFITABLE" : roi >= -3 ? "BREAK-EVEN" : "LOSS — BUY INSTEAD");
                    const verdictClass =
                      verdict === "PROFITABLE"
                        ? "studio-verdict-profit"
                        : verdict === "BREAK-EVEN"
                          ? "studio-verdict-even"
                          : "studio-verdict-loss";
                    const verdictShort = verdict === "LOSS — BUY INSTEAD" ? "BUY INSTEAD" : verdict;
                    const breakEvenEx = route.break_even_ex;
                    const attempts = Number(route.expected_attempts ?? 1);
                    const totalInvEx = Number(route.total_investment_ex ?? costEx);
                    const exPerDiv = overview?.rates?.ex_per_div || 360;
                    const liq = (route.liquidity_tier || "Medium").toLowerCase();

                    return (
                      <div key={route.id} className="studio-craft-card">
                        <div className="studio-craft-card-header">
                          <div className="studio-craft-title-row">
                            <GameIcon src={route.inputs[0]?.icon ?? undefined} alt={route.name} size="sm" frame="glass" />
                            <span className="studio-craft-name" title={route.name}>{route.name}</span>
                            <button
                              type="button"
                              className={`studio-watch-btn ${route.watched ? "active" : ""}`}
                              onClick={() => handleToggleWatch(route.id)}
                              title={route.watched ? "Remove from Watchlist" : "Add to Watchlist (alert when ROI >= 10%)"}
                            >
                              {route.watched ? "★" : "☆"}
                            </button>
                            {route.is_custom && (
                              <button
                                type="button"
                                className="studio-watch-btn studio-negative"
                                onClick={() => handleDeleteCustom(route.id)}
                                title="Delete custom recipe"
                              >
                                ×
                              </button>
                            )}
                          </div>
                          <div className="studio-craft-badges-row">
                            <span className={`studio-tier-pill studio-tier-${tier}`}>
                              {tierLabel}
                            </span>
                            <span className={`studio-verdict-pill ${verdictClass}`}>
                              {verdictShort}
                            </span>
                            <span className={`studio-liq-pill studio-liq-${liq}`}>
                              {route.liquidity_tier || "Med"} Liq
                            </span>
                            {route.div_per_hour != null && (
                              <span className="studio-breakeven-pill">
                                {route.div_per_hour >= 0 ? "+" : ""}{route.div_per_hour.toFixed(1)} div/hr
                              </span>
                            )}
                            <span className={`studio-risk-pill ${riskColor(route.risk_level)}`}>
                              {route.risk_level}
                            </span>
                          </div>
                        </div>

                        <div className="studio-craft-inputs">
                          <span className="studio-io-label">Inputs:</span>
                          {route.inputs.map((inp, i) => (
                            <span key={i} className="studio-io-chip studio-io-chip-icon">
                              <GameIcon src={inp.icon ?? undefined} alt={inp.name} size="xs" frame="none" />
                              {inp.qty ? `${inp.qty}× ` : ""}{inp.name}
                              {inp.price_ex != null && ` (${inp.price_ex >= 10 ? Math.round(inp.price_ex) : inp.price_ex.toFixed(2)} ex)`}
                            </span>
                          ))}
                        </div>

                        <div className="studio-craft-outcomes">
                          <span className="studio-io-label">Outcomes:</span>
                          {route.outcomes.map((out, i) => (
                            <span key={i} className="studio-io-chip studio-io-chip-icon">
                              <GameIcon src={out.icon ?? undefined} alt={out.name} size="xs" frame="none" />
                              {out.name}
                              {out.prob != null && ` (${out.prob >= 0.01 ? (out.prob * 100).toFixed(1) : (out.prob * 100).toFixed(2)}%)`}
                              {out.value_ex != null && ` → ${out.value_ex >= 10 ? Math.round(out.value_ex) : out.value_ex.toFixed(2)} ex`}
                            </span>
                          ))}
                        </div>

                        <div className="studio-alva-limits">
                          <span>Max Buy ({route.inputs[0]?.name || "Input"}): <strong>{Number(route.max_buy_ex ?? 0) >= 10 ? Math.round(Number(route.max_buy_ex)) : Number(route.max_buy_ex ?? 0).toFixed(2)} ex</strong></span>
                          <span>Min Sell: <strong>{Number(route.min_sell_ex ?? breakEvenEx ?? 0) >= 10 ? Math.round(Number(route.min_sell_ex ?? breakEvenEx ?? 0)) : Number(route.min_sell_ex ?? breakEvenEx ?? 0).toFixed(2)} ex</strong></span>
                          {(Number(route.batch_runs ?? 1) > 1 || Number(route.zero_hit_risk_pct ?? 0) > 0) && (
                            <span className="studio-batch-chip">
                              ×{route.batch_runs ?? 1}: {(route.batch_net_profit_div ?? 0) >= 0 ? "+" : ""}{Number(route.batch_net_profit_div ?? 0).toFixed(2)} div (~{route.batch_minutes ?? 0}m)
                            </span>
                          )}
                          {Number(route.zero_hit_risk_pct ?? 0) > 0 && (
                            <span className="studio-warning-chip">
                              0-Hit Risk: {Number(route.zero_hit_risk_pct).toFixed(1)}%
                            </span>
                          )}
                        </div>

                        <div className="studio-craft-bar-wrap" aria-label="Cost vs Expected Value">
                          <div className="studio-craft-bar-row">
                            <span className="studio-craft-bar-label">Cost</span>
                            <div className="studio-craft-bar-track">
                              <div className="studio-craft-bar-fill cost" style={{ width: `${costPct}%` }} />
                            </div>
                            <span className="studio-craft-bar-val">{costEx >= 10 ? Math.round(costEx) : costEx.toFixed(2)} ex</span>
                          </div>
                          <div className="studio-craft-bar-row">
                            <span className="studio-craft-bar-label">EV</span>
                            <div className="studio-craft-bar-track">
                              <div className={`studio-craft-bar-fill ${netEx >= 0 ? "ev-pos" : "ev-neg"}`} style={{ width: `${evPct}%` }} />
                            </div>
                            <span className="studio-craft-bar-val">{evEx >= 10 ? Math.round(evEx) : evEx.toFixed(2)} ex</span>
                          </div>
                        </div>

                        <div className="studio-craft-metrics">
                          <span className={`studio-metric ${netEx >= 0 ? "studio-positive" : "studio-negative"}`}>
                            Net Profit: <strong>{netEx >= 0 ? "+" : ""}{netEx >= 10 || netEx <= -10 ? Math.round(netEx) : netEx.toFixed(2)} ex</strong> / <strong>{Number(route.net_profit_div ?? 0).toFixed(2)} div</strong>
                          </span>
                          <span className="studio-roi-badge">
                            <Zap size={12} />
                            ROI {roi >= 0 ? "+" : ""}{roi.toFixed(1)}%
                          </span>
                          {breakEvenEx != null && breakEvenEx > 0 && (
                            <span className="studio-breakeven-pill">
                              Break-Even: {breakEvenEx >= 10 ? Math.round(breakEvenEx).toLocaleString() : breakEvenEx.toFixed(2)} ex
                            </span>
                          )}
                          {attempts > 1 && (
                            <span className="studio-attempts-pill">
                              ~{Math.round(attempts).toLocaleString()} tries · {(totalInvEx / exPerDiv).toFixed(1)} div
                            </span>
                          )}
                          {(route.steps?.length || route.math_note) && (
                            <button
                              type="button"
                              className="studio-steps-toggle"
                              onClick={() => setExpandedCrafts((prev) => ({ ...prev, [route.id]: !prev[route.id] }))}
                            >
                              {isOpen ? "Hide Steps ▴" : "How to Craft & Math ▾"}
                            </button>
                          )}
                        </div>

                        {isOpen && (route.steps?.length || route.math_note || route.data_source) && (
                          <div className="studio-craft-steps">
                            {route.steps && route.steps.length > 0 && (
                              <ol className="studio-craft-steps-list">
                                {route.steps.map((st, idx) => (
                                  <li key={idx}>{st}</li>
                                ))}
                              </ol>
                            )}
                            {route.math_note && (
                              <div className="studio-craft-math-note">{route.math_note}</div>
                            )}
                            {(route.atlas_farm_link || route.coach_sample_id) && (
                              <div className="studio-synergy-row">
                                {route.atlas_farm_link && (
                                  <button
                                    type="button"
                                    className="coach-bridge-btn"
                                    onClick={() => setActiveTab("atlas")}
                                  >
                                    {route.atlas_farm_link.label} →
                                  </button>
                                )}
                                {route.coach_sample_id && (
                                  <button
                                    type="button"
                                    className="coach-pill"
                                    onClick={() => {
                                      setCoachSampleReq(route.coach_sample_id!);
                                      setActiveTab("coach");
                                    }}
                                  >
                                    Test in Craft Coach →
                                  </button>
                                )}
                              </div>
                            )}
                            {route.data_source && (
                              <div className="studio-craft-source">Source: {route.data_source}</div>
                            )}
                          </div>
                        )}

                        {route.warnings && route.warnings.length > 0 && (
                          <div className="studio-craft-warnings">
                            {route.warnings.map((w, i) => (
                              <span key={i} className="studio-warning-chip">
                                <Flame size={12} /> {w}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
              </div>
            )}
          </div>
        )}

        {/* ====== TAB 2B: Interactive Item Craft Coach ====== */}
        {activeTab === "coach" && (
          <div className="studio-tab-panel">
            <ItemCraftCoachPanel
              onNavigateTab={(tab) => setActiveTab(tab)}
              requestedSampleId={coachSampleReq}
              onSampleConsumed={() => setCoachSampleReq(null)}
              requestedItemText={coachDirectText || requestedCoachItemText}
              onItemTextConsumed={() => {
                setCoachDirectText(null);
                onCoachItemConsumed?.();
              }}
            />
          </div>
        )}

        {/* ====== TAB 3: Item Market ====== */}
        {activeTab === "market" && (
          <div className="studio-tab-panel">
            {renderQuickPriceCheckBar()}
            <div className="studio-controls-row">
              <div className="studio-category-pills">
                <button
                  className={`studio-cat-pill ${uniqCategory === "" ? "active" : ""}`}
                  onClick={() => setUniqCategory("")}
                >
                  All
                </button>
                {uniqCategories.map((c) => (
                  <button
                    key={c}
                    className={`studio-cat-pill ${uniqCategory === c ? "active" : ""}`}
                    onClick={() => setUniqCategory(c)}
                  >
                    {c}
                  </button>
                ))}
              </div>
              <div className="studio-search-box">
                <Search size={14} />
                <input
                  type="text"
                  placeholder="Search uniques…"
                  value={uniqSearch}
                  onChange={(e) => setUniqSearch(e.target.value)}
                />
              </div>
              <div className="studio-sort-select">
                <ArrowUpDown size={14} />
                <select value={uniqSort} onChange={(e) => setUniqSort(e.target.value)}>
                  {SORT_OPTIONS_UNIQUES.map((o) => (
                    <option key={o.value} value={o.value}>{o.label}</option>
                  ))}
                </select>
              </div>
            </div>

            {uniquesError && <div className="studio-error">{uniquesError}</div>}
            {uniquesLoading && (
              <div className="studio-loading"><Loader2 size={24} className="studio-spin" /></div>
            )}
            {uniques && (
              <div className="studio-unique-grid">
                {uniques.items.map((item: StudioUniqueItem, idx: number) => (
                  <div key={`${item.name}-${item.base_type}-${item.corrupted}-${idx}`} className="studio-unique-card">
                    <GameIcon src={item.icon} alt={item.name} size="lg" />
                    <div className="studio-unique-info">
                      <span className="studio-unique-name">
                        {item.name}{" "}
                        <a href={poe2dbUrl(item.name)} target="_blank" rel="noreferrer" className="poe2db-link">
                          PoE2DB ↗
                        </a>
                      </span>
                      <span className="studio-unique-base">{item.base_type}</span>
                      <span className="studio-cat-badge">{item.category}</span>
                    </div>
                    <div className="studio-unique-pricing">
                      <span className="studio-unique-price">
                        {item.price_div >= 1
                          ? `${item.price_div.toFixed(2)} div`
                          : `${Math.round(item.price_ex)} ex`}
                      </span>
                      <span className="studio-listings-pill">
                        <Store size={12} />
                        {item.listing_count}
                      </span>
                      <span className={`studio-change-pill ${item.change_pct >= 0 ? "studio-positive" : "studio-negative"}`}>
                        {item.change_pct >= 0 ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
                        {item.change_pct >= 0 ? "+" : ""}{item.change_pct.toFixed(1)}%
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* ====== TAB 4: Atlas Profit ====== */}
        {activeTab === "atlas" && (
          <div className="studio-tab-panel">
            <div className="studio-controls-row">
              <label className="studio-slider-label">
                Maps / Hr: <strong>{atlas?.maps_per_hour ? Math.round(atlas.maps_per_hour) : mapsPerHour}</strong>
                <input
                  type="range"
                  min={4}
                  max={30}
                  value={mapsPerHour}
                  onChange={(e) => { setUseLivePace(false); setMapsPerHour(Number(e.target.value)); }}
                  className="studio-slider"
                />
              </label>
              <button
                type="button"
                className={`studio-cat-pill ${useLivePace ? "active" : ""}`}
                disabled={!atlas?.live_pace?.available}
                title={
                  atlas?.live_pace?.available
                    ? `Use your live Steam Client.txt pace (${atlas.live_pace.live_maps_per_hour.toFixed(1)} maps/hr)`
                    : "Complete at least 1 map in PoE 2 to enable live Client.txt pace"
                }
                onClick={() => setUseLivePace((v) => !v)}
              >
                Use Live Pace
              </button>
              <label className="studio-slider-label" title="Success rate for Trials/Maps — 1 death forfeits Trial rewards">
                Completion: <strong>{completionRate}%</strong>
                <input
                  type="range"
                  min={50}
                  max={100}
                  step={5}
                  value={completionRate}
                  onChange={(e) => setCompletionRate(Number(e.target.value))}
                  className="studio-slider"
                />
              </label>
              <div className="studio-tier-pills">
                {TABLET_TIERS.map((t) => (
                  <button
                    key={t.value}
                    className={`studio-tier-pill ${tabletTier === t.value ? "active" : ""}`}
                    onClick={() => setTabletTier(t.value)}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
              <div className="studio-category-pills">
                {BUDGET_FILTERS.map((b) => (
                  <button
                    key={b.value}
                    type="button"
                    className={`studio-cat-pill ${budgetDiv === b.value ? "active" : ""}`}
                    onClick={() => setBudgetDiv(b.value)}
                  >
                    {b.label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                className={`studio-cat-pill studio-verified-toggle ${showHybrid ? "active" : ""}`}
                onClick={() => setShowHybrid((v) => !v)}
              >
                Tower &amp; Hybrid Planner {showHybrid ? "▴" : "▾"}
              </button>
            </div>

            {atlasError && <div className="studio-error">{atlasError}</div>}
            {atlasLoading && (
              <div className="studio-loading"><Loader2 size={24} className="studio-spin" /></div>
            )}
            {atlas && (
              <>
                <div className="studio-atlas-banner">
                  <Sparkles size={14} />
                  <span>
                    {atlas.methodology || "Live poe.ninja prices × 100-map / 100-run community averages"} — expand any card for exact costs, Atlas tree order &amp; craft synergy.
                  </span>
                </div>

                {/* Meta Shift Ticker */}
                {atlas.meta_shifts && atlas.meta_shifts.length > 0 && (
                  <div className="studio-meta-ticker">
                    <span className="studio-io-label">Meta Shifts:</span>
                    {atlas.meta_shifts.slice(0, 4).map((m, i) => (
                      <span
                        key={i}
                        className={`studio-change-pill ${m.change_pct >= 0 ? "studio-positive" : "studio-negative"}`}
                        title={m.note}
                      >
                        {m.change_pct >= 0 ? <TrendingUp size={11} /> : <TrendingDown size={11} />}
                        {m.item} {m.change_pct >= 0 ? "+" : ""}{m.change_pct.toFixed(1)}%
                      </span>
                    ))}
                  </div>
                )}

                {/* Active Farm Session Tracker Bar */}
                {farmSession?.active && (
                  <div className="studio-session-bar">
                    <div className="studio-session-head">
                      <span className="studio-tier-pill studio-tier-deterministic">LIVE SESSION</span>
                      <strong>{farmSession.strategy_name}</strong>
                      <span className="studio-metric">{farmSession.elapsed_min.toFixed(1)} min</span>
                      <span className="studio-metric">{farmSession.maps_run} runs</span>
                      <span className="studio-metric">Deaths: {farmSession.deaths_in_session}</span>
                      <span className="studio-metric">
                        Logged: <strong>{farmSession.actual_div.toFixed(2)} div</strong> ({Math.round(farmSession.net_logged_ex)} ex)
                      </span>
                      <span className="studio-roi-badge">
                        Actual {farmSession.actual_div_per_hour.toFixed(2)} vs Exp {farmSession.expected_div_per_hour.toFixed(2)} div/hr
                      </span>
                      <button type="button" className="studio-cat-pill" onClick={handleLogMap}>+1 Run</button>
                      <button type="button" className="studio-cat-pill studio-negative" onClick={handleStopSession}>Stop</button>
                    </div>
                    <div className="studio-session-drops">
                      <span className="studio-io-label">Quick Log:</span>
                      {farmSession.quick_drop_presets.map((p) => (
                        <button
                          key={p.name}
                          type="button"
                          className="studio-cat-pill"
                          onClick={() => handleLogDrop(p.name, p.qty, p.unit_ex)}
                        >
                          +{p.qty} {p.name}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {/* Collapsible Hybrid Tower & Precursor Tablet Builder */}
                {showHybrid && (
                  <div className="studio-hybrid-card">
                    <div className="studio-hybrid-top">
                      <div className="studio-category-pills">
                        <span className="studio-io-label">Mechanics (1–3):</span>
                        {HYBRID_MECHANICS.map((hm) => (
                          <button
                            key={hm.id}
                            type="button"
                            className={`studio-cat-pill ${hybridMechanics.includes(hm.id) ? "active" : ""}`}
                            onClick={() => toggleHybridMechanic(hm.id)}
                          >
                            {hm.label}
                          </button>
                        ))}
                      </div>
                      <div className="studio-tier-pills">
                        {[1, 2, 3, 4].map((t) => (
                          <button
                            key={t}
                            type="button"
                            className={`studio-tier-pill ${towerOverlaps === t ? "active" : ""}`}
                            onClick={() => setTowerOverlaps(t)}
                          >
                            {t} Tower{t > 1 ? "s" : ""}
                          </button>
                        ))}
                      </div>
                    </div>
                    {hybridPlan && (
                      <div className="studio-hybrid-body">
                        <div className="studio-atlas-hero-row">
                          <div className="studio-atlas-hero-badge">
                            <Flame size={15} />
                            <span className="studio-div-hero">{hybridPlan.div_per_hour.toFixed(1)} div/hr</span>
                          </div>
                          <span className="studio-atlas-unit-note">
                            {hybridPlan.mechanic_labels.join(" + ")} · {hybridPlan.overlap_mult}× overlap · Cost {Math.round(hybridPlan.cost_per_map_ex)} ex/map · ROI {hybridPlan.roi_pct.toFixed(1)}%
                          </span>
                          <span className="studio-tier-pill studio-tier-empirical">{hybridPlan.tablet_price_source}</span>
                        </div>
                        <div className="studio-tips">
                          {hybridPlan.atlas_tree_order.map((node, i) => (
                            <span key={i} className="studio-tip-chip">★ {node}</span>
                          ))}
                        </div>
                        <div className="studio-craft-warnings">
                          {hybridPlan.avoid_waystone_mods.map((mod, i) => (
                            <span key={i} className="studio-warning-chip">Avoid: {mod}</span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                <div className="studio-atlas-grid">
                  {atlas.strategies.map((strategy: StudioAtlasStrategy, idx: number) => {
                    const stratKey = strategy.id || strategy.name;
                    const unit = strategy.unit_label || "map";
                    const unitPlural = unit === "run" ? "runs" : "maps";
                    const rph = strategy.runs_per_hour ?? mapsPerHour;
                    const variance = (strategy.variance_level || "Medium").toLowerCase();
                    const isOpen = Boolean(expandedAtlas[stratKey]);
                    const costEx = Number(strategy.cost_per_map_ex ?? 0);
                    const grossEx = Number(strategy.gross_per_map_ex ?? 0);
                    const netEx = Number(strategy.net_per_map_ex ?? 0);
                    const maxBar = Math.max(costEx, grossEx, 1);
                    const costPct = Math.min(100, (costEx / maxBar) * 100);
                    const grossPct = Math.min(100, (grossEx / maxBar) * 100);

                    return (
                      <div key={`${stratKey}-${idx}`} className="studio-atlas-card">
                        <div className="studio-atlas-card-header">
                          <div className="studio-atlas-title-row">
                            <span className="studio-atlas-rank">#{idx + 1}</span>
                            <GameIcon src={strategy.icon} alt={strategy.name} size="sm" frame="glass" />
                            <span className="studio-atlas-name" title={strategy.name}>{strategy.name}</span>
                            <button
                              type="button"
                              className="studio-cat-pill"
                              onClick={() => handleStartSession(strategy)}
                              title="Start tracking live Client.txt runs and drops"
                            >
                              Start Session
                            </button>
                          </div>
                          <div className="studio-atlas-badges-row">
                            {strategy.build_fit && (
                              <span
                                className={`studio-verdict-pill ${
                                  strategy.build_fit === "Best Match"
                                    ? "studio-verdict-profit"
                                    : strategy.build_fit === "High Death Risk"
                                      ? "studio-verdict-loss"
                                      : "studio-verdict-even"
                                }`}
                                title={strategy.build_fit_reason || ""}
                              >
                                {strategy.build_fit}
                              </span>
                            )}
                            {budgetDiv > 0 && strategy.budget_fit && (
                              <span
                                className={`studio-variance-pill ${
                                  strategy.budget_fit === "Fits Budget"
                                    ? "studio-variance-low"
                                    : strategy.budget_fit === "Tight Bankroll"
                                      ? "studio-variance-medium"
                                      : "studio-variance-high"
                                }`}
                              >
                                {strategy.budget_fit}
                              </span>
                            )}
                            <span className="studio-difficulty-pill">{strategy.difficulty}</span>
                            <span className={`studio-variance-pill studio-variance-${variance}`}>
                              Variance: {strategy.variance_level || "Medium"}
                            </span>
                            <span className="studio-breakeven-pill">
                              {rph} {unitPlural}/hr
                            </span>
                          </div>
                        </div>

                        <div className="studio-atlas-hero-row">
                          <div className="studio-atlas-hero-badge">
                            <Flame size={16} />
                            <span className="studio-div-hero">{strategy.div_per_hour.toFixed(1)} div/hr</span>
                          </div>
                          <span className="studio-atlas-unit-note">
                            Net {netEx >= 0 ? "+" : ""}{Math.round(netEx)} ex per {unit}
                          </span>
                          {strategy.profit_in_10_runs_pct != null && (
                            <span className="studio-breakeven-pill">
                              10-Run Profit: {strategy.profit_in_10_runs_pct}%
                            </span>
                          )}
                          {strategy.recommended_bankroll_div != null && (
                            <span className="studio-breakeven-pill">
                              Bankroll: {strategy.recommended_bankroll_div} div
                            </span>
                          )}
                        </div>

                        <div className="studio-craft-bar-wrap" aria-label={`Cost vs Gross per ${unit}`}>
                          <div className="studio-craft-bar-row">
                            <span className="studio-craft-bar-label">Cost</span>
                            <div className="studio-craft-bar-track">
                              <div className="studio-craft-bar-fill cost" style={{ width: `${costPct}%` }} />
                            </div>
                            <span className="studio-craft-bar-val">{Math.round(costEx)} ex</span>
                          </div>
                          <div className="studio-craft-bar-row">
                            <span className="studio-craft-bar-label">Gross</span>
                            <div className="studio-craft-bar-track">
                              <div className={`studio-craft-bar-fill ${netEx >= 0 ? "ev-pos" : "ev-neg"}`} style={{ width: `${grossPct}%` }} />
                            </div>
                            <span className="studio-craft-bar-val">{Math.round(grossEx)} ex</span>
                          </div>
                        </div>

                        <div className="studio-atlas-metrics">
                          <span className="studio-metric">
                            Cost/{unit}: <strong>{Math.round(costEx)} ex</strong>
                          </span>
                          <span className="studio-metric">
                            Gross/{unit}: <strong>{Math.round(grossEx)} ex</strong>
                          </span>
                          <span className={`studio-metric ${netEx >= 0 ? "studio-positive" : "studio-negative"}`}>
                            Net/{unit}: <strong>{netEx >= 0 ? "+" : ""}{Math.round(netEx)} ex</strong>
                          </span>
                          <span className="studio-roi-badge">
                            <Zap size={12} />
                            ROI {strategy.roi_pct.toFixed(1)}%
                          </span>
                          {strategy.break_even_runs != null && strategy.break_even_runs < 999 && (
                            <span className="studio-metric">
                              Break-even: <strong>{strategy.break_even_runs} {unitPlural}</strong>
                            </span>
                          )}
                          {(strategy.cost_breakdown?.length || strategy.drop_breakdown?.length) && (
                            <button
                              type="button"
                              className="studio-steps-toggle"
                              onClick={() =>
                                setExpandedAtlas((prev) => ({ ...prev, [stratKey]: !prev[stratKey] }))
                              }
                            >
                              {isOpen ? "Hide Breakdown ▴" : "Drop & Cost Breakdown ▾"}
                            </button>
                          )}
                        </div>

                        {isOpen && (strategy.cost_breakdown?.length || strategy.drop_breakdown?.length) && (
                          <div className="studio-atlas-breakdown">
                            {strategy.cost_breakdown && strategy.cost_breakdown.length > 0 && (
                              <div className="studio-breakdown-section">
                                <div className="studio-breakdown-heading">Cost per {unit}</div>
                                {strategy.cost_breakdown.map((row, ri) => (
                                  <div key={`c-${ri}`} className="studio-breakdown-row">
                                    <GameIcon src={row.icon ?? undefined} alt={row.name} size="xs" frame="none" />
                                    <span className="studio-breakdown-label">
                                      {row.qty_per_run.toFixed(2).replace(/\.00$/, "")}× {row.name}
                                    </span>
                                    <span className="studio-breakdown-math">
                                      @ {row.unit_ex >= 10 ? Math.round(row.unit_ex) : row.unit_ex.toFixed(2)} ex
                                    </span>
                                    <span className="studio-breakdown-total cost">
                                      -{Math.round(row.total_ex)} ex
                                    </span>
                                  </div>
                                ))}
                              </div>
                            )}

                            {strategy.drop_breakdown && strategy.drop_breakdown.length > 0 && (
                              <div className="studio-breakdown-section">
                                <div className="studio-breakdown-heading">Expected Drops per {unit}</div>
                                {strategy.drop_breakdown.map((row, ri) => (
                                  <div key={`d-${ri}`} className="studio-breakdown-row">
                                    <GameIcon src={row.icon ?? undefined} alt={row.name} size="xs" frame="none" />
                                    <span className="studio-breakdown-label" title={row.note || ""}>
                                      {row.qty_per_run >= 1 ? row.qty_per_run.toFixed(2).replace(/\.00$/, "") : row.qty_per_run.toFixed(3).replace(/0+$/, "").replace(/\.$/, "")}× {row.name}
                                    </span>
                                    <span className="studio-breakdown-math">
                                      @ {row.unit_ex >= 10 ? Math.round(row.unit_ex) : row.unit_ex.toFixed(2)} ex
                                    </span>
                                    <span className="studio-breakdown-total gain">
                                      +{Math.round(row.total_ex)} ex
                                    </span>
                                  </div>
                                ))}
                              </div>
                            )}

                            {strategy.atlas_tree_order && strategy.atlas_tree_order.length > 0 && (
                              <div className="studio-breakdown-section">
                                <div className="studio-breakdown-heading">Atlas Passive Tree Priority</div>
                                <div className="studio-tips">
                                  {strategy.atlas_tree_order.map((t, ti) => (
                                    <span key={ti} className="studio-tip-chip">#{ti + 1} {t}</span>
                                  ))}
                                </div>
                              </div>
                            )}

                            {strategy.avoid_waystone_mods && strategy.avoid_waystone_mods.length > 0 && (
                              <div className="studio-breakdown-section">
                                <div className="studio-breakdown-heading">Avoid Waystone Mods</div>
                                <div className="studio-craft-warnings">
                                  {strategy.avoid_waystone_mods.map((m, mi) => (
                                    <span key={mi} className="studio-warning-chip">{m}</span>
                                  ))}
                                </div>
                              </div>
                            )}

                            {strategy.craft_synergy && (
                              <div className="studio-synergy-row">
                                <span>{strategy.craft_synergy.detail}</span>
                                <button
                                  type="button"
                                  className="coach-bridge-btn"
                                  onClick={() => setActiveTab(strategy.craft_synergy!.target_tab)}
                                >
                                  {strategy.craft_synergy.label} →
                                </button>
                              </div>
                            )}

                            {strategy.sample_note && (
                              <div className="studio-craft-math-note">{strategy.sample_note}</div>
                            )}
                            {strategy.data_source && (
                              <div className="studio-craft-source">Source: {strategy.data_source}</div>
                            )}
                          </div>
                        )}

                        {strategy.key_drops.length > 0 && !isOpen && (
                          <div className="studio-key-drops">
                            <span className="studio-io-label">Top Drops:</span>
                            {strategy.key_drops.map((kd) => (
                              <span key={kd.name} className="studio-io-chip">
                                <GameIcon src={kd.icon} alt={kd.name} size="xs" />
                                {kd.name} ({Math.round(kd.price_ex)} ex)
                              </span>
                            ))}
                          </div>
                        )}

                        {strategy.tips.length > 0 && (
                          <div className="studio-tips">
                            {strategy.tips.slice(0, 2).map((tip, i) => (
                              <span key={i} className="studio-tip-chip">
                                <Sparkles size={12} /> {tip}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

export default EconomyCraftStudio;
