import { useEffect, useState } from "react";
import { Hammer, ShoppingCart } from "lucide-react";
import { fetchCraftVsBuy } from "../api/studioClient";
import type { CraftVsBuyResponse } from "../types/studio";
import { GameIcon } from "./GameIcon";

export interface CraftVsBuyCardProps {
  slot: string;
  targetMods: string[];
  tier: string;
}

function resolveTier(tier: string): "budget" | "mid" | "endgame" {
  const lower = tier.toLowerCase();
  if (lower.includes("budget")) return "budget";
  if (lower.includes("endgame")) return "endgame";
  return "mid";
}

export function CraftVsBuyCard({ slot, targetMods, tier }: CraftVsBuyCardProps) {
  const [data, setData] = useState<CraftVsBuyResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [showRecipe, setShowRecipe] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setData(null);
    setShowRecipe(false);

    const budget_tier = resolveTier(tier);

    fetchCraftVsBuy({ slot, target_mods: targetMods, budget_tier })
      .then((res) => {
        if (!cancelled) {
          setData(res);
          setLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setData(null);
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [slot, tier, targetMods]);

  if (loading) {
    return (
      <div className="cvb-card cvb-loading">
        <span className="cvb-muted">Estimating craft EV...</span>
      </div>
    );
  }

  if (!data) return null;

  const verdictClass =
    data.verdict === "CRAFT"
      ? "cvb-verdict craft"
      : data.verdict === "BUY"
        ? "cvb-verdict buy"
        : "cvb-verdict close";

  const maxDiv = Math.max(data.craft_cost_div, data.estimated_buy_div, 0.01);
  const craftPct = Math.min(100, (data.craft_cost_div / maxDiv) * 100);
  const buyPct = Math.min(100, (data.estimated_buy_div / maxDiv) * 100);
  const savingsLabel =
    data.savings_div >= 0.01
      ? `Crafting saves ~${data.savings_div.toFixed(2)} div`
      : data.savings_div <= -0.01
        ? `Buying saves ~${Math.abs(data.savings_div).toFixed(2)} div`
        : "Craft and buy are roughly even";

  return (
    <div className="cvb-card">
      <div className="cvb-header">
        <span className="cvb-title">Craft EV vs Buy</span>
        <span className={verdictClass}>{data.verdict}</span>
      </div>

      <div className="cvb-metrics">
        <div className="cvb-metric">
          <Hammer size={13} />
          <span>Craft: ~{data.craft_cost_div.toFixed(2)} div</span>
        </div>
        <div className="cvb-metric">
          <ShoppingCart size={13} />
          <span>Buy: ~{data.estimated_buy_div.toFixed(2)} div</span>
        </div>
      </div>

      <div className="cvb-bar-wrap">
        <div className="cvb-bar-row">
          <span className="cvb-bar-label">Craft</span>
          <div className="cvb-bar-track">
            <div className={`cvb-bar-fill ${data.verdict === "CRAFT" ? "craft-win" : "craft-neutral"}`} style={{ width: `${craftPct}%` }} />
          </div>
        </div>
        <div className="cvb-bar-row">
          <span className="cvb-bar-label">Buy</span>
          <div className="cvb-bar-track">
            <div className={`cvb-bar-fill ${data.verdict === "BUY" ? "buy-win" : "buy-neutral"}`} style={{ width: `${buyPct}%` }} />
          </div>
        </div>
        <div className="cvb-savings-note">{savingsLabel}</div>
      </div>

      {data.socket_upgrade && (
        <div className="cvb-socket-pill">
          <GameIcon src={data.socket_upgrade.icon ?? undefined} alt={data.socket_upgrade.name} size="xs" frame="none" />
          <span>
            Finish ({data.socket_upgrade.kind}): <strong>{data.socket_upgrade.name}</strong>
          </span>
        </div>
      )}

      <button
        className="cvb-toggle"
        onClick={() => setShowRecipe((v) => !v)}
        type="button"
      >
        {showRecipe ? "Hide recipe ▴" : "Show recipe ▾"}
      </button>

      {showRecipe && (
        <div className="cvb-recipe">
          <ol className="cvb-steps">
            {data.steps.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
          <div className="cvb-materials">
            {data.materials.map((mat) => (
              <span className="cvb-material-pill" key={mat.name}>
                <GameIcon src={mat.icon ?? undefined} alt={mat.name} size="xs" frame="none" />
                {mat.qty}× {mat.name} ({mat.total_ex >= 10 ? Math.round(mat.total_ex) : mat.total_ex.toFixed(1)} ex)
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
