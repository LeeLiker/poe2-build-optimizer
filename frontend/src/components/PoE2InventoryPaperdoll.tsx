import React, { useState } from "react";
import { Check, FlaskConical, Shield, Sparkles, Trash2, Wrench } from "lucide-react";
import type {
  OverlayCurrencyChip,
  OverlayLootTrayItem,
  OverlaySlotItem,
} from "../types/studio";
import { GameIcon } from "./GameIcon";

export interface PoE2InventoryPaperdollProps {
  slots: Record<string, OverlaySlotItem | null>;
  lootTray: OverlayLootTrayItem[];
  currencyStrip: OverlayCurrencyChip[];
  hasWeaponSwap: boolean;
  selectedSlot: string | null;
  onSelectSlot: (slot: string) => void;
  selectedTrayId: string | null;
  onSelectTrayItem: (item: OverlayLootTrayItem | null) => void;
  onEquipTrayItem?: (item: OverlayLootTrayItem) => void;
  onCraftTrayItem?: (item: OverlayLootTrayItem) => void;
  onCompareTrayItem?: (item: OverlayLootTrayItem) => void;
  onRemoveTrayItem?: (itemId: string) => void;
  onClearTray?: () => void;
  gothic?: boolean;
}

const SLOT_SILHOUETTE: Record<string, string> = {
  "Weapon 1": "/api/pob-assets/icon_weapon.png",
  "Weapon 1 Swap": "/api/pob-assets/icon_weapon_swap.png",
  "Weapon 2": "/api/pob-assets/icon_shield.png",
  "Weapon 2 Swap": "/api/pob-assets/icon_shield_swap.png",
  Helmet: "/api/pob-assets/icon_helmet.png",
  "Body Armour": "/api/pob-assets/icon_body_armour.png",
  Amulet: "/api/pob-assets/icon_amulet.png",
  "Ring 1": "/api/pob-assets/icon_ring_left.png",
  "Ring 2": "/api/pob-assets/icon_ring_right.png",
  Gloves: "/api/pob-assets/icon_gloves.png",
  Belt: "/api/pob-assets/icon_belt.png",
  Boots: "/api/pob-assets/icon_boots.png",
};

function rarityClass(rarity?: string): string {
  const r = (rarity || "").toLowerCase();
  if (r === "unique") return "ov-rar-unique";
  if (r === "rare") return "ov-rar-rare";
  if (r === "magic") return "ov-rar-magic";
  return "ov-rar-normal";
}

function frameForRarity(rarity?: string): "unique" | "rare" | "glass" {
  const r = (rarity || "").toLowerCase();
  if (r === "unique") return "unique";
  if (r === "rare") return "rare";
  return "glass";
}

function buildTooltip(item: OverlaySlotItem | null, slot: string): string {
  if (!item) return `${slot} (Empty)`;
  const lines = [
    `${item.name}${item.base_type && item.base_type !== item.name ? ` — ${item.base_type}` : ""}`,
    `${item.rarity} · ilvl ${item.item_level} · Score ${item.score}/100`,
    item.upgrade_hint,
  ];
  if (item.explicits.length > 0) {
    lines.push("────────", ...item.explicits.slice(0, 6));
  }
  return lines.join("\n");
}

interface TileProps {
  areaClass: string;
  slotKey: string;
  shortLabel: string;
  item: OverlaySlotItem | null;
  selected: boolean;
  highlighted: boolean;
  tall?: boolean;
  onSelect: (slot: string) => void;
  weaponSet?: 1 | 2;
  onWeaponSetChange?: (ws: 1 | 2) => void;
  hasWeaponSwap?: boolean;
  gothic?: boolean;
}

