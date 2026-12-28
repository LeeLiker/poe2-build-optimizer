import { useState } from "react";
import { Loader2, Microscope } from "lucide-react";
import type {
  AccessoryAuditResponse,
  AnalyzeResponse,
  EquippedItem,
  GearAuditResponse,
} from "../types/optimizer";
import { GameIcon } from "./GameIcon";
import { PaperdollView } from "./PaperdollView";
import { RuneSocketBar } from "./RuneSocketBar";
import { formatPoBDelta } from "../utils/pobFormat";
import { poe2dbUrl } from "../utils/poe2db";

interface GearUpgradesTabProps {
  recommendations: AnalyzeResponse["item_recommendations"];
  equippedItems?: Record<string, EquippedItem>;
  exPerDiv: number;
  currencyIcons?: Record<string, string>;
  auditData?: GearAuditResponse | null;
  auditLoading?: boolean;
  workbenchSlot?: string | null;
  accessories?: AccessoryAuditResponse | null;
  onRunAudit?: () => void;
  onOpenWorkbench?: (slot: string) => void;
  onFocusJewel?: (nodeId: number, radius: number, name: string) => void;
}

function scoreBand(score: number): "low" | "mid" | "high" {
  if (score < 45) return "low";
  if (score < 85) return "mid";
  return "high";
}

function formatPrice(priceDiv: number | null | undefined, priceEx: number | null | undefined): string {
  if (priceDiv !== null && priceDiv !== undefined && priceDiv >= 1) {
    return `${priceDiv.toFixed(1)} div`;
  }
  if (priceEx !== null && priceEx !== undefined && priceEx > 0) {
    return `${Math.round(priceEx)} ex`;
  }
  return "Live";
}

