import { RefreshCw } from "lucide-react";
import type { EconomyStatus } from "../types/optimizer";
import { GameIcon } from "./GameIcon";

interface EconomyTabProps {
  status: EconomyStatus | null;
  syncing: boolean;
  onSync: () => void;
}

function formatFetchedAt(fetchedAt: number | null): string {
  if (fetchedAt === null || fetchedAt === undefined) return "Never";
  return new Date(fetchedAt * 1000).toLocaleString();
}

const RATE_LABELS: Record<string, string> = {
  ex_per_div: "Exalted / Divine",
  chaos_per_div: "Chaos / Divine",
  ex_per_chaos: "Exalted / Chaos",
};

function formatRate(val: number): string {
  if (!Number.isFinite(val)) return "—";
  return val >= 100 ? val.toFixed(1) : val.toFixed(2);
}

export function EconomyTab({ status, syncing, onSync }: EconomyTabProps) {
  const rateEntries: Array<[string, number]> = Object.entries(status?.rates ?? {});
  const icons = status?.currency_icons || {};
  const divOrb = icons["Divine Orb"];
  const exOrb = icons["Exalted Orb"];
  const chaosOrb = icons["Chaos Orb"];
  const exPerDiv = status?.rates?.ex_per_div ?? status?.rates?.divine;
  const topCurrencies = status?.top_currencies || [];

  const rateIcon = (key: string) => {
    if (key === "ex_per_div") return divOrb;
    if (key === "chaos_per_div") return chaosOrb;
    return exOrb;
  };

  return (
    <div>
      <div className="section-header">
        <span>Live League Rates</span>
        <button
          type="button"
          className="glass-btn-ghost"
          onClick={onSync}
          disabled={syncing}
        >
          <RefreshCw size={13} className={syncing ? "spin" : undefined} />
          Sync
        </button>
      </div>

      <div className="glass-list">
        <div className="kpi-grid">
          <div className="kpi-cell">
            <div className="kpi-label">League</div>
            <div className="kpi-value" style={{ fontSize: "13px" }}>
              {status?.league || "Offline"}
            </div>
          </div>
          <div className="kpi-cell">
            <div className="kpi-label">Divine Rate</div>
            <div className="kpi-value price-with-orb" style={{ color: "var(--accent-gold)", justifyContent: "flex-start" }}>
              {divOrb && <GameIcon src={divOrb} alt="Divine Orb" size="sm" frame="none" />}
              <span>{exPerDiv !== undefined ? `${Math.round(exPerDiv)} ex` : "—"}</span>
            </div>
          </div>
          <div className="kpi-cell">
            <div className="kpi-label">Currencies</div>
            <div className="kpi-value">{status?.currency_count ?? 0}</div>
          </div>
          <div className="kpi-cell">
            <div className="kpi-label">Uniques</div>
            <div className="kpi-value">{status?.unique_count ?? 0}</div>
          </div>
        </div>
      </div>

      <div className="section-header">
        <span>Exchange Rates</span>
        <span className="section-header-accent">
          {formatFetchedAt(status?.fetched_at ?? null)}
        </span>
      </div>

      <div className="glass-list">
        {rateEntries.length === 0 ? (
          <div className="empty-state">No exchange rates loaded. Sync to fetch live prices.</div>
        ) : (
          rateEntries.map(([currency, rate]) => (
            <div key={currency} className="glass-row">
              <div className="row-top" style={{ alignItems: "center" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <GameIcon src={rateIcon(currency)} alt={currency} size="sm" frame="none" />
                  <div className="row-title">{RATE_LABELS[currency] || currency}</div>
                </div>
                <div className="row-metric">
                  <div className="row-price" style={{ color: "var(--text-primary)", fontWeight: 600 }}>
                    {formatRate(rate)}
                  </div>
                </div>
              </div>
            </div>
          ))
        )}
      </div>

      {topCurrencies.length > 0 && (
        <>
          <div className="section-header">
            <span>Top Currencies</span>
            <span className="section-header-accent">{topCurrencies.length}</span>
          </div>
          <div className="glass-list">
            {topCurrencies.map((c) => {
              const isHigh = c.price_div >= 1;
              return (
                <div key={c.name} className="glass-row">
                  <div className="row-top" style={{ alignItems: "center" }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 9, minWidth: 0 }}>
                      <GameIcon src={c.icon} alt={c.name} size="sm" frame="glass" />
                      <div className="row-title" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                        {c.name}
                      </div>
                    </div>
                    <div className="row-metric">
                      <div className="row-price price-with-orb" style={{ color: isHigh ? "var(--accent-gold)" : "var(--text-primary)", fontWeight: 600 }}>
                        {isHigh ? `${c.price_div.toFixed(1)} div` : `${c.price_ex.toFixed(c.price_ex >= 10 ? 0 : 1)} ex`}
                        {isHigh && divOrb && <GameIcon src={divOrb} alt="div" size="xs" frame="none" />}
                        {!isHigh && exOrb && <GameIcon src={exOrb} alt="ex" size="xs" frame="none" />}
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
