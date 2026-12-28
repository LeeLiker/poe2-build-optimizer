import type { EquippedItem } from "../types/optimizer";

const SLOT_TO_ITEM_CLASS: Record<string, string> = {
  "Weapon 1": "One Hand Weapons",
  "Weapon 2": "Shields",
  "Weapon 1 Swap": "One Hand Weapons",
  "Weapon 2 Swap": "Shields",
  "Body Armour": "Body Armours",
  Helmet: "Helmets",
  Gloves: "Gloves",
  Boots: "Boots",
  Belt: "Belts",
  Amulet: "Amulets",
  "Ring 1": "Rings",
  "Ring 2": "Rings",
  "Flask 1": "Life Flasks",
  "Flask 2": "Mana Flasks",
};

const SLOT_FALLBACK_BASE: Record<string, string> = {
  "Weapon 1": "Dueling Wand",
  "Weapon 2": "Omen Crest Shield",
  "Body Armour": "Vile Robe",
  Helmet: "Kamasa Tiara",
  Gloves: "Sirenscale Gloves",
  Boots: "Sandals",
  Belt: "Fine Belt",
  Amulet: "Amber Amulet",
  "Ring 1": "Amethyst Ring",
  "Ring 2": "Topaz Ring",
};

function inferItemClass(slot: string, baseType?: string): string {
  const b = (baseType || "").toLowerCase();
  if (b.includes("wand")) return "Wands";
  if (b.includes("staff") || b.includes("quarterstaff")) return b.includes("quarterstaff") ? "Quarterstaves" : "Staves";
  if (b.includes("bow")) return "Bows";
  if (b.includes("crossbow")) return "Crossbows";
  if (b.includes("quiver")) return "Quivers";
  if (b.includes("focus")) return "Foci";
  if (b.includes("shield") || b.includes("buckler")) return "Shields";
  if (b.includes("sceptre")) return "Sceptres";
  if (b.includes("mace")) return "One Hand Maces";
  if (b.includes("sword")) return "One Hand Swords";
  if (b.includes("dagger")) return "Daggers";
  if (b.includes("axe")) return "One Hand Axes";
  if (b.includes("amulet")) return "Amulets";
  if (b.includes("ring")) return "Rings";
  if (b.includes("belt")) return "Belts";
  if (b.includes("boot") || b.includes("greaves") || b.includes("sandal") || b.includes("slipper")) return "Boots";
  if (b.includes("glove") || b.includes("gauntlet") || b.includes("mitt") || b.includes("bracer")) return "Gloves";
  if (b.includes("tiara") || b.includes("helm") || b.includes("hood") || b.includes("circlet") || b.includes("crown")) return "Helmets";
  if (b.includes("robe") || b.includes("armour") || b.includes("plate") || b.includes("vest") || b.includes("coat") || b.includes("jacket") || b.includes("mantle") || b.includes("garb") || b.includes("raiment")) return "Body Armours";
  return SLOT_TO_ITEM_CLASS[slot] || "Body Armours";
}

function normalizeRarity(rarity?: string): string {
  const r = (rarity || "").trim().toLowerCase();
  if (r === "unique") return "Unique";
  if (r === "magic") return "Magic";
  if (r === "normal") return "Normal";
  return "Rare";
}

export function equippedItemToPoE2Text(slot: string, item?: EquippedItem): string {
  const baseType = (item?.base_type || "").trim() || SLOT_FALLBACK_BASE[slot] || "Item";
  const itemClass = inferItemClass(slot, baseType);
  const rarity = normalizeRarity(item?.rarity);
  const name = (item?.name || "").trim() || `Target ${slot}`;

  const sections: string[] = [];
  const headerLines = [`Item Class: ${itemClass}`, `Rarity: ${rarity}`];
  if (name && name.toLowerCase() !== baseType.toLowerCase()) {
    headerLines.push(name);
  }
  headerLines.push(baseType);
  sections.push(headerLines.join("\n"));
  sections.push("Item Level: 82");

  const implicits = (item?.implicits || []).filter(Boolean);
  if (implicits.length > 0) {
    sections.push(implicits.map((m) => `${m} (implicit)`).join("\n"));
  }

  const explicits = (item?.explicits || []).filter(Boolean);
  if (explicits.length > 0) {
    sections.push(explicits.join("\n"));
  }

  if (item?.corrupted) {
    sections.push("Corrupted");
  }

  return sections.join("\n--------\n") + "\n";
}