export function GearUpgradesTab({
  recommendations,
  equippedItems,
  currencyIcons,
  auditData,
  auditLoading,
  workbenchSlot,
  accessories,
  onRunAudit,
  onOpenWorkbench,
  onFocusJewel,
}: GearUpgradesTabProps) {
  const [selectedSlot, setSelectedSlot] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"paperdoll" | "list">("paperdoll");

  const topDna = auditData
    ? Object.values(auditData.stat_weights)
        .filter((w) => Math.abs(w.dps_pct) >= 0.5 || Math.abs(w.ehp_pct) >= 0.5)
        .sort((a, b) => b.dps_pct + 0.85 * b.ehp_pct - (a.dps_pct + 0.85 * a.ehp_pct))
        .slice(0, 6)
    : [];

  const divOrb = currencyIcons?.["Divine Orb"];
  const exOrb = currencyIcons?.["Exalted Orb"];
  const orbFor = (pDiv?: number | null, pEx?: number | null) => {
    if (pDiv !== null && pDiv !== undefined && pDiv >= 1) return divOrb;
    if (pEx !== null && pEx !== undefined && pEx > 0) return exOrb;
    return undefined;
  };

  const slotEntries = Object.entries(recommendations.slot_scores);
  const uniqueUpgrades = selectedSlot
    ? recommendations.unique_upgrades.filter((u) => u.slot === selectedSlot)
    : recommendations.unique_upgrades;
  const rareTargets = selectedSlot
    ? recommendations.rare_targets.filter((r) => r.slot === selectedSlot)
    : recommendations.rare_targets;

  return (
    <div>
      <div className="section-header">
        <span>Equipped Gear</span>
        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <div className="view-mode-toggle glass-segmented">
            <button
              type="button"
              className={`glass-seg-btn${viewMode === "paperdoll" ? " active" : ""}`}
              style={{ height: 24, padding: "0 8px", fontSize: 10.5 }}
              onClick={() => setViewMode("paperdoll")}
            >
              Paperdoll
            </button>
            <button
              type="button"
              className={`glass-seg-btn${viewMode === "list" ? " active" : ""}`}
              style={{ height: 24, padding: "0 8px", fontSize: 10.5 }}
              onClick={() => setViewMode("list")}
            >
              List
            </button>
          </div>
          {selectedSlot !== null && (
            <button
              type="button"
              className="glass-btn-ghost"
              onClick={() => setSelectedSlot(null)}
            >
              Clear
            </button>
          )}
          {onRunAudit && (
            <button
              type="button"
              className="glass-btn-primary"
              style={{ height: 26, padding: "0 10px", fontSize: 11 }}
              disabled={auditLoading}
              onClick={onRunAudit}
            >
              {auditLoading ? <Loader2 size={12} className="spin" /> : <Microscope size={12} />}
              <span>{auditLoading ? "Auditing..." : auditData ? "Re-Audit" : "PoB2 Audit"}</span>
            </button>
          )}
        </div>
      </div>

      {topDna.length > 0 && (
        <div className="glass-list">
          <div className="dna-strip">
            {topDna.map((w) => (
              <span
                key={w.key}
                className={`mini-chip ${w.dps_pct >= w.ehp_pct ? "emerald" : "gold"}`}
                title={`${w.line} → ${w.dps_pct >= 0 ? "+" : ""}${w.dps_pct.toFixed(1)}% DPS / ${w.ehp_pct >= 0 ? "+" : ""}${w.ehp_pct.toFixed(1)}% EHP`}
              >
                {w.label} {w.dps_pct >= w.ehp_pct ? `+${w.dps_pct.toFixed(1)}% DPS` : `+${w.ehp_pct.toFixed(1)}% EHP`}
              </span>
            ))}
          </div>
        </div>
      )}

      <div className="glass-list">
        {viewMode === "paperdoll" ? (
          <PaperdollView
            slotScores={recommendations.slot_scores}
            equippedItems={equippedItems}
            auditData={auditData}
            accessories={accessories}
            selectedSlot={workbenchSlot || selectedSlot}
            onSelectSlot={(slot) => {
              setSelectedSlot(selectedSlot === slot ? null : slot);
              onOpenWorkbench?.(slot);
            }}
            onFocusJewel={onFocusJewel}
          />
        ) : (
        <div className="equipped-grid">
          {slotEntries.map(([slot, score]) => {
            const band = scoreBand(score);
            const isActive = workbenchSlot === slot || selectedSlot === slot;
            const eq = equippedItems?.[slot];
            const sa = auditData?.slot_audits?.[slot];
            const rarity = (eq?.rarity || "").toUpperCase();
            const isUnique = rarity === "UNIQUE";
            const frame = isUnique ? "unique" : rarity === "RARE" ? "rare" : "glass";
            return (
              <button
                key={slot}
                type="button"
                className={`equipped-tile ${band}${isActive ? " active" : ""}`}
                onClick={() => {
                  setSelectedSlot(selectedSlot === slot ? null : slot);
                  onOpenWorkbench?.(slot);
                }}
                title={eq ? `${slot}: ${eq.name} — Click to open Gear Workbench` : slot}
              >
                <GameIcon src={eq?.icon} alt={eq?.name || slot} size="sm" frame={frame} />
                <div className="equipped-meta">
                  <div className="equipped-slot-label">
                    <span>{slot}</span>
                    {sa?.is_chase_unique ? (
                      <span className="chase-badge">BiS</span>
                    ) : sa && sa.dead_mod_count > 0 ? (
                      <span className="dead-badge">{sa.dead_mod_count} dead</span>
                    ) : (
                      <span className="slot-score">{Math.round(score)}</span>
                    )}
                  </div>
                  <div className={`equipped-name${isUnique ? " unique" : rarity === "RARE" ? " rare" : ""}`}>
                    {eq?.name || "—"}
                  </div>
                  <RuneSocketBar socketCount={eq?.socket_count} runeDetails={eq?.rune_details} compact />
                </div>
              </button>
            );
          })}
        </div>
        )}
      </div>

      <div className="section-header">
        <span>Unique Upgrades</span>
        <span className="section-header-accent">{uniqueUpgrades.length}</span>
      </div>

      <div className="glass-list">
        {uniqueUpgrades.length === 0 ? (
          <div className="empty-state">No unique upgrades for this filter.</div>
        ) : (
          uniqueUpgrades.map((u, idx) => {
            const orb = orbFor(u.price_div, u.price_ex);
            const d = formatPoBDelta(u, `+${Math.round(u.score_delta)}`);
            return (
              <div key={`${u.slot}-${u.suggested_unique}-${idx}`} className="glass-row">
                <div className="row-with-icon">
                  <GameIcon src={u.icon} alt={u.suggested_unique} size="lg" frame="unique" />
                  <div className="row-content-flex">
                    <div className="row-top">
                      <div style={{ minWidth: 0 }}>
                        <div className="row-kicker gold">{u.slot}</div>
                        <div className="row-title" style={{ color: "#fbbf24", display: "flex", alignItems: "center", gap: 6 }}>
                          <span>{u.suggested_unique}</span>
                          <a href={poe2dbUrl(u.suggested_unique)} target="_blank" rel="noreferrer" className="poe2db-link">
                            PoE2DB ↗
                          </a>
                        </div>
                      </div>
                      <div className="row-metric">
                        <div className="row-delta">{d.primary}</div>
                        {d.secondary && <div className="row-delta-sub">{d.secondary}</div>}
                        <div className="row-price price-with-orb">
                          {formatPrice(u.price_div, u.price_ex)}
                          {orb && <GameIcon src={orb} alt="orb" size="xs" frame="none" />}
                        </div>
                      </div>
                    </div>
                    <div className="row-sub">
                      Over {u.current_item}
                      {u.listing_count !== null && u.listing_count !== undefined
                        ? ` · ${u.listing_count} listed`
                        : ""}
                    </div>
                    {u.reasons.length > 0 && (
                      <div className="row-chips">
                        {u.reasons.slice(0, 2).map((reason, rIdx) => (
                          <span key={rIdx} className="mini-chip">
                            {reason}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      <div className="section-header">
        <span>Weakest Rare Targets</span>
        <span className="section-header-accent">{rareTargets.length}</span>
      </div>

      <div className="glass-list">
        {rareTargets.length === 0 ? (
          <div className="empty-state">No rare targets for this filter.</div>
        ) : (
          rareTargets.map((r, idx) => {
            const eq = equippedItems?.[r.slot];
            return (
              <div key={`${r.slot}-${r.current_item}-${idx}`} className="glass-row">
                <div className="row-with-icon">
                  <GameIcon src={eq?.icon} alt={r.current_item} size="md" frame="rare" />
                  <div className="row-content-flex">
                    <div className="row-top">
                      <div className="row-title" style={{ color: "#fde68a" }}>
                        {r.slot} · {r.current_item}
                      </div>
                    </div>
                    <div className="row-sub">{r.reason}</div>
                    {r.priority_mods.length > 0 && (
                      <div className="row-chips">
                        {r.priority_mods.map((mod, mIdx) => (
                          <span key={mIdx} className="mini-chip">
                            {mod}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
