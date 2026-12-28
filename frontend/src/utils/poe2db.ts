/** Generate a direct PoE2DB wiki URL for any PoE 2 skill, unique, currency, rune, or notable. */
export function poe2dbUrl(name: string, kind: "item" | "passive_tree" = "item"): string {
  if (kind === "passive_tree") {
    return "https://poe2db.tw/us/Passive_Skill_Tree";
  }
  const cleaned = name
    .replace(/\s*\(Level\s+\d+\)\s*$/i, "")
    .trim();
  if (!cleaned) return "https://poe2db.tw/us/";
  const slug = cleaned.replace(/\s+/g, "_");
  const encoded = encodeURIComponent(slug).replace(/%27/g, "'").replace(/%5F/gi, "_");
  return `https://poe2db.tw/us/${encoded}`;
}
