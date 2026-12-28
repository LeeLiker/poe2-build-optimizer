import {
  Crosshair,
  Flame,
  GitCompareArrows,
  PanelLeftClose,
  PanelLeftOpen,
  ZoomIn,
  ZoomOut,
} from "lucide-react";

export interface TreeControlsPillProps {
  showDiff: boolean;
  sheetOpen: boolean;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onCenter: () => void;
  onToggleDiff: () => void;
  onToggleSheet: () => void;
  isPlannerMode?: boolean;
  showHeatmap?: boolean;
  onToggleHeatmap?: () => void;
}

export function TreeControlsPill(props: TreeControlsPillProps) {
  const {
    showDiff,
    sheetOpen,
    onZoomIn,
    onZoomOut,
    onCenter,
    onToggleDiff,
    onToggleSheet,
    isPlannerMode,
    showHeatmap,
    onToggleHeatmap,
  } = props;

  return (
    <div className={`tree-controls-wrap${isPlannerMode ? " planner-positioned" : ""}`}>
      <div className="tree-controls-pill glass-pill">
        <button
          type="button"
          className="icon-ctrl-btn"
          onClick={onZoomIn}
          title="Zoom in"
          aria-label="Zoom in"
        >
          <ZoomIn size={16} aria-hidden />
        </button>
        <button
          type="button"
          className="icon-ctrl-btn"
          onClick={onZoomOut}
          title="Zoom out"
          aria-label="Zoom out"
        >
          <ZoomOut size={16} aria-hidden />
        </button>
        <button
          type="button"
          className="icon-ctrl-btn"
          onClick={onCenter}
          title="Center on character"
          aria-label="Center on character"
        >
          <Crosshair size={16} aria-hidden />
        </button>
        {isPlannerMode && onToggleHeatmap ? (
          <button
            type="button"
            className={`icon-ctrl-btn${showHeatmap ? " active" : ""}`}
            onClick={onToggleHeatmap}
            title={showHeatmap ? "Hide synergy heatmap" : "Show synergy heatmap"}
            aria-label={showHeatmap ? "Hide synergy heatmap" : "Show synergy heatmap"}
          >
            <Flame size={16} aria-hidden />
          </button>
        ) : (
          <button
            type="button"
            className={`icon-ctrl-btn${showDiff ? " active" : ""}`}
            onClick={onToggleDiff}
            title={showDiff ? "Hide diff highlights" : "Show diff highlights"}
            aria-label={showDiff ? "Hide diff highlights" : "Show diff highlights"}
          >
            <GitCompareArrows size={16} aria-hidden />
          </button>
        )}
        <button
          type="button"
          className="icon-ctrl-btn"
          onClick={onToggleSheet}
          title={sheetOpen ? "Close inspector" : "Open inspector"}
          aria-label={sheetOpen ? "Close inspector" : "Open inspector"}
        >
          {sheetOpen ? <PanelLeftClose size={16} aria-hidden /> : <PanelLeftOpen size={16} aria-hidden />}
        </button>
      </div>
    </div>
  );
}