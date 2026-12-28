import type { PoBDeltaFields } from "../types/optimizer";

export function formatCompactNumber(val: number): string {
  if (!Number.isFinite(val)) return "0";
  const abs = Math.abs(val);
  if (abs >= 1_000_000) return `${(val / 1_000_000).toFixed(2)}M`;
  if (abs >= 10_000) return `${(val / 1_000).toFixed(1)}k`;
  if (abs >= 1_000) return `${Math.round(val).toLocaleString()}`;
  return `${Math.round(val)}`;
}

function fmtPct(pct: number, suffix: string): string {
  const sign = pct > 0 ? "+" : "";
  const decimals = Math.abs(pct) >= 10 ? 1 : 2;
  return `${sign}${pct.toFixed(decimals)}% ${suffix}`;
}

export function formatPoBDelta(
  item: PoBDeltaFields,
  fallbackLabel?: string
): { primary: string; secondary?: string; positive: boolean } {
  if (item.pob_verified) {
    const dps = Number(item.dps_pct ?? 0);
    const ehp = Number(item.ehp_pct ?? 0);
    const hasDps = Math.abs(dps) >= 0.05;
    const hasEhp = Math.abs(ehp) >= 0.05;

    if (hasDps && hasEhp) {
      return {
        primary: fmtPct(dps, "DPS"),
        secondary: fmtPct(ehp, "EHP"),
        positive: dps + 0.8 * ehp >= 0,
      };
    }
    if (hasDps) {
      return { primary: fmtPct(dps, "DPS"), positive: dps >= 0 };
    }
    if (hasEhp) {
      return { primary: fmtPct(ehp, "EHP"), positive: ehp >= 0 };
    }
    return { primary: "0.0%", positive: true };
  }
  return { primary: fallbackLabel || "—", positive: true };
}
