import { useCallback, useEffect, useState } from "react";
import {
  ClipboardPaste,
  ExternalLink,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import {
  analyzeOverlayItemApi,
  clearCharGear,
  clearLootTray,
  deleteLootTrayItem,
  deleteOverlayOverride,
  fetchLiveStatus,
  fetchOverlayInventory,
  selectLiveCharacter,
  simulateCraftCoach,
  syncOverlaySlot,
} from "../api/studioClient";
import type {
  CraftGoal,
  CraftSimulateResponse,
  ItemCraftCoachResponse,
  LiveStatusResponse,
  OverlayInventoryResponse,
  OverlayLootTrayItem,
} from "../types/studio";
import { PoE2InventoryPaperdoll } from "./PoE2InventoryPaperdoll";
import { PoE2ItemHeader, PoE2Separator } from "./PoE2GothicHeader";

type OverlayTab = "inventory" | "coach" | "eval" | "live";

const TAB_TITLES: Record<OverlayTab, string> = {
  inventory: "INVENTORY",
  coach: "CRAFT COACH",
  eval: "EVAL & PASTE",
  live: "LIVE & ALERTS",
};

declare global {
  interface Window {
    pywebview?: {
      api?: {
        toggle_minimize?: () => Promise<unknown>;
        toggle_compact?: () => Promise<unknown>;
        set_sync_gear_mode?: (enabled: boolean) => Promise<unknown>;
        read_clipboard?: () => Promise<string>;
        open_external?: (url: string) => Promise<unknown>;
        close?: () => Promise<unknown>;
      };
    };
    __poe2OverlayEvent?: (type: string, payload?: unknown) => void;
  }
}

export function OverlayApp() {
  const [tab, setTab] = useState<OverlayTab>("inventory");
  const [invSource, setInvSource] = useState<"live" | "build">("live");
  const [ovTheme, setOvTheme] = useState<"gothic" | "glass">(() => {
    try {
      const saved = window.localStorage.getItem("poe2_overlay_theme");
      return saved === "glass" ? "glass" : "gothic";
    } catch {
      return "gothic";
    }
  });
  const isGothic = ovTheme === "gothic";
  const toggleTheme = () => {
    setOvTheme((prev) => {
      const next = prev === "gothic" ? "glass" : "gothic";
      try {
        window.localStorage.setItem("poe2_overlay_theme", next);
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };
  const [minimized, setMinimized] = useState(false);
  const [compact, setCompact] = useState(false);
  const [syncArmed, setSyncArmed] = useState(false);
  const [inventory, setInventory] = useState<OverlayInventoryResponse | null>(null);
  const [liveStatus, setLiveStatus] = useState<LiveStatusResponse | null>(null);
  const [selectedSlot, setSelectedSlot] = useState<string | null>("Weapon 1");
  const [selectedTrayId, setSelectedTrayId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [charMenuOpen, setCharMenuOpen] = useState(false);
  const [newCharName, setNewCharName] = useState("");

  // Analysis / Craft Coach state
  const [craftGoal, setCraftGoal] = useState<CraftGoal>("endgame_bis");
  const [pasteText, setPasteText] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [evalResult, setEvalResult] = useState<{
    ok: boolean;
    slot: string;
    name: string;
    rarity: string;
    delta?: { dps_pct?: number; ehp_pct?: number; es_delta?: number };
    price_div?: number | null;
    craft_coach: ItemCraftCoachResponse;
  } | null>(null);
  const [simResult, setSimResult] = useState<CraftSimulateResponse | null>(null);
  const [simLoading, setSimLoading] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 2800);
  }, []);

  const refreshAll = useCallback(async (overrideSource?: "live" | "build") => {
    const src = overrideSource ?? invSource;
    try {
      const [inv, ls] = await Promise.all([fetchOverlayInventory(src), fetchLiveStatus()]);
      setInventory(inv);
      setLiveStatus(ls);
    } catch {
      /* backend starting */
    }
  }, [invSource]);

  useEffect(() => {
    refreshAll();
    const id = window.setInterval(refreshAll, 3000);
    return () => window.clearInterval(id);
  }, [refreshAll]);

  const runOverlayEval = useCallback(
    async (text: string, switchTo?: OverlayTab, goalOverride?: CraftGoal) => {
      if (!text.trim()) return;
      setPasteText(text);
      setAnalyzing(true);
      setSimResult(null);
      try {
        const res = await analyzeOverlayItemApi({
          item_text: text,
          craft_goal: goalOverride ?? craftGoal,
        });
        setEvalResult(res);
        setSelectedSlot(res.slot);
        await refreshAll();
        if (switchTo) setTab(switchTo);
      } catch {
        showToast("Analysis failed — verify backend is running");
      } finally {
        setAnalyzing(false);
      }
    },
    [craftGoal, refreshAll, showToast]
  );

  // Register bridge event hook for native pywebview hotkeys / clipboard watcher
  useEffect(() => {
    window.__poe2OverlayEvent = (type: string, payload?: unknown) => {
      if (type === "eval_clip" && typeof payload === "string") {
        setMinimized(false);
        setCompact(false);
        runOverlayEval(payload, "eval");
      } else if (type === "gear_synced") {
        const pl = (payload || {}) as { slot?: string; name?: string };
        refreshAll();
        showToast(`Synced ${pl.name || "item"} → ${pl.slot || "slot"}`);
      } else if (type === "mode_changed") {
        const pl = (payload || {}) as { minimized?: boolean; compact?: boolean };
        if (typeof pl.minimized === "boolean") setMinimized(pl.minimized);
        if (typeof pl.compact === "boolean") setCompact(pl.compact);
      }
    };
    return () => {
      delete window.__poe2OverlayEvent;
    };
  }, [refreshAll, runOverlayEval, showToast]);

  const handleToggleMinimize = () => {
    const next = !minimized;
    setMinimized(next);
    if (next) setCompact(false);
    window.pywebview?.api?.toggle_minimize?.();
  };

  const handleToggleCompact = () => {
    const next = !compact;
    setCompact(next);
    if (next) setMinimized(false);
    window.pywebview?.api?.toggle_compact?.();
  };

  const handleClose = () => {
    if (window.pywebview?.api?.close) {
      window.pywebview.api.close();
    } else {
      window.close();
    }
  };

  const handleToggleSyncGear = () => {
    const next = !syncArmed;
    setSyncArmed(next);
    window.pywebview?.api?.set_sync_gear_mode?.(next);
    showToast(next ? "Sync Gear armed — hover & Ctrl+C equipped items in PoE 2" : "Sync Gear paused");
  };

  const handleReadClipboard = async () => {
    try {
      const txt = window.pywebview?.api?.read_clipboard
        ? await window.pywebview.api.read_clipboard()
        : await navigator.clipboard.readText();
      if (txt?.trim()) {
        runOverlayEval(txt, "eval");
      } else {
        showToast("Clipboard is empty");
      }
    } catch {
      setTab("eval");
      showToast("Paste item text below");
    }
  };

  const handleEquipTray = async (item: OverlayLootTrayItem) => {
    try {
      const res = await syncOverlaySlot({ item_text: item.item_text, slot: item.slot });
      setInventory(res.inventory);
      setSelectedSlot(res.slot);
      showToast(`Equipped ${item.name} → ${res.slot}`);
    } catch {
      showToast("Failed to equip item");
    }
  };

  const handleRevertOverride = async (slot: string) => {
    try {
      const res = await deleteOverlayOverride(slot);
      setInventory(res.inventory);
      showToast(`Reverted ${slot} to PoB2 build`);
    } catch {
      showToast("Failed to revert override");
    }
  };

  const handleSimulate = async (action: string) => {
    const srcText = pasteText.trim() || selectedSlotItem?.raw_text || "";
    if (!srcText) return;
    setSimLoading(action);
    try {
      const res = await simulateCraftCoach({ item_text: srcText, action, trials: 100 });
      setSimResult(res);
    } catch {
      showToast("Simulation failed");
    } finally {
      setSimLoading(null);
    }
  };

  const openUrl = (url: string) => {
    if (window.pywebview?.api?.open_external) {
      window.pywebview.api.open_external(url);
    } else {
      window.open(url, "_blank", "noreferrer");
    }
  };

  const handleSelectChar = async (name: string) => {
    try {
      const updated = await selectLiveCharacter({ character_name: name });
      setLiveStatus(updated);
      setCharMenuOpen(false);
      await refreshAll();
      showToast(
        name
          ? `Active character: ${updated.character_name}`
          : `Auto-Detect: ${updated.character_name}`
      );
    } catch {
      showToast("Failed to switch character");
    }
  };

  const handleAddCustomChar = async () => {
    const clean = newCharName.trim();
    if (!clean) return;
    setNewCharName("");
    await handleSelectChar(clean);
  };

  const ch = inventory?.character;
  const selectedSlotItem = selectedSlot ? (inventory?.slots?.[selectedSlot] ?? null) : null;
  const coach = evalResult?.craft_coach;
  const tradeUrl =
    coach?.target_upgrade?.build_target?.trade_url ||
    coach?.similar_trade_url ||
    "";

  if (minimized) {
    return (
      <div className={`ov-root ov-mini-pill pywebview-drag-region${isGothic ? " ov-theme-gothic" : ""}`}>
        <span className="ov-mini-title">
          ✦ {ch?.name || "PoE 2"} · Lv {ch?.level || 0}
        </span>
        <div className="ov-win-btns">
          <button type="button" className="ov-win-btn ov-restore" onClick={handleToggleMinimize} title="Restore Overlay">
            □
          </button>
          <button type="button" className="ov-win-btn ov-close" onClick={handleClose} title="Close">
            ×
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className={`ov-root${isGothic ? " ov-theme-gothic" : ""}`}>
      {/* Custom Draggable Utility Bar */}
      <div className="ov-titlebar pywebview-drag-region">
        <div className="ov-title-left ov-char-anchor">
          <span className="ov-brand">✦ PoE 2</span>
          <button
            type="button"
            className="ov-char-btn"
            onClick={() => setCharMenuOpen((v) => !v)}
            title="Switch active character or toggle Auto-Detect"
            aria-label="Switch active character"
          >
            <span>
              {ch?.name || "Exile"} {ch?.class_name ? `(${ch.class_name})` : ""} · Lv {ch?.level || 0}
            </span>
            <span className="ov-char-caret">▾</span>
          </button>
          {charMenuOpen && (
            <div className="ov-char-menu" role="menu">
              <div className="ov-char-menu-head">
                <span>Active Character</span>
                <button
                  type="button"
                  className={`ov-char-auto-btn${!liveStatus?.pinned_character ? " active" : ""}`}
                  onClick={() => void handleSelectChar("")}
                >
                  Auto-Detect
                </button>
              </div>
              <div className="ov-char-menu-list">
                {(liveStatus?.seen_characters || []).map((c) => {
                  const isAct = c.name === liveStatus?.character_name;
                  return (
                    <button
                      key={c.name}
                      type="button"
                      className={`ov-char-menu-item${isAct ? " active" : ""}`}
                      onClick={() => void handleSelectChar(c.name)}
                    >
                      <span className="ov-char-menu-name">
                        {isAct ? "✓ " : ""}{c.name}
                      </span>
                      <span className="ov-char-menu-meta">
                        {c.class_name ? `${c.class_name} · ` : ""}
                        {c.level > 0 ? `Lv ${c.level}` : "Config"}
                      </span>
                    </button>
                  );
                })}
              </div>
              <div className="ov-char-add-row">
                <input
                  type="text"
                  className="ov-char-add-input"
                  placeholder="Add character name…"
                  value={newCharName}
                  onChange={(e) => setNewCharName(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      void handleAddCustomChar();
                    }
                  }}
                />
                <button
                  type="button"
                  className="ov-char-add-btn"
                  onClick={() => void handleAddCustomChar()}
                >
                  Set
                </button>
              </div>
            </div>
          )}
        </div>
        <div className="ov-win-btns">
          <button
            type="button"
            className="ov-win-btn ov-theme-btn"
            onClick={toggleTheme}
            title={isGothic ? "Switch to Liquid Glass theme" : "Switch to Wraeclast Gothic theme"}
            aria-label="Toggle overlay theme"
          >
            {isGothic ? "⚔" : "◇"}
          </button>
          <button
            type="button"
            className={`ov-sync-btn ${syncArmed ? "armed" : ""}`}
            onClick={handleToggleSyncGear}
            title="Hover & Ctrl+C items in PoE 2 to auto-sync slots"
          >
            {syncArmed ? "● Syncing" : "Sync Gear"}
          </button>
          <button type="button" className="ov-win-btn" onClick={handleToggleCompact} title="Compact Strip">
            ◱
          </button>
          <button type="button" className="ov-win-btn" onClick={handleToggleMinimize} title="Minimize to Mini-Bar">
            —
          </button>
          {!isGothic && (
            <button type="button" className="ov-win-btn ov-close" onClick={handleClose} title="Close Overlay">
              ×
            </button>
          )}
        </div>
      </div>

      {/* Sculpted Gothic Header Crest + Crimson Ruby Close Medallion */}
      {isGothic && !compact && (
        <div className="ov-gothic-crest pywebview-drag-region">
          <img
            src="/ui-gothic/header_crest_banner.png"
            alt=""
            className="ov-gothic-crest-img"
            aria-hidden="true"
          />
          <span className="ov-gothic-crest-title">{TAB_TITLES[tab]}</span>
          <button
            type="button"
            className="ov-ruby-close"
            onClick={handleClose}
            title="Close Overlay"
            aria-label="Close Overlay"
          >
            <img src="/ui-gothic/wax_close_gem.png" alt="" aria-hidden="true" />
            <span className="ov-ruby-x">×</span>
          </button>
        </div>
      )}

      {/* Live Status Strip */}
      <div className="ov-status-strip">
        <span className={`ov-mode-dot ${liveStatus?.client_txt_found ? "live" : ""}`} />
        <span className="ov-zone-txt">
          {ch?.zone_name || "Standby"} {ch?.act_label ? `· ${ch.act_label}` : ""} · {ch?.build_label || "No Build"}
        </span>
        <span className="ov-mode-badge">{(ch?.context_mode || "town").replace("_", " ").toUpperCase()}</span>
      </div>

      {!compact && liveStatus?.character_uncertain && (liveStatus.seen_characters?.length ?? 0) > 0 && (
        <div className="ov-switch-banner">
          <span>Switched character?</span>
          <div className="ov-switch-pills">
            {liveStatus.seen_characters.slice(0, 3).map((c) => (
              <button
                key={c.name}
                type="button"
                className="ov-switch-pill"
                onClick={() => void handleSelectChar(c.name)}
              >
                {c.name}{c.level > 0 ? ` (${c.level})` : ""}
              </button>
            ))}
          </div>
        </div>
      )}

      {compact ? (
        <div className="ov-compact-bar">
          <button type="button" className="ov-act-btn emerald" onClick={handleReadClipboard}>
            <ClipboardPaste size={12} /> Eval Clipboard
          </button>
          <button type="button" className="ov-act-btn gold" onClick={handleToggleCompact}>
            Expand Inventory
          </button>
        </div>
      ) : (
        <>
          {/* Segmented Tab Bar */}
          <div className="ov-tabs">
            {(
              [
                ["inventory", "Inventory"],
                ["coach", "Craft Coach"],
                ["eval", "Eval & Paste"],
                ["live", "Live & Alerts"],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                className={`ov-tab-btn ${tab === k ? "active" : ""}`}
                onClick={() => setTab(k)}
              >
                {lbl}
              </button>
            ))}
          </div>

          {toast && <div className="ov-toast">{toast}</div>}

          <div className="ov-scroll-body">
            {/* TAB 1: PoE 2 Obsidian Gold Inventory Paperdoll */}
            {tab === "inventory" && (
              <>
                {inventory ? (
                  <>
                    {/* Strict Source Switcher: Live Character vs Reference Build */}
                    <div className="ov-source-bar">
                      <div className="ov-source-pills">
                        <button
                          type="button"
                          className={`ov-source-btn ${invSource === "live" ? "active" : ""}`}
                          onClick={() => {
                            setInvSource("live");
                            refreshAll("live");
                          }}
                        >
                          Live Char ({inventory.synced_slot_count ?? 0}/10)
                        </button>
                        <button
                          type="button"
                          className={`ov-source-btn ${invSource === "build" ? "active" : ""}`}
                          onClick={() => {
                            setInvSource("build");
                            refreshAll("build");
                          }}
                        >
                          Ref Build{inventory.build_mismatch?.build_level ? ` (Lv ${inventory.build_mismatch.build_level})` : ""}
                        </button>
                      </div>
                      {invSource === "live" && (inventory.synced_slot_count ?? 0) > 0 && (
                        <button
                          type="button"
                          className="ov-source-clear"
                          onClick={async () => {
                            const res = await clearCharGear();
                            setInventory(res.inventory);
                            showToast("Cleared synced gear for this character");
                          }}
                          title="Clear synced gear for the active character"
                        >
                          Clear
                        </button>
                      )}
                    </div>

                    {invSource === "live" && inventory.build_mismatch?.is_mismatch && (
                      <div className="ov-mismatch-banner">
                        {inventory.build_mismatch.reason} Use <strong>Sync Gear</strong> and hover + Ctrl+C your items in PoE 2.
                      </div>
                    )}

                    <PoE2InventoryPaperdoll
                      slots={inventory.slots}
                      lootTray={inventory.loot_tray}
                      currencyStrip={inventory.currency_strip}
                      hasWeaponSwap={inventory.character.has_weapon_swap}
                      selectedSlot={selectedSlot}
                      gothic={isGothic}
                      onSelectSlot={(s) => {
                        setSelectedSlot(s);
                        setSelectedTrayId(null);
                      }}
                      selectedTrayId={selectedTrayId}
                      onSelectTrayItem={(it) => {
                        setSelectedTrayId(it?.id ?? null);
                        if (it) setSelectedSlot(it.slot);
                      }}
                      onEquipTrayItem={handleEquipTray}
                      onCraftTrayItem={(it) => runOverlayEval(it.item_text, "coach")}
                      onCompareTrayItem={(it) => runOverlayEval(it.item_text, "eval")}
                      onRemoveTrayItem={async (id) => {
                        await deleteLootTrayItem(id);
                        setSelectedTrayId(null);
                        refreshAll();
                      }}
                      onClearTray={async () => {
                        await clearLootTray();
                        setSelectedTrayId(null);
                        refreshAll();
                      }}
                    />

                    {/* Selected Slot Inspector Card */}
                    <div className="ov-inspector">
                      {isGothic && selectedSlotItem ? (
                        <>
                          <PoE2ItemHeader
                            name={selectedSlotItem.name}
                            baseType={selectedSlotItem.base_type}
                            rarity={selectedSlotItem.rarity}
                            rightBadge={
                              <span className={`ov-score-pill ov-score-${selectedSlotItem.band}`}>
                                {selectedSlotItem.score}/100
                              </span>
                            }
                          />
                          <PoE2Separator rarity={selectedSlotItem.rarity} />
                        </>
                      ) : (
                        <div className="ov-insp-head">
                          <div>
                            <div className="ov-insp-slot">{selectedSlot || "Select a Slot"}</div>
                            <div className="ov-insp-name">
                              {selectedSlotItem ? selectedSlotItem.name : "Empty Slot"}
                            </div>
                          </div>
                          {selectedSlotItem && (
                            <span className={`ov-score-pill ov-score-${selectedSlotItem.band}`}>
                              {selectedSlotItem.score}/100
                            </span>
                          )}
                        </div>
                      )}

                      {selectedSlotItem && (
                        <>
                          <div className="ov-insp-meta">
                            {selectedSlotItem.rarity} · {selectedSlotItem.base_type} · ilvl {selectedSlotItem.item_level}
                            {selectedSlotItem.corrupted && (
                              <span className="ov-corr-inline">
                                {isGothic && (
                                  <img
                                    src="/api/pob-assets/vaalitemicon.png"
                                    alt=""
                                    className="ov-vaal-inline"
                                    aria-hidden="true"
                                  />
                                )}
                                Corrupted
                              </span>
                            )}
                          </div>
                          <div className="ov-insp-hint">{selectedSlotItem.upgrade_hint}</div>
                          {selectedSlotItem.explicits.length > 0 && (
                            <ul className="ov-mod-list">
                              {selectedSlotItem.explicits.slice(0, 6).map((m, i) => (
                                <li key={i}>
                                  {m.toLowerCase().includes("fractured") && isGothic && (
                                    <img
                                      src="/api/pob-assets/fractureditemsymbol.png"
                                      alt=""
                                      className="ov-frac-inline"
                                      aria-hidden="true"
                                    />
                                  )}
                                  {m}
                                </li>
                              ))}
                            </ul>
                          )}
                          <div className="ov-insp-actions">
                            {selectedSlotItem.raw_text && (
                              <button
                                type="button"
                                className="ov-act-btn gold"
                                onClick={() => runOverlayEval(selectedSlotItem.raw_text, "coach")}
                              >
                                <Wrench size={12} /> Craft This Slot
                              </button>
                            )}
                            {selectedSlotItem.is_override && selectedSlot && (
                              <button
                                type="button"
                                className="ov-act-btn"
                                onClick={() => handleRevertOverride(selectedSlot)}
                              >
                                <RotateCcw size={12} /> Revert
                              </button>
                            )}
                            {tradeUrl && (
                              <button type="button" className="ov-act-btn sky" onClick={() => openUrl(tradeUrl)}>
                                Trade2 <ExternalLink size={11} />
                              </button>
                            )}
                          </div>
                        </>
                      )}

                      {invSource === "live" && selectedSlot && inventory.reference_targets?.[selectedSlot] && (
                        <div className="ov-ref-hint">
                          Ref Build ({inventory.build_mismatch?.build_level ? `Lv ${inventory.build_mismatch.build_level}` : "PoB"}):{" "}
                          <strong>{inventory.reference_targets[selectedSlot].name}</strong>{" "}
                          ({inventory.reference_targets[selectedSlot].base_type})
                        </div>
                      )}

                      {inventory.weakest_slots.length > 0 && (
                        <div className="ov-weak-strip">
                          <span className="ov-weak-lbl">Upgrade Radar:</span>
                          {inventory.weakest_slots.map((w) => (
                            <button
                              key={w.slot}
                              type="button"
                              className={`ov-weak-pill ov-score-${w.band}`}
                              onClick={() => setSelectedSlot(w.slot)}
                            >
                              {w.slot} ({w.score})
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </>
                ) : (
                  <div className="ov-loading">Loading PoE 2 Inventory…</div>
                )}
              </>
            )}

            {/* TAB 2: Guided Craft Coach */}
            {tab === "coach" && (
              <div className="ov-card">
                <div className="ov-goal-bar">
                  {(
                    [
                      ["quick_upgrade", "Quick"],
                      ["endgame_bis", "BiS"],
                      ["profit_flip", "Profit"],
                    ] as const
                  ).map(([gv, gl]) => (
                    <button
                      key={gv}
                      type="button"
                      className={`ov-goal-pill ${craftGoal === gv ? "active" : ""}`}
                      onClick={() => {
                        setCraftGoal(gv);
                        if (pasteText.trim()) runOverlayEval(pasteText, undefined, gv);
                      }}
                    >
                      {gl}
                    </button>
                  ))}
                </div>

                {!coach ? (
                  <div className="ov-empty-state">
                    <p>Click any gear slot in Inventory → <strong>Craft This Slot</strong>, or evaluate a clipboard item.</p>
                    <button type="button" className="ov-act-btn gold" onClick={handleReadClipboard}>
                      <ClipboardPaste size={12} /> Analyze Clipboard
                    </button>
                  </div>
                ) : (
                  <>
                    {isGothic && (
                      <div className="ov-coach-item-head">
                        <PoE2ItemHeader
                          name={evalResult?.name || coach.parsed.base_type || "Item"}
                          baseType={coach.parsed.base_type}
                          rarity={evalResult?.rarity || coach.parsed.rarity}
                        />
                        <PoE2Separator rarity={evalResult?.rarity || coach.parsed.rarity} />
                      </div>
                    )}
                    {/* DO THIS NEXT Hero Box */}
                    <div className="ov-next-box">
                      <div className="ov-verdict-row">
                        <span className={`ov-verdict-badge tone-${coach.verdict_tone}`}>{coach.verdict}</span>
                        <span className="ov-insp-meta">
                          ilvl {coach.parsed.item_level} · {coach.parsed.prefix_count}/3P {coach.parsed.suffix_count}/3S
                        </span>
                      </div>
                      <div className="ov-next-kicker">DO THIS NEXT</div>
                      <strong className="ov-next-title">
                        {coach.guided?.next_move?.headline || coach.summary_reason}
                      </strong>
                      <p className="ov-insp-hint">
                        <strong>WHY:</strong> {coach.guided?.next_move?.why || coach.summary_reason}
                      </p>
                      {coach.guided?.next_move?.stop_if && (
                        <p className="ov-stop-mini">
                          <strong>STOP IF:</strong> {coach.guided.next_move.stop_if}
                        </p>
                      )}
                      {coach.guided?.next_move?.mechanic_tips && coach.guided.next_move.mechanic_tips.length > 0 && (
                        <div className="ov-tips-mini">
                          {coach.guided.next_move.mechanic_tips.map((t, i) => (
                            <span key={i} className="ov-tip-chip">{t}</span>
                          ))}
                        </div>
                      )}
                      {coach.guided?.next_move?.primary_action && (
                        <button
                          type="button"
                          className="ov-act-btn emerald"
                          disabled={simLoading !== null}
                          onClick={() => handleSimulate(coach.guided!.next_move.primary_action!)}
                        >
                          {simLoading ? "Rolling…" : "Test Move Virtually (Free)"}
                        </button>
                      )}
                    </div>

                    {simResult && (
                      <div className="ov-sim-box">
                        <strong>{simResult.outcome_summary}</strong>
                        <small>
                          Hit {simResult.monte_carlo.keeper_hit_pct}% · Brick {simResult.monte_carlo.brick_pct}% · Avg {simResult.monte_carlo.avg_cost_div.toFixed(2)} div
                        </small>
                      </div>
                    )}

                    {/* Intuitive KEEP / OK / REMOVE / OPEN lines */}
                    <div className="ov-slots-mini">
                      {(coach.guided?.tooltip_lines || []).map((ln, idx) => (
                        <div key={idx} className={`ov-mod-row ov-tt-tone-${ln.tone} ${ln.whittling_arrow ? "ov-wt-row" : ""}`}>
                          <span className="ov-mod-txt">
                            {ln.text}
                            {ln.whittling_arrow ? " ← Whittling" : ""}
                          </span>
                          <span className={`ov-mini-badge tone-${ln.tone}`}>{ln.badge}</span>
                        </div>
                      ))}
                    </div>

                    {coach.guided?.craft_vs_buy && (
                      <div className="ov-step-mini">
                        <strong>{coach.guided.craft_vs_buy.headline}</strong>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}

            {/* TAB 3: Eval & Paste */}
            {tab === "eval" && (
              <div className="ov-card">
                <div className="ov-insp-actions">
                  <button type="button" className="ov-act-btn emerald" onClick={handleReadClipboard} disabled={analyzing}>
                    <ClipboardPaste size={12} /> {analyzing ? "Analyzing…" : "Evaluate Clipboard"}
                  </button>
                  <button type="button" className="ov-act-btn gold" onClick={() => runOverlayEval(pasteText)} disabled={analyzing || !pasteText.trim()}>
                    <Sparkles size={12} /> Analyze Text
                  </button>
                  <button type="button" className="ov-act-btn" onClick={() => refreshAll()} title="Refresh">
                    <RefreshCw size={12} />
                  </button>
                </div>
                <textarea
                  className="ov-textarea"
                  rows={8}
                  placeholder="Paste raw PoE 2 Ctrl+C item text here…"
                  value={pasteText}
                  onChange={(e) => setPasteText(e.target.value)}
                />
                {evalResult && (
                  <div className="ov-eval-res">
                    {isGothic ? (
                      <>
                        <PoE2ItemHeader
                          name={evalResult.name}
                          baseType={evalResult.slot}
                          rarity={evalResult.rarity}
                          rightBadge={
                            evalResult.delta ? (
                              <span className="ov-delta-pill">
                                DPS {Number(evalResult.delta.dps_pct ?? 0) >= 0 ? "+" : ""}{Number(evalResult.delta.dps_pct ?? 0).toFixed(1)}% · EHP {Number(evalResult.delta.ehp_pct ?? 0) >= 0 ? "+" : ""}{Number(evalResult.delta.ehp_pct ?? 0).toFixed(1)}%
                              </span>
                            ) : undefined
                          }
                        />
                        <PoE2Separator rarity={evalResult.rarity} />
                      </>
                    ) : (
                      <div className="ov-insp-head">
                        <strong>{evalResult.name} ({evalResult.slot})</strong>
                        {evalResult.delta && (
                          <span className="ov-delta-pill">
                            DPS {Number(evalResult.delta.dps_pct ?? 0) >= 0 ? "+" : ""}{Number(evalResult.delta.dps_pct ?? 0).toFixed(1)}% · EHP {Number(evalResult.delta.ehp_pct ?? 0) >= 0 ? "+" : ""}{Number(evalResult.delta.ehp_pct ?? 0).toFixed(1)}%
                          </span>
                        )}
                      </div>
                    )}
                    <div className="ov-insp-actions">
                      <button
                        type="button"
                        className="ov-act-btn emerald"
                        onClick={() => handleEquipTray({
                          id: "manual",
                          slot: evalResult.slot,
                          name: evalResult.name,
                          rarity: evalResult.rarity,
                          item_text: pasteText,
                        })}
                      >
                        ✓ Mark Equipped
                      </button>
                      <button type="button" className="ov-act-btn gold" onClick={() => setTab("coach")}>
                        Open Craft Coach
                      </button>
                      {tradeUrl && (
                        <button type="button" className="ov-act-btn sky" onClick={() => openUrl(tradeUrl)}>
                          Trade2 <ExternalLink size={11} />
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* TAB 4: Live & Alerts */}
            {tab === "live" && (
              <div className="ov-card">
                <div className="ov-insp-slot">LIVE SESSION</div>
                <div className="ov-mod-list">
                  <div>Character: <strong>{liveStatus?.character_name || "—"}</strong> Lv {liveStatus?.level || 0}</div>
                  <div>Zone: <strong>{liveStatus?.zone_name || "—"}</strong> {liveStatus?.act_label || ""}</div>
                  <div>Pace: <strong>{(liveStatus?.live_maps_per_hour || 0).toFixed(1)} maps/hr</strong> · Deaths: {liveStatus?.deaths || 0}</div>
                </div>
                {liveStatus?.upcoming_trial && (
                  <div className="ov-step-mini">
                    <strong>★ Next Trial ({liveStatus.upcoming_trial.points} pts)</strong>
                    <p>{liveStatus.upcoming_trial.name}</p>
                  </div>
                )}
                {(liveStatus?.next_passives?.length ?? 0) > 0 && (
                  <div className="ov-step-mini">
                    <strong>Next Passive Milestones</strong>
                    <ul className="ov-mod-list">
                      {liveStatus!.next_passives.map((np) => (
                        <li key={np.node_id}>[{np.stage}] {np.name} ({np.kind})</li>
                      ))}
                    </ul>
                  </div>
                )}
                {((liveStatus as unknown as { craft_alerts?: Array<{ id: string; name: string; roi_pct: number; div_per_hour: number }> })?.craft_alerts?.length ?? 0) > 0 && (
                  <div className="ov-step-mini">
                    <strong>★ Craft Scanner Alerts</strong>
                    <ul className="ov-mod-list">
                      {((liveStatus as unknown as { craft_alerts: Array<{ id: string; name: string; roi_pct: number; div_per_hour: number }> }).craft_alerts).map((al) => (
                        <li key={al.id}>{al.name}: +{al.roi_pct}% ROI ({al.div_per_hour} div/hr)</li>
                      ))}
                    </ul>
                  </div>
                )}
                <button type="button" className="ov-win-btn ov-close-inline" onClick={handleClose}>
                  <X size={12} /> Close Overlay
                </button>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export default OverlayApp;
