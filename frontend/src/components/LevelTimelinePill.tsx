import React from "react";
import { Flame } from "lucide-react";
import type { ProgressionStage } from "../types/planner";

export interface LevelTimelinePillProps {
  stage: ProgressionStage;
  onStageChange: (s: ProgressionStage) => void;
  mainPoints: number;
  ascPoints: number;
  showHeatmap: boolean;
  onToggleHeatmap: () => void;
  liveLevel?: number | null;
}

const STAGES: { key: ProgressionStage; label: string; idx: number }[] = [
  { key: "lv25", label: "Lv 25", idx: 0 },
  { key: "lv50", label: "Lv 50", idx: 1 },
  { key: "lv75", label: "Lv 75", idx: 2 },
  { key: "lv95", label: "Lv 95", idx: 3 },
];

function liveStageFor(level?: number | null): ProgressionStage | null {
  if (!level || level <= 0) return null;
  if (level <= 25) return "lv25";
  if (level <= 50) return "lv50";
  if (level <= 75) return "lv75";
  return "lv95";
}

const LevelTimelinePill: React.FC<LevelTimelinePillProps> = ({
  stage,
  onStageChange,
  mainPoints,
  ascPoints,
  showHeatmap,
  onToggleHeatmap,
  liveLevel,
}) => {
  const activeIdx = STAGES.find((s) => s.key === stage)?.idx ?? 0;
  const matchedLiveStage = liveStageFor(liveLevel);

  const handleRangeChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const idx = Number(e.target.value);
    const matched = STAGES.find((s) => s.idx === idx);
    if (matched) onStageChange(matched.key);
  };

  return (
    <div className="level-timeline-wrap">
      <div className="level-timeline-pill glass-pill">
        <div className="timeline-stages">
          {STAGES.map((s) => (
            <button
              key={s.key}
              className={`timeline-stage-btn${stage === s.key ? " active" : ""}`}
              onClick={() => onStageChange(s.key)}
              aria-pressed={stage === s.key}
              aria-label={
                matchedLiveStage === s.key
                  ? `${s.label} (matches live character level)`
                  : s.label
              }
              title={
                matchedLiveStage === s.key
                  ? "Matches your live PoE 2 character level"
                  : undefined
              }
            >
              {s.label}
              {matchedLiveStage === s.key && (
                <span className="timeline-live-dot" aria-hidden="true" />
              )}
            </button>
          ))}
        </div>

        <input
          type="range"
          className="timeline-range"
          min={0}
          max={3}
          step={1}
          value={activeIdx}
          onChange={handleRangeChange}
          aria-label="Level progression stage"
        />

        <span className="timeline-points">
          {mainPoints} pts · {ascPoints} asc
        </span>

        <div className="command-divider" />

        <button
          className={`timeline-heatmap-btn${showHeatmap ? " active" : ""}`}
          onClick={onToggleHeatmap}
          aria-pressed={showHeatmap}
          title="Toggle Synergy Map"
        >
          <Flame size={14} />
          <span>Synergy Map</span>
        </button>
      </div>
    </div>
  );
};

export default LevelTimelinePill;