const EquipSlotTile: React.FC<TileProps> = ({
  areaClass,
  slotKey,
  shortLabel,
  item,
  selected,
  highlighted,
  tall = false,
  onSelect,
  weaponSet,
  onWeaponSetChange,
  hasWeaponSwap,
  gothic = true,
}) => {
  const [silError, setSilError] = useState(false);
  const bandClass = item ? `ov-band-${item.band}` : "ov-band-empty";
  const silSrc = SLOT_SILHOUETTE[slotKey];

  const tileBtn = (
    <button
      type="button"
      className={`ov-slot ${tall ? "ov-slot-tall" : ""} ${bandClass} ${item ? rarityClass(item.rarity) : ""} ${selected ? "ov-slot-selected" : ""} ${highlighted ? "ov-slot-highlight" : ""}`}
      onClick={() => onSelect(slotKey)}
      title={buildTooltip(item, slotKey)}
    >
      {item?.is_override && <span className="ov-sync-dot" title="Synced in-game via Ctrl+C">SYNC</span>}
      {item?.corrupted && (
        <span className="ov-corr-tag" title="Corrupted">
          {gothic ? (
            <img src="/api/pob-assets/vaalitemicon.png" alt="Corrupted" className="ov-vaal-mini" />
          ) : (
            "C"
          )}
        </span>
      )}

      {item ? (
        <>
          <GameIcon
            src={item.icon}
            alt={item.name}
            size={tall ? "lg" : "md"}
            frame={frameForRarity(item.rarity)}
          />
          {item.socket_count > 0 && (
            <div className="ov-sockets" aria-label={`${item.socket_count} rune sockets`}>
              {Array.from({ length: Math.min(item.socket_count, 3) }).map((_, i) => (
                <span
                  key={i}
                  className={`ov-socket-pip ${item.socketed_runes[i] ? "filled" : ""}`}
                  title={item.socketed_runes[i] || "Empty Rune Socket"}
                />
              ))}
            </div>
          )}
          <span className="ov-slot-name">{item.name}</span>
          <span className={`ov-score-pip ov-score-${item.band}`}>
            {item.is_bis ? "BiS" : item.score}
          </span>
        </>
      ) : silSrc && !silError ? (
        <>
          <img
            src={silSrc}
            alt={shortLabel}
            className="ov-slot-silhouette"
            onError={() => setSilError(true)}
          />
          <span className="ov-slot-empty-sub">{shortLabel}</span>
        </>
      ) : (
        <span className="ov-slot-empty-lbl">{shortLabel}</span>
      )}
    </button>
  );

  if (weaponSet && onWeaponSetChange) {
    return (
      <div className={`ov-weapon-col ${areaClass}`}>
        <div className="ov-weapon-plaque" title="Switch Weapon Set I / II">
          <button
            type="button"
            className={`ov-plaque-btn ${weaponSet === 1 ? "active" : ""}`}
            onClick={() => onWeaponSetChange(1)}
          >
            I
          </button>
          <button
            type="button"
            className={`ov-plaque-btn ${weaponSet === 2 ? "active" : ""}`}
            onClick={() => onWeaponSetChange(2)}
            title={hasWeaponSwap ? "Show Swap Weapons (Set II)" : "Weapon Set II (Empty)"}
          >
            II
          </button>
        </div>
        {tileBtn}
      </div>
    );
  }

  return <div className={`ov-slot-wrap ${areaClass}`}>{tileBtn}</div>;
};

