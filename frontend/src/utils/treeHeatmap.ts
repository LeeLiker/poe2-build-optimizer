import type { TreeVisualNode } from "../types/optimizer";

export interface PlannerOverlayBounds {
  minWX: number;
  maxWX: number;
  minWY: number;
  maxWY: number;
}

export function drawPlannerOverlay(
  ctx: CanvasRenderingContext2D,
  nodes: TreeVisualNode[],
  heatmapScores: Record<string, number> | undefined,
  pinnedSet: Set<number>,
  excludedSet: Set<number>,
  worldToScreenX: (wx: number) => number,
  worldToScreenY: (wy: number) => number,
  zoom: number,
  bounds: PlannerOverlayBounds
): void {
  if (!heatmapScores && pinnedSet.size === 0 && excludedSet.size === 0) {
    return;
  }

  ctx.save();

  for (const node of nodes) {
    const wx = node.x;
    const wy = node.y;

    if (
      wx < bounds.minWX ||
      wx > bounds.maxWX ||
      wy < bounds.minWY ||
      wy > bounds.maxWY
    ) {
      continue;
    }

    const sx = worldToScreenX(wx);
    const sy = worldToScreenY(wy);

    // --- Synergy Heatmap Glow ---
    if (heatmapScores) {
      const rawScore = heatmapScores[String(node.id)];
      if (rawScore !== undefined && rawScore > 0) {
        const intensity = Math.min(1, Math.max(0.1, rawScore));
        const r = Math.max(12, 130 * zoom * (0.75 + 0.55 * intensity));

        const gradient = ctx.createRadialGradient(sx, sy, 0, sx, sy, r);
        gradient.addColorStop(0, `rgba(56, 189, 248, ${0.14 + 0.24 * intensity})`);
        gradient.addColorStop(0.55, `rgba(52, 211, 153, ${0.06 + 0.12 * intensity})`);
        gradient.addColorStop(1, `rgba(52, 211, 153, 0)`);

        ctx.beginPath();
        ctx.arc(sx, sy, r, 0, Math.PI * 2);
        ctx.fillStyle = gradient;
        ctx.fill();
      }
    }

    // --- Pinned Ring ---
    if (pinnedSet.has(node.id)) {
      const r = Math.max(8, 72 * zoom);
      const lw = Math.max(2, 11 * zoom);

      ctx.save();
      ctx.shadowColor = "rgba(56, 189, 248, 0.5)";
      ctx.shadowBlur = Math.max(4, 16 * zoom);
      ctx.beginPath();
      ctx.arc(sx, sy, r, 0, Math.PI * 2);
      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = lw;
      ctx.stroke();
      ctx.restore();
    }

    // --- Excluded Ring + X ---
    if (excludedSet.has(node.id)) {
      const r = Math.max(8, 68 * zoom);
      const lw = Math.max(2, 10 * zoom);

      ctx.save();
      ctx.beginPath();
      ctx.arc(sx, sy, r, 0, Math.PI * 2);
      ctx.strokeStyle = "#f87171";
      ctx.lineWidth = lw;
      ctx.stroke();

      // Diagonal cross (X) across the ring
      const armLen = r * 0.6;
      ctx.beginPath();
      ctx.moveTo(sx - armLen, sy - armLen);
      ctx.lineTo(sx + armLen, sy + armLen);
      ctx.moveTo(sx + armLen, sy - armLen);
      ctx.lineTo(sx - armLen, sy + armLen);
      ctx.strokeStyle = "#f87171";
      ctx.lineWidth = Math.max(1, lw * 0.6);
      ctx.globalAlpha = 0.55;
      ctx.stroke();
      ctx.restore();
    }
  }

  ctx.restore();
}

export interface JewelRadiusRing {
  nodeId: number;
  radius: number;
  label: string;
}

