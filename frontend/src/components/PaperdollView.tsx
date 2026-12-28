import React from "react";
import { AlertTriangle, MapPin } from "lucide-react";
import type { AccessoryAuditResponse, EquippedItem, GearAuditResponse } from "../types/optimizer";
import { GameIcon } from "./GameIcon";
import { RuneSocketBar } from "./RuneSocketBar";

export interface PaperdollViewProps {
  slotScores: Record<string, number>;
  equippedItems?: Record<string, EquippedItem>;
  auditData?: GearAuditResponse | null;
  accessories?: AccessoryAuditResponse | null;
  selectedSlot: string | null;
  onSelectSlot: (slot: string) => void;
  onFocusJewel?: (nodeId: number, radius: number, name: string) => void;
}

type ScoreBand = "low" | "mid" | "high";

function getScoreBand(score: number): ScoreBand {
  if (score < 45) return "low";
  if (score < 85) return "mid";
  return "high";
}

function getFrame(eq?: EquippedItem, isChase?: boolean): "unique" | "rare" | "glass" {
  if (!eq) return "glass";
  const rar = (eq.rarity || "").toLowerCase();
  if (isChase || rar === "unique") return "unique";
  if (rar === "rare") return "rare";
  return "glass";
}

function rimClass(band: ScoreBand): string {
  switch (band) {
    case "low":
      return "paperdoll-rim-low";
    case "mid":
      return "paperdoll-rim-mid";
    case "high":
      return "paperdoll-rim-high";
  }
}

function statusDotClass(status: string): string {
  switch (status) {
    case "good":
      return "paperdoll-dot-good";
    case "warn":
      return "paperdoll-dot-warn";
    case "missing":
      return "paperdoll-dot-missing";
    default:
      return "paperdoll-dot-missing";
  }
}

interface SlotTileProps {
  slot: string;
  isTall?: boolean;
  score: number;
  eq?: EquippedItem;
  isChase?: boolean;
  deadCount?: number;
  selected: boolean;
  onSelect: (slot: string) => void;
}

const SlotTile: React.FC<SlotTileProps> = ({
  slot,
  isTall = false,
  score,
  eq,
  isChase = false,
  deadCount = 0,
  selected,
  onSelect,
}) => {
  const band = getScoreBand(score);
  const frame = getFrame(eq, isChase);

  return (
    <div
      className={`paperdoll-slot ${isTall ? "paperdoll-slot-tall" : ""} ${selected ? "paperdoll-slot-selected" : ""} ${rimClass(band)}`}
      onClick={() => onSelect(slot)}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") onSelect(slot); }}
      title={eq?.name || slot}
    >
      <GameIcon src={eq?.icon} alt={eq?.name || slot} size={isTall ? "md" : "sm"} frame={frame} />
      <RuneSocketBar socketCount={eq?.socket_count} runeDetails={eq?.rune_details} compact />
      <span className="paperdoll-slot-label">{slot}</span>
      {eq?.name && <span className="paperdoll-slot-item-name">{eq.name}</span>}
      <span className="paperdoll-slot-badge">
        {isChase ? (
          <span className="paperdoll-badge-bis">BiS</span>
        ) : deadCount > 0 ? (
          <span className="paperdoll-badge-dead">{deadCount} dead</span>
        ) : (
          <span className="paperdoll-badge-score">{Math.round(score)}</span>
        )}
      </span>
    </div>
  );
};

const FLASK_CHARMS_SLOTS = ["Flask 1", "Flask 2", "Charm 1", "Charm 2", "Charm 3"] as const;
const FLASK_CHARMS_SHORT: Record<string, string> = {
  "Flask 1": "F1",
  "Flask 2": "F2",
  "Charm 1": "C1",
  "Charm 2": "C2",
  "Charm 3": "C3",
};

const MAIN_GEAR_SLOTS: { slot: string; isTall?: boolean }[] = [
  { slot: "Weapon 1", isTall: true },
  { slot: "Helmet" },
  { slot: "Weapon 2", isTall: true },
  { slot: "Body Armour" },
  { slot: "Gloves" },
  { slot: "Belt" },
  { slot: "Boots" },
];

const JEWELRY_SLOTS = ["Ring 1", "Amulet", "Ring 2"] as const;

