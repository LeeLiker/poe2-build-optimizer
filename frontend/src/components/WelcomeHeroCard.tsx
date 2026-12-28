import { Compass, MonitorSmartphone, Sparkles, X } from "lucide-react";

export interface WelcomeHeroCardProps {
  localBuildLabel?: string | null;
  analyzing: boolean;
  onLoadLiveBuild: () => void;
  onLoadSample: () => void;
  onOpenPlanner: () => void;
  onDismiss: () => void;
}

export function WelcomeHeroCard({
  localBuildLabel,
  analyzing,
  onLoadLiveBuild,
  onLoadSample,
  onOpenPlanner,
  onDismiss,
}: WelcomeHeroCardProps) {
  return (
    <div className="welcome-hero-card glass-sheet" role="dialog" aria-label="Welcome to PoE 2 Command Center">
      <button
        type="button"
        className="welcome-dismiss-btn"
        onClick={onDismiss}
        aria-label="Dismiss welcome card"
        title="Dismiss"
      >
        <X size={14} aria-hidden />
      </button>

      <div className="welcome-kicker">PoE 2 Obsidian Gold Command Center</div>
      <h2 className="welcome-title">Start Optimizing in One Click</h2>
      <p className="welcome-sub">
        Live PoB2 passive tree, DPS/EHP optimizer, skill-first build planner, Craft Coach &amp; Atlas Profit studio.
      </p>

      <div className="welcome-actions">
        <button
          type="button"
          className="welcome-action-btn primary"
          disabled={analyzing}
          onClick={onLoadLiveBuild}
        >
          <MonitorSmartphone size={17} aria-hidden />
          <div className="welcome-action-text">
            <strong>Analyze My Live PoB2 Build</strong>
            <span>{localBuildLabel ? `Detected: ${localBuildLabel}` : "Loads active Steam / local PoB2 XML"}</span>
          </div>
        </button>

        <button
          type="button"
          className="welcome-action-btn"
          disabled={analyzing}
          onClick={onLoadSample}
        >
          <Sparkles size={17} aria-hidden />
          <div className="welcome-action-text">
            <strong>Load Sample Build</strong>
            <span>Explore Lv 98 Chronomancer pobb.in demo</span>
          </div>
        </button>

        <button
          type="button"
          className="welcome-action-btn"
          onClick={onOpenPlanner}
        >
          <Compass size={17} aria-hidden />
          <div className="welcome-action-text">
            <strong>Build From a Skill</strong>
            <span>Auto-generate tree, gems &amp; leveling checklist</span>
          </div>
        </button>
      </div>
    </div>
  );
}
