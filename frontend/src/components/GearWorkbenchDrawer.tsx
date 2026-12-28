import { useEffect, useState } from "react";
import { Check, Copy, ExternalLink, Loader2, Sparkles, Wrench, X } from "lucide-react";
import { compareGearItemApi, synthesizeGearApi } from "../api/client";
import type {
  ComponentRecommendation,
  EquippedItem,
  GearAuditResponse,
  GearCompareResponse,
  GearSynthesizeResponse,
  OptimizerMode,
} from "../types/optimizer";
import { equippedItemToPoE2Text } from "../utils/itemFormat";
import { GameIcon } from "./GameIcon";
import { CraftVsBuyCard } from "./CraftVsBuyCard";
import { RuneSocketBar } from "./RuneSocketBar";

type WorkbenchTab = "audit" | "targets" | "compare";

interface GearWorkbenchDrawerProps {
  slot: string | null;
  equippedItem?: EquippedItem;
  componentRecommendations?: ComponentRecommendation[];
  buildInput: string;
  mode: OptimizerMode;
  maxBudgetDiv: number | null;
  league: string;
  auditData: GearAuditResponse | null;
  onClose: () => void;
  onOpenInCraftCoach?: (itemText: string, slot: string) => void;
}

function fmtSignedPct(val: number, suffix: string): string {
  const sign = val > 0 ? "+" : "";
  const dec = Math.abs(val) >= 10 ? 1 : 2;
  return `${sign}${val.toFixed(dec)}% ${suffix}`;
}