export const PaperdollView: React.FC<PaperdollViewProps> = ({
  slotScores,
  equippedItems,
  auditData,
  accessories,
  selectedSlot,
  onSelectSlot,
  onFocusJewel,
}) => {
  const jewels = accessories?.jewels ?? [];
  const emptySockets = accessories?.empty_sockets ?? [];
  const hasJewels = jewels.length > 0 || emptySockets.length > 0;
  const warnings = accessories?.summary?.warnings ?? [];

  return (
    <div className="paperdoll-view">
      {/* Main Gear Grid */}
      <div className="paperdoll-grid">
        {MAIN_GEAR_SLOTS.map(({ slot, isTall }) => {
          const sa = auditData?.slot_audits?.[slot];
          return (
            <SlotTile
              key={slot}
              slot={slot}
              isTall={isTall}
              score={slotScores[slot] ?? 0}
              eq={equippedItems?.[slot]}
              isChase={Boolean(sa?.is_chase_unique)}
              deadCount={sa?.dead_mod_count ?? 0}
              selected={selectedSlot === slot}
              onSelect={onSelectSlot}
            />
          );
        })}
      </div>

      {/* Jewelry Strip */}
      <div className="paperdoll-jewelry-row">
        {JEWELRY_SLOTS.map((slot) => {
          const sa = auditData?.slot_audits?.[slot];
          return (
            <SlotTile
              key={slot}
              slot={slot}
              score={slotScores[slot] ?? 0}
              eq={equippedItems?.[slot]}
              isChase={Boolean(sa?.is_chase_unique)}
              deadCount={sa?.dead_mod_count ?? 0}
              selected={selectedSlot === slot}
              onSelect={onSelectSlot}
            />
          );
        })}
      </div>

      {/* Flasks & Charms Strip */}
      {accessories && (
        <div className="paperdoll-flasks-charms">
          <span className="paperdoll-section-label">Flasks &amp; Charms</span>
          <div className="paperdoll-flasks-charms-strip">
            {FLASK_CHARMS_SLOTS.map((slot) => {
              const flaskEntry = accessories.flasks?.find((f) => f.slot === slot);
              const charmEntry = accessories.charms?.find((c) => c.slot === slot);
              const entry = flaskEntry || charmEntry;
              const status = entry?.status ?? "missing";
              const shortTag = FLASK_CHARMS_SHORT[slot] ?? slot;
              const tooltip = entry
                ? (entry.issues?.length
                    ? entry.issues.join(" ")
                    : (charmEntry?.protections?.join(", ") || entry.name || ""))
                : "";
              const eqIcon = equippedItems?.[slot]?.icon;

              return (
                <div
                  key={slot}
                  className="paperdoll-fc-tile"
                  title={tooltip}
                  onClick={() => onSelectSlot(slot)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") onSelectSlot(slot); }}
                >
                  <span className={`paperdoll-status-dot ${statusDotClass(status)}`} />
                  {eqIcon ? (
                    <GameIcon src={eqIcon} alt={entry?.name || shortTag} size="xs" frame="glass" />
                  ) : (
                    <span className="paperdoll-fc-short">{shortTag}</span>
                  )}
                  {entry?.name && <span className="paperdoll-fc-name">{entry.name}</span>}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Jewel Sockets Strip */}
      {hasJewels && (
        <div className="paperdoll-jewels-row">
          <span className="paperdoll-section-label">Jewel Sockets</span>
          <div className="paperdoll-jewels-strip">
            {jewels.map((j) => (
              <button
                key={j.node_id}
                className="paperdoll-jewel-pill"
                onClick={() => onFocusJewel?.(j.node_id, j.radius, j.name)}
                type="button"
              >
                <MapPin size={12} />
                <span className="paperdoll-jewel-name">{j.name}</span>
                {j.radius > 0 && <span className="paperdoll-jewel-radius">{j.radius}r</span>}
                {j.pob_verified && <span className="paperdoll-jewel-dps">dps%</span>}
              </button>
            ))}
            {emptySockets.map((e) => (
              <button
                key={`empty-${e.node_id}`}
                className="paperdoll-jewel-pill paperdoll-jewel-empty"
                onClick={() => onFocusJewel?.(e.node_id, 0, e.name)}
                type="button"
              >
                <MapPin size={12} />
                <span className="paperdoll-jewel-name">Empty Socket</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Summary Warning Pills */}
      {warnings.length > 0 && (
        <div className="paperdoll-warnings-bar">
          <AlertTriangle size={14} />
          {warnings.slice(0, 2).map((w, i) => (
            <span key={i} className="paperdoll-warning-pill">{w}</span>
          ))}
        </div>
      )}
    </div>
  );
};
