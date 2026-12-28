import React from "react";

function headerPrefix(rarity?: string): string {
  const r = (rarity || "").trim().toLowerCase();
  if (r === "unique") return "itemsheaderunique";
  if (r === "rare") return "itemsheaderrare";
  if (r === "magic") return "itemsheadermagic";
  return "itemsheaderwhite";
}

function separatorAsset(rarity?: string): string {
  const r = (rarity || "").trim().toLowerCase();
  if (r === "unique") return "/api/pob-assets/itemsseparatorunique.png";
  if (r === "rare") return "/api/pob-assets/itemsseparatorrare.png";
  if (r === "magic") return "/api/pob-assets/itemsseparatormagic.png";
  return "/api/pob-assets/itemsseparatorwhite.png";
}

function rarityToneClass(rarity?: string): string {
  const r = (rarity || "").trim().toLowerCase();
  if (r === "unique") return "poe-rar-unique";
  if (r === "rare") return "poe-rar-rare";
  if (r === "magic") return "poe-rar-magic";
  return "poe-rar-normal";
}

export interface PoE2ItemHeaderProps {
  name: string;
  baseType?: string;
  rarity?: string;
  rightBadge?: React.ReactNode;
}

export const PoE2ItemHeader: React.FC<PoE2ItemHeaderProps> = ({
  name,
  baseType,
  rarity,
  rightBadge,
}) => {
  const p = headerPrefix(rarity);
  const showBase = Boolean(baseType && baseType.trim().toLowerCase() !== name.trim().toLowerCase());
  return (
    <div className={`poe-tt-header ${rarityToneClass(rarity)}`}>
      <img
        className="poe-tt-cap left"
        src={`/api/pob-assets/${p}left.png`}
        alt=""
        aria-hidden="true"
      />
      <div
        className="poe-tt-mid"
        style={{ backgroundImage: `url("/api/pob-assets/${p}middle.png")` }}
      >
        <span className="poe-tt-name">{name}</span>
        {showBase && <span className="poe-tt-base">{baseType}</span>}
      </div>
      <img
        className="poe-tt-cap right"
        src={`/api/pob-assets/${p}right.png`}
        alt=""
        aria-hidden="true"
      />
      {rightBadge && <div className="poe-tt-badge">{rightBadge}</div>}
    </div>
  );
};

export const PoE2Separator: React.FC<{ rarity?: string }> = ({ rarity }) => (
  <div className="poe-tt-sep-wrap" aria-hidden="true">
    <img className="poe-tt-sep" src={separatorAsset(rarity)} alt="" />
  </div>
);