export function GearWorkbenchDrawer({
  slot,
  equippedItem,
  componentRecommendations,
  buildInput,
  mode,
  maxBudgetDiv,
  league,
  auditData,
  onClose,
  onOpenInCraftCoach,
}: GearWorkbenchDrawerProps) {
  const [wbTab, setWbTab] = useState<WorkbenchTab>("audit");
  const [synData, setSynData] = useState<GearSynthesizeResponse | null>(null);
  const [synLoading, setSynLoading] = useState(false);
  const [synError, setSynError] = useState<string | null>(null);
  const [pasteText, setPasteText] = useState("");
  const [cmpData, setCmpData] = useState<GearCompareResponse | null>(null);
  const [cmpLoading, setCmpLoading] = useState(false);
  const [cmpError, setCmpError] = useState<string | null>(null);
  const [copiedTier, setCopiedTier] = useState<string | null>(null);

  useEffect(() => {
    setSynData(null);
    setSynError(null);
    setCmpData(null);
    setCmpError(null);
    setPasteText("");
  }, [slot]);

  if (!slot) return null;

  const slotAudit = auditData?.slot_audits?.[slot] || synData?.current || null;
  const rarity = (equippedItem?.rarity || slotAudit?.rarity || "").toUpperCase();
  const frame = rarity === "UNIQUE" ? "unique" : rarity === "RARE" ? "rare" : "glass";

  const handleSynthesize = async () => {
    setSynLoading(true);
    setSynError(null);
    try {
      const res = await synthesizeGearApi({
        build_input: buildInput,
        slot,
        mode,
        max_budget_div: maxBudgetDiv,
        league,
      });
      setSynData(res);
    } catch (err) {
      setSynError(err instanceof Error ? err.message : "Failed to synthesize targets");
    } finally {
      setSynLoading(false);
    }
  };

  const handleCompare = async () => {
    if (!pasteText.trim()) return;
    setCmpLoading(true);
    setCmpError(null);
    try {
      const res = await compareGearItemApi({
        build_input: buildInput,
        slot,
        item_text: pasteText,
      });
      setCmpData(res);
    } catch (err) {
      setCmpError(err instanceof Error ? err.message : "Failed to compare item");
    } finally {
      setCmpLoading(false);
    }
  };

  const handleCopyRaw = async (tier: string, raw: string) => {
    try {
      await navigator.clipboard.writeText(raw);
      setCopiedTier(tier);
      window.setTimeout(() => setCopiedTier((cur) => (cur === tier ? null : cur)), 1600);
    } catch {
      // Clipboard unavailable
    }
  };

  return (
    <aside className="gear-workbench glass-sheet" aria-label={`Gear Workbench: ${slot}`}>
      <div className="wb-header">
        <div className="wb-title-row">
          <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
            <GameIcon src={equippedItem?.icon} alt={equippedItem?.name || slot} size="md" frame={frame} />
            <div style={{ minWidth: 0 }}>
              <div className="row-kicker gold">{slot}</div>
              <div
                className="inspector-title"
                style={{ fontSize: 16, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}
              >
                {equippedItem?.name || slotAudit?.name || slot}
              </div>
              <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                {equippedItem?.base_type || slotAudit?.base_type || rarity}
                {slotAudit?.is_chase_unique ? " · Chase Unique" : ""}
              </div>
            </div>
          </div>
          <button
            type="button"
            className="icon-ctrl-btn"
            onClick={onClose}
            aria-label="Close Gear Workbench"
            title="Close"
          >
            <X size={16} />
          </button>
        </div>

        {(equippedItem?.socket_count ?? 0) > 0 && (
          <div style={{ marginTop: 8 }}>
            <RuneSocketBar
              socketCount={equippedItem?.socket_count}
              runeDetails={equippedItem?.rune_details}
              showLabels
            />
          </div>
        )}

        {onOpenInCraftCoach && (
          <button
            type="button"
            className="wb-coach-bridge-btn"
            onClick={() => onOpenInCraftCoach(equippedItemToPoE2Text(slot, equippedItem), slot)}
            title="Send this equipped slot directly to Item Craft Coach"
          >
            <Wrench size={13} aria-hidden />
            <span>Craft This Slot in Craft Coach →</span>
          </button>
        )}

        <div className="inspector-tabs-wrap">
          <div className="inspector-tabs" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
            <button
              type="button"
              className={`inspector-tab-btn${wbTab === "audit" ? " active" : ""}`}
              onClick={() => setWbTab("audit")}
            >
              Mod Audit
            </button>
            <button
              type="button"
              className={`inspector-tab-btn${wbTab === "targets" ? " active" : ""}`}
              onClick={() => {
                setWbTab("targets");
                if (!synData && !synLoading) void handleSynthesize();
              }}
            >
              3P/3S Targets
            </button>
            <button
              type="button"
              className={`inspector-tab-btn${wbTab === "compare" ? " active" : ""}`}
              onClick={() => setWbTab("compare")}
            >
              Ctrl+C Test
            </button>
          </div>
        </div>
      </div>

      <div className="wb-body">
        {wbTab === "audit" && (
          <>
            {(componentRecommendations || []).filter((c) => c.slot === slot).length > 0 && (
              <>
                <div className="section-header">
                  <span>Recommended Rune / Soul Core</span>
                </div>
                <div className="glass-list">
                  {(componentRecommendations || [])
                    .filter((c) => c.slot === slot)
                    .map((c, ci) => (
                      <div key={`${c.suggested_component}-${ci}`} className="glass-row">
                        <div className="row-with-icon">
                          <GameIcon src={c.icon ?? undefined} alt={c.suggested_component} size="sm" frame="glass" />
                          <div className="row-content-flex">
                            <div className="row-title" style={{ color: "#fde68a", fontSize: 12.5 }}>
                              {c.suggested_component}
                            </div>
                            <div className="row-sub">
                              {c.stats?.[0] || ""}
                              {c.replaces ? ` · Replaces ${c.replaces}` : ""}
                            </div>
                          </div>
                        </div>
                      </div>
                    ))}
                </div>
              </>
            )}
            {!slotAudit ? (
              <div className="glass-list">
                <div className="empty-state">
                  Run <strong>Audit All Slots (PoB2)</strong> in the Gear tab or switch to{" "}
                  <strong>3P/3S Targets</strong> to measure each mod's exact DPS/EHP contribution.
                </div>
              </div>
            ) : (
              <>
                <div className="section-header">
                  <span>Equipped Mod Contributions</span>
                  <span className="section-header-accent">
                    {slotAudit.dead_mod_count > 0
                      ? `${slotAudit.dead_mod_count} dead`
                      : "All active"}
                  </span>
                </div>
                <div className="glass-list">
                  {slotAudit.mods.length === 0 ? (
                    <div className="empty-state">No explicit mods detected on this item.</div>
                  ) : (
                    slotAudit.mods.map((m, idx) => (
                      <div key={idx} className="glass-row">
                        <div className="row-top">
                          <div style={{ minWidth: 0, flex: 1 }}>
                            <div className="row-title" style={{ fontSize: 12.5, fontWeight: 500, color: m.is_dead ? "var(--text-tertiary)" : "var(--text-primary)" }}>
                              {m.line}
                            </div>
                          </div>
                          <div className="row-metric">
                            {m.is_dead ? (
                              <span className="dead-badge">Dead (0%)</span>
                            ) : (
                              <>
                                {Math.abs(m.dps_pct) >= 0.05 && (
                                  <div className="row-delta" style={{ color: m.dps_pct >= 0 ? "var(--accent-emerald)" : "var(--accent-coral)" }}>
                                    {fmtSignedPct(m.dps_pct, "DPS")}
                                  </div>
                                )}
                                {Math.abs(m.ehp_pct) >= 0.05 && (
                                  <div className="row-delta-sub" style={{ color: m.ehp_pct >= 0 ? "#93c5fd" : "var(--accent-coral)" }}>
                                    {fmtSignedPct(m.ehp_pct, "EHP")}
                                  </div>
                                )}
                              </>
                            )}
                          </div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </>
            )}
          </>
        )}

        {wbTab === "targets" && (
          <>
            <div className="section-header">
              <span>Legal PoB2 Rare Targets</span>
              <button
                type="button"
                className="glass-btn-ghost"
                disabled={synLoading}
                onClick={() => void handleSynthesize()}
              >
                {synLoading ? <Loader2 size={13} className="spin" /> : <Sparkles size={13} />}
                <span>{synLoading ? "Solving..." : "Re-solve"}</span>
              </button>
            </div>
            {synError && <div className="error-banner">{synError}</div>}
            {synLoading && !synData && (
              <div className="glass-list">
                <div className="empty-state">
                  Synthesizing legal 3P/3S targets from PoB2 ModItem.lua & verifying with lua51.dll...
                </div>
              </div>
            )}
            {synData &&
              synData.targets.map((t) => {
                const d = t.delta;
                return (
                  <div key={t.tier} className="glass-list">
                    <div className="glass-row">
                      <div className="row-top">
                        <div>
                          <div className="row-kicker gold">{t.label}</div>
                          <div className="row-title">{t.base_name}</div>
                        </div>
                        {d && (
                          <div className="row-metric">
                            <div
                              className="row-delta"
                              style={{ color: d.dps_pct >= 0 ? "var(--accent-emerald)" : "var(--accent-coral)" }}
                            >
                              {fmtSignedPct(d.dps_pct, "DPS")}
                            </div>
                            <div
                              className="row-delta-sub"
                              style={{ color: d.ehp_pct >= 0 ? "#93c5fd" : "var(--accent-coral)" }}
                            >
                              {fmtSignedPct(d.ehp_pct, "EHP")}
                            </div>
                          </div>
                        )}
                      </div>

                      <div className="row-chips" style={{ marginTop: 7 }}>
                        {t.prefixes.map((m) => (
                          <span key={m.id} className="mini-chip emerald" title={`Prefix · ilvl ${m.level}`}>
                            P: {m.lines[0]}
                          </span>
                        ))}
                        {t.suffixes.map((m) => (
                          <span key={m.id} className="mini-chip gold" title={`Suffix · ilvl ${m.level}`}>
                            S: {m.lines[0]}
                          </span>
                        ))}
                      </div>

                      {d && (
                        <div className="res-delta-grid">
                          <div className="res-mini">
                            <div className="res-mini-label">Fire</div>
                            <div className="res-mini-val" style={{ color: d.new_fire_res >= 75 ? "#6ee7b7" : "#fca5a5" }}>
                              {Math.round(d.new_fire_res)}%
                            </div>
                          </div>
                          <div className="res-mini">
                            <div className="res-mini-label">Cold</div>
                            <div className="res-mini-val" style={{ color: d.new_cold_res >= 75 ? "#6ee7b7" : "#fca5a5" }}>
                              {Math.round(d.new_cold_res)}%
                            </div>
                          </div>
                          <div className="res-mini">
                            <div className="res-mini-label">Light</div>
                            <div className="res-mini-val" style={{ color: d.new_lightning_res >= 75 ? "#6ee7b7" : "#fca5a5" }}>
                              {Math.round(d.new_lightning_res)}%
                            </div>
                          </div>
                          <div className="res-mini">
                            <div className="res-mini-label">ES Δ</div>
                            <div className="res-mini-val">
                              {d.es_delta > 0 ? `+${Math.round(d.es_delta)}` : Math.round(d.es_delta)}
                            </div>
                          </div>
                        </div>
                      )}

                      {t.warnings.length > 0 && (
                        <div style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 8 }}>
                          {t.warnings.map((w, wi) => (
                            <div key={wi} className="wb-warning-pill">
                              {w}
                            </div>
                          ))}
                        </div>
                      )}

                      <div className="wb-actions-row">
                        <a
                          href={t.trade_url}
                          target="_blank"
                          rel="noreferrer"
                          className="glass-btn-primary"
                          style={{ textDecoration: "none", height: 30, fontSize: 11.5 }}
                        >
                          <ExternalLink size={12} />
                          <span>Open PoE 2 Trade</span>
                        </a>
                        <button
                          type="button"
                          className="glass-btn-ghost"
                          style={{ height: 30, fontSize: 11.5 }}
                          onClick={() => void handleCopyRaw(t.tier, t.raw_item)}
                        >
                          {copiedTier === t.tier ? <Check size={12} /> : <Copy size={12} />}
                          <span>{copiedTier === t.tier ? "Copied" : "Copy PoB2 Item"}</span>
                        </button>
                      </div>

                      <CraftVsBuyCard
                        slot={slot || ""}
                        tier={t.tier}
                        targetMods={[...t.prefixes, ...t.suffixes].map((m) => m.lines[0] || "").filter(Boolean)}
                      />
                    </div>
                  </div>
                );
              })}
          </>
        )}

        {wbTab === "compare" && (
          <>
            <div className="section-header">
              <span>Paste In-Game Item (Ctrl+C)</span>
              <span>PoB2 Live</span>
            </div>
            <textarea
              className="wb-textarea"
              value={pasteText}
              onChange={(e) => setPasteText(e.target.value)}
              placeholder={`Item Class: Rings\nRarity: Rare\nPain Spiral\nAmethyst Ring\n--------\n+55 to maximum Energy Shield\n+40% to Cold Resistance\n+30% to Fire Resistance`}
            />
            <div className="wb-actions-row">
              <button
                type="button"
                className="glass-btn-primary"
                disabled={cmpLoading || !pasteText.trim()}
                onClick={() => void handleCompare()}
              >
                {cmpLoading ? <Loader2 size={14} className="spin" /> : <Sparkles size={14} />}
                <span>{cmpLoading ? "Evaluating..." : "Test in PoB2"}</span>
              </button>
            </div>
            {cmpError && <div className="error-banner" style={{ marginTop: 10 }}>{cmpError}</div>}
            {cmpData && (
              <div className="glass-list" style={{ marginTop: 12 }}>
                <div className="glass-row">
                  <div className="row-top">
                    <div>
                      <div className="row-kicker emerald">Exact PoB2 Swap Result</div>
                      <div className="row-title">{slot} Comparison</div>
                    </div>
                    <div className="row-metric">
                      <div
                        className="row-delta"
                        style={{ color: cmpData.delta.dps_pct >= 0 ? "var(--accent-emerald)" : "var(--accent-coral)" }}
                      >
                        {fmtSignedPct(cmpData.delta.dps_pct, "DPS")}
                      </div>
                      <div
                        className="row-delta-sub"
                        style={{ color: cmpData.delta.ehp_pct >= 0 ? "#93c5fd" : "var(--accent-coral)" }}
                      >
                        {fmtSignedPct(cmpData.delta.ehp_pct, "EHP")}
                      </div>
                    </div>
                  </div>
                  <div className="res-delta-grid">
                    <div className="res-mini">
                      <div className="res-mini-label">Fire</div>
                      <div className="res-mini-val" style={{ color: cmpData.delta.new_fire_res >= 75 ? "#6ee7b7" : "#fca5a5" }}>
                        {Math.round(cmpData.delta.new_fire_res)}%
                      </div>
                    </div>
                    <div className="res-mini">
                      <div className="res-mini-label">Cold</div>
                      <div className="res-mini-val" style={{ color: cmpData.delta.new_cold_res >= 75 ? "#6ee7b7" : "#fca5a5" }}>
                        {Math.round(cmpData.delta.new_cold_res)}%
                      </div>
                    </div>
                    <div className="res-mini">
                      <div className="res-mini-label">Light</div>
                      <div className="res-mini-val" style={{ color: cmpData.delta.new_lightning_res >= 75 ? "#6ee7b7" : "#fca5a5" }}>
                        {Math.round(cmpData.delta.new_lightning_res)}%
                      </div>
                    </div>
                    <div className="res-mini">
                      <div className="res-mini-label">ES Δ</div>
                      <div className="res-mini-val">
                        {cmpData.delta.es_delta > 0 ? `+${Math.round(cmpData.delta.es_delta)}` : Math.round(cmpData.delta.es_delta)}
                      </div>
                    </div>
                  </div>
                  {cmpData.warnings.length > 0 && (
                    <div style={{ display: "flex", flexDirection: "column", gap: 4, marginTop: 8 }}>
                      {cmpData.warnings.map((w, wi) => (
                        <div key={wi} className="wb-warning-pill">
                          {w}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </>
        )}
      </div>
    </aside>
  );
}
