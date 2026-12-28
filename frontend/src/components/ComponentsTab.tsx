import type {
  AnointRecommendation,
  CatalystRecommendation,
  ComponentRecommendation,
} from "../types/optimizer";
import { GameIcon } from "./GameIcon";
import { formatPoBDelta } from "../utils/pobFormat";
import { poe2dbUrl } from "../utils/poe2db";

interface ComponentsTabProps {
  anoints: AnointRecommendation[];
  components: ComponentRecommendation[];
  catalysts: CatalystRecommendation[];
  onFocusNode: (nodeId: number) => void;
  currencyIcons?: Record<string, string>;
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

export function ComponentsTab({
  anoints,
  components,
  catalysts,
  onFocusNode,
  currencyIcons,
}: ComponentsTabProps) {
  const divOrb = currencyIcons?.["Divine Orb"];
  const exOrb = currencyIcons?.["Exalted Orb"];
  const orbFor = (pDiv?: number | null, pEx?: number | null) => {
    if (pDiv !== null && pDiv !== undefined && pDiv >= 1) return divOrb;
    if (pEx !== null && pEx !== undefined && pEx > 0) return exOrb;
    return undefined;
  };

  return (
    <div>
      <div className="section-header">
        <span>Amulet Anoints</span>
        <span className="section-header-accent">{anoints.length}</span>
      </div>

      <div className="glass-list">
        {anoints.length === 0 ? (
          <div className="empty-state">No anoint recommendations available.</div>
        ) : (
          anoints.map((a) => {
            const orb = orbFor(a.price_div, a.price_ex);
            const d = formatPoBDelta(a, `+${Math.round(a.score)}`);
            return (
              <button
                key={a.node_id}
                type="button"
                className="glass-row clickable"
                onClick={() => onFocusNode(a.node_id)}
              >
                <div className="row-top">
                  <div className="row-title">{a.name}</div>
                  <div className="row-metric">
                    <div className="row-delta">{d.primary}</div>
                    {d.secondary && <div className="row-delta-sub">{d.secondary}</div>}
                    <div className="row-price price-with-orb">
                      {formatPrice(a.price_div, a.price_ex)}
                      {orb && <GameIcon src={orb} alt="orb" size="xs" frame="none" />}
                    </div>
                  </div>
                </div>
                {a.stats[0] && <div className="row-sub">{a.stats[0]}</div>}
                {a.recipe.length > 0 && (
                  <div className="row-chips">
                    {a.recipe.map((emotion, idx) => {
                      const emIcon = a.emotion_icons?.[idx];
                      const fullLabel = a.emotion_names?.[idx] || emotion;
                      return (
                        <span key={idx} className="emotion-chip" title={fullLabel}>
                          {emIcon && (
                            <GameIcon src={emIcon} alt={fullLabel} size="xs" frame="none" />
                          )}
                          <span>{emotion}</span>
                        </span>
                      );
                    })}
                  </div>
                )}
              </button>
            );
          })
        )}
      </div>

      <div className="section-header">
        <span>Runes &amp; Soul Cores</span>
        <span className="section-header-accent">{components.length}</span>
      </div>

      <div className="glass-list">
        {components.length === 0 ? (
          <div className="empty-state">No component recommendations available.</div>
        ) : (
          components.map((c, idx) => {
            const orb = orbFor(c.price_div, c.price_ex);
            const d = formatPoBDelta(c, `+${Math.round(c.score_delta)}`);
            return (
              <div key={`${c.slot}-${c.suggested_component}-${idx}`} className="glass-row">
                <div className="row-with-icon">
                  <GameIcon src={c.icon} alt={c.suggested_component} size="md" frame="glass" />
                  <div className="row-content-flex">
                    <div className="row-top">
                      <div style={{ minWidth: 0 }}>
                        <div className="row-kicker emerald">{c.slot}</div>
                        <div className="row-title" style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <span>{c.suggested_component}</span>
                          <a href={poe2dbUrl(c.suggested_component)} target="_blank" rel="noreferrer" className="poe2db-link">
                            PoE2DB ↗
                          </a>
                        </div>
                      </div>
                      <div className="row-metric">
                        <div className="row-delta">{d.primary}</div>
                        {d.secondary && <div className="row-delta-sub">{d.secondary}</div>}
                        <div className="row-price price-with-orb">
                          {formatPrice(c.price_div, c.price_ex)}
                          {orb && <GameIcon src={orb} alt="orb" size="xs" frame="none" />}
                        </div>
                      </div>
                    </div>
                    <div className="row-sub">
                      {c.stats[0] || ""}
                      {c.replaces ? ` · Replaces ${c.replaces}` : ""}
                    </div>
                    {c.is_empty_socket && (
                      <div className="row-chips">
                        <span className="mini-chip emerald">Empty Socket</span>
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
        <span>Breach Catalysts</span>
        <span className="section-header-accent">{catalysts.length}</span>
      </div>

      <div className="glass-list">
        {catalysts.length === 0 ? (
          <div className="empty-state">No catalyst recommendations available.</div>
        ) : (
          catalysts.map((cat, idx) => {
            const orb = orbFor(cat.price_div, cat.price_ex);
            return (
              <div key={`${cat.slot}-${cat.catalyst}-${idx}`} className="glass-row">
                <div className="row-with-icon">
                  <GameIcon src={cat.icon} alt={cat.catalyst} size="md" frame="glass" />
                  <div className="row-content-flex">
                    <div className="row-top">
                      <div style={{ minWidth: 0 }}>
                        <div className="row-kicker">{cat.slot}</div>
                        <div className="row-title" style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <span>{cat.catalyst}</span>
                          <a href={poe2dbUrl(cat.catalyst)} target="_blank" rel="noreferrer" className="poe2db-link">
                            PoE2DB ↗
                          </a>
                        </div>
                      </div>
                      <div className="row-metric">
                        <div className="row-price price-with-orb">
                          {formatPrice(cat.price_div, cat.price_ex)}
                          {orb && <GameIcon src={orb} alt="orb" size="xs" frame="none" />}
                        </div>
                      </div>
                    </div>
                    <div className="row-sub">{cat.focus}</div>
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