export const PoE2InventoryPaperdoll: React.FC<PoE2InventoryPaperdollProps> = ({
  slots,
  lootTray,
  currencyStrip,
  hasWeaponSwap,
  selectedSlot,
  onSelectSlot,
  selectedTrayId,
  onSelectTrayItem,
  onEquipTrayItem,
  onCraftTrayItem,
  onCompareTrayItem,
  onRemoveTrayItem,
  onClearTray,
  gothic = true,
}) => {
  const [weaponSet, setWeaponSet] = useState<1 | 2>(1);

  const leftWeaponKey = weaponSet === 1 ? "Weapon 1" : "Weapon 1 Swap";
  const rightWeaponKey = weaponSet === 1 ? "Weapon 2" : "Weapon 2 Swap";
  const activeTray = lootTray.find((x) => x.id === selectedTrayId) ?? null;
  const highlightSlot = activeTray?.slot ?? null;

  const flaskCharmKeys = [
    { key: "Flask 1", label: "F1", kind: "flask", tint: "crimson" },
    { key: "Flask 2", label: "F2", kind: "flask", tint: "sapphire" },
    { key: "Charm 1", label: "C1", kind: "charm", tint: "amber" },
    { key: "Charm 2", label: "C2", kind: "charm", tint: "ruby" },
    { key: "Charm 3", label: "C3", kind: "charm", tint: "emerald" },
  ];

  const bagCells: Array<OverlayLootTrayItem | null> = Array.from({ length: 12 }, (_, idx) => lootTray[idx] ?? null);

  return (
    <div className="ov-inv-shell">
      {/* Ornate Stone Fresco Paperdoll Stage */}
      <div className="ov-pd-stage">
        {!gothic && (
          <div className="ov-inv-crest">
            <span className="ov-crest-wing" />
            <span className="ov-crest-title">INVENTORY</span>
            <span className="ov-crest-wing" />
          </div>
        )}

        <div className="ov-pd-grid">
          <EquipSlotTile
            areaClass="ov-area-w1"
            slotKey={leftWeaponKey}
            shortLabel={weaponSet === 1 ? "Weapon I" : "Swap I"}
            item={slots[leftWeaponKey] ?? null}
            selected={selectedSlot === leftWeaponKey}
            highlighted={highlightSlot === leftWeaponKey}
            tall
            weaponSet={weaponSet}
            onWeaponSetChange={setWeaponSet}
            hasWeaponSwap={hasWeaponSwap}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-helm"
            slotKey="Helmet"
            shortLabel="Helm"
            item={slots["Helmet"] ?? null}
            selected={selectedSlot === "Helmet"}
            highlighted={highlightSlot === "Helmet"}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-amulet"
            slotKey="Amulet"
            shortLabel="Amulet"
            item={slots["Amulet"] ?? null}
            selected={selectedSlot === "Amulet"}
            highlighted={highlightSlot === "Amulet"}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-ring1"
            slotKey="Ring 1"
            shortLabel="Ring 1"
            item={slots["Ring 1"] ?? null}
            selected={selectedSlot === "Ring 1"}
            highlighted={highlightSlot === "Ring 1"}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-body"
            slotKey="Body Armour"
            shortLabel="Body"
            item={slots["Body Armour"] ?? null}
            selected={selectedSlot === "Body Armour"}
            highlighted={highlightSlot === "Body Armour"}
            tall
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-ring2"
            slotKey="Ring 2"
            shortLabel="Ring 2"
            item={slots["Ring 2"] ?? null}
            selected={selectedSlot === "Ring 2"}
            highlighted={highlightSlot === "Ring 2"}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-gloves"
            slotKey="Gloves"
            shortLabel="Gloves"
            item={slots["Gloves"] ?? null}
            selected={selectedSlot === "Gloves"}
            highlighted={highlightSlot === "Gloves"}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-belt"
            slotKey="Belt"
            shortLabel="Belt"
            item={slots["Belt"] ?? null}
            selected={selectedSlot === "Belt"}
            highlighted={highlightSlot === "Belt"}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-boots"
            slotKey="Boots"
            shortLabel="Boots"
            item={slots["Boots"] ?? null}
            selected={selectedSlot === "Boots"}
            highlighted={highlightSlot === "Boots"}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
          <EquipSlotTile
            areaClass="ov-area-w2"
            slotKey={rightWeaponKey}
            shortLabel={weaponSet === 1 ? "Off-Hand" : "Swap II"}
            item={slots[rightWeaponKey] ?? null}
            selected={selectedSlot === rightWeaponKey}
            highlighted={highlightSlot === rightWeaponKey}
            tall
            weaponSet={weaponSet}
            onWeaponSetChange={setWeaponSet}
            hasWeaponSwap={hasWeaponSwap}
            gothic={gothic}
            onSelect={onSelectSlot}
          />
        </div>

        {/* 5 Tall Flask & Charm Recessed Wells */}
        <div className="ov-fc-row">
          {flaskCharmKeys.map((fc) => {
            const item = slots[fc.key] ?? null;
            return (
              <button
                key={fc.key}
                type="button"
                className={`ov-fc-cell ${fc.kind} tint-${fc.tint} ${selectedSlot === fc.key ? "ov-slot-selected" : ""}`}
                onClick={() => onSelectSlot(fc.key)}
                title={buildTooltip(item, fc.key)}
              >
                {item?.icon ? (
                  <GameIcon src={item.icon} alt={item.name} size="sm" frame="none" />
                ) : gothic && fc.key === "Flask 1" ? (
                  <img src="/ui-gothic/flask_life_bottle.png" alt="Life Flask" className="ov-flask-art" />
                ) : gothic && fc.key === "Flask 2" ? (
                  <img src="/ui-gothic/flask_mana_bottle.png" alt="Mana Flask" className="ov-flask-art" />
                ) : fc.kind === "flask" ? (
                  <div className={`ov-bottle-glow ${fc.tint}`}>
                    <FlaskConical size={19} />
                  </div>
                ) : (
                  <div className={`ov-bottle-glow ${fc.tint}`}>
                    <Shield size={17} />
                  </div>
                )}
                <span className="ov-fc-label">{item ? item.name.slice(0, 8) : fc.label}</span>
              </button>
            );
          })}
        </div>

        {/* Recessed Corner Currency Counter Tiles */}
        {currencyStrip.length > 0 && (
          <div className="ov-curr-strip">
            {currencyStrip.map((c) => (
              <div
                key={c.name}
                className="ov-curr-chip"
                title={`${c.name}: ${c.price_ex} ex (${c.price_div} div)`}
              >
                <span className="ov-curr-count">
                  {c.price_ex >= 100 ? Math.round(c.price_ex) : c.price_ex.toFixed(1)}
                </span>
                <GameIcon src={c.icon ?? undefined} alt={c.name} size="xs" frame="none" />
                <span className="ov-curr-short">{c.short}</span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Bottom 12-Slot Recessed Stone Bag Grid (6x2) */}
      <div className="ov-tray-wrap">
        <div className="ov-tray-head">
          <span>SCANNED LOOT TRAY ({lootTray.length}/12)</span>
          {lootTray.length > 0 && onClearTray && (
            <button type="button" className="ov-tray-clear" onClick={onClearTray} title="Clear Loot Tray">
              Clear
            </button>
          )}
        </div>
        <div className="ov-tray-grid">
          {bagCells.map((cell, idx) => {
            if (!cell) {
              return <div key={`empty-${idx}`} className="ov-tray-cell empty" />;
            }
            const isSel = selectedTrayId === cell.id;
            const dps = cell.dps_pct;
            return (
              <button
                key={cell.id}
                type="button"
                className={`ov-tray-cell filled ${rarityClass(cell.rarity)} ${isSel ? "selected" : ""}`}
                onClick={() => onSelectTrayItem(isSel ? null : cell)}
                title={`${cell.name} (${cell.slot})${dps != null ? ` · DPS ${dps >= 0 ? "+" : ""}${dps.toFixed(1)}%` : ""}`}
              >
                <GameIcon src={cell.icon ?? undefined} alt={cell.name} size="sm" frame={frameForRarity(cell.rarity)} />
                {dps != null && (
                  <span className={`ov-tray-badge ${dps >= 0 ? "pos" : "neg"}`}>
                    {dps >= 0 ? "+" : ""}{dps.toFixed(0)}%
                  </span>
                )}
              </button>
            );
          })}
        </div>

        {activeTray && (
          <div className="ov-tray-actions">
            <div className="ov-tray-info">
              <strong>{activeTray.name}</strong>
              <span>{activeTray.slot} · {activeTray.rarity}</span>
            </div>
            <div className="ov-tray-btns">
              {onCompareTrayItem && (
                <button type="button" className="ov-act-btn" onClick={() => onCompareTrayItem(activeTray)}>
                  <Sparkles size={11} /> Eval
                </button>
              )}
              {onEquipTrayItem && (
                <button type="button" className="ov-act-btn emerald" onClick={() => onEquipTrayItem(activeTray)}>
                  <Check size={11} /> Equip
                </button>
              )}
              {onCraftTrayItem && (
                <button type="button" className="ov-act-btn gold" onClick={() => onCraftTrayItem(activeTray)}>
                  <Wrench size={11} /> Craft
                </button>
              )}
              {onRemoveTrayItem && (
                <button type="button" className="ov-act-btn coral" onClick={() => onRemoveTrayItem(activeTray.id)} title="Remove">
                  <Trash2 size={11} />
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default PoE2InventoryPaperdoll;