export function drawJewelRings(
  ctx: CanvasRenderingContext2D,
  nodeById: Map<number, TreeVisualNode>,
  jewelRings: JewelRadiusRing[] | undefined,
  worldToScreenX: (wx: number) => number,
  worldToScreenY: (wy: number) => number,
  zoom: number
): void {
  if (!jewelRings || jewelRings.length === 0) return;
  ctx.save();
  for (const ring of jewelRings) {
    if (!ring.radius || ring.radius <= 0) continue;
    const node = nodeById.get(ring.nodeId);
    if (!node) continue;
    const sx = worldToScreenX(node.x);
    const sy = worldToScreenY(node.y);
    const sr = ring.radius * zoom;

    const grad = ctx.createRadialGradient(sx, sy, sr * 0.08, sx, sy, sr);
    grad.addColorStop(0, "rgba(167, 139, 250, 0.14)");
    grad.addColorStop(0.85, "rgba(167, 139, 250, 0.06)");
    grad.addColorStop(1, "rgba(229, 181, 103, 0.02)");

    ctx.beginPath();
    ctx.arc(sx, sy, sr, 0, Math.PI * 2);
    ctx.fillStyle = grad;
    ctx.fill();

    ctx.setLineDash([8, 6]);
    ctx.lineWidth = Math.max(1.8, 12 * zoom);
    ctx.strokeStyle = "rgba(196, 181, 253, 0.82)";
    ctx.stroke();
    ctx.setLineDash([]);

    if (ring.label) {
      ctx.font = "600 11px -apple-system, BlinkMacSystemFont, 'Inter', sans-serif";
      const tw = ctx.measureText(ring.label).width;
      const lx = sx - tw / 2 - 8;
      const ly = sy - sr - 24;
      ctx.fillStyle = "rgba(18, 22, 34, 0.86)";
      ctx.beginPath();
      ctx.roundRect(lx, ly, tw + 16, 20, 10);
      ctx.fill();
      ctx.strokeStyle = "rgba(196, 181, 253, 0.45)";
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = "#ede9fe";
      ctx.fillText(ring.label, lx + 8, ly + 13.5);
    }
  }
  ctx.restore();
}

export function drawClusterLabels(
  ctx: CanvasRenderingContext2D,
  nodes: TreeVisualNode[],
  allocatedSet: Set<number>,
  recommendedAddSet: Set<number>,
  worldToScreenX: (wx: number) => number,
  worldToScreenY: (wy: number) => number,
  zoom: number,
  bounds: PlannerOverlayBounds
): void {
  if (zoom < 0.045 || zoom > 0.145) return;
  ctx.save();
  ctx.font = "600 10.5px -apple-system, BlinkMacSystemFont, 'Inter', sans-serif";
  const placed: Array<[number, number, number, number]> = [];
  let drawn = 0;

  for (const node of nodes) {
    if (drawn >= 16) break;
    if (node.kind !== "keystone" && !recommendedAddSet.has(node.id) && !(node.kind === "notable" && allocatedSet.has(node.id))) {
      continue;
    }
    if (!node.name) continue;
    if (node.x < bounds.minWX || node.x > bounds.maxWX || node.y < bounds.minWY || node.y > bounds.maxWY) {
      continue;
    }
    const sx = worldToScreenX(node.x);
    const sy = worldToScreenY(node.y);
    const label = node.name;
    const w = ctx.measureText(label).width + 14;
    const h = 18;
    const x = sx - w / 2;
    const y = sy - (node.kind === "keystone" ? 28 : 20);

    const overlaps = placed.some(([px, py, pw, ph]) => x < px + pw + 8 && x + w + 8 > px && y < py + ph + 6 && y + h + 6 > py);
    if (overlaps) continue;
    placed.push([x, y, w, h]);
    drawn += 1;

    const isAdd = recommendedAddSet.has(node.id);
    const isKs = node.kind === "keystone";
    ctx.fillStyle = isAdd
      ? "rgba(6, 40, 29, 0.85)"
      : isKs
        ? "rgba(38, 28, 12, 0.85)"
        : "rgba(15, 20, 32, 0.78)";
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, 9);
    ctx.fill();
    ctx.strokeStyle = isAdd
      ? "rgba(52, 211, 153, 0.55)"
      : isKs
        ? "rgba(229, 181, 103, 0.55)"
        : "rgba(255, 255, 255, 0.14)";
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = isAdd ? "#a7f3d0" : isKs ? "#fde68a" : "rgba(241, 245, 249, 0.9)";
    ctx.fillText(label, x + 7, y + 12.5);
  }
  ctx.restore();
}
