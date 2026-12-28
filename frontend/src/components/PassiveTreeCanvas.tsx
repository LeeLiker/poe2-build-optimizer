import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
} from "react";
import type {
  HoveredTreeNode,
  SpriteRect,
  TreeVisualData,
  TreeVisualNode,
} from "../types/optimizer";
import {
  drawClusterLabels,
  drawJewelRings,
  drawPlannerOverlay,
  type JewelRadiusRing,
} from "../utils/treeHeatmap";

export interface PassiveTreeCanvasHandle {
  zoomIn: () => void;
  zoomOut: () => void;
  centerOnBuild: () => void;
  flyToNode: (nodeId: number, targetZoom?: number) => void;
}

interface PassiveTreeCanvasProps {
  treeData: TreeVisualData | null;
  allocatedNodes: number[];
  recommendedAddIds: number[];
  recommendedPathIds: number[];
  recommendedDropIds: number[];
  activeClassName?: string;
  activeAscendancy?: string;
  showDiff: boolean;
  sheetOpen: boolean;
  focusedNodeId: number | null;
  onHoverNode: (hovered: HoveredTreeNode | null) => void;
  onSelectNode?: (node: TreeVisualNode) => void;
  heatmapScores?: Record<string, number>;
  pinnedNodeIds?: number[];
  excludedNodeIds?: number[];
  onContextMenuNode?: (node: TreeVisualNode) => void;
  jewelRings?: JewelRadiusRing[];
}

interface Camera {
  x: number;
  y: number;
  zoom: number;
}

const SHEET_SAFE_OFFSET = 195;

function getNodeRadii(kind: TreeVisualNode["kind"]): { iconR: number; frameSize: number; hitR: number; typeKey: string } {
  switch (kind) {
    case "keystone":
      return { iconR: 54, frameSize: 148, hitR: 72, typeKey: "Keystone" };
    case "notable":
      return { iconR: 38, frameSize: 108, hitR: 54, typeKey: "Notable" };
    case "socket":
      return { iconR: 34, frameSize: 96, hitR: 48, typeKey: "Socket" };
    case "class_start":
      return { iconR: 48, frameSize: 120, hitR: 60, typeKey: "Normal" };
    case "asc_start":
      return { iconR: 30, frameSize: 80, hitR: 38, typeKey: "Normal" };
    default:
      return { iconR: 25, frameSize: 70, hitR: 36, typeKey: "Normal" };
  }
}

function shortestArc(a1: number, a2: number): { delta: number; ccw: boolean } {
  let delta = a2 - a1;
  while (delta > Math.PI) delta -= Math.PI * 2;
  while (delta <= -Math.PI) delta += Math.PI * 2;
  return { delta, ccw: delta < 0 };
}

function normalizeClassSheet(className: string): string {
  return `background-${className.trim().toLowerCase().replace(/\s+/g, "")}.webp`;
}

export const PassiveTreeCanvas = forwardRef<PassiveTreeCanvasHandle, PassiveTreeCanvasProps>(
  function PassiveTreeCanvas(
    {
      treeData,
      allocatedNodes,
      recommendedAddIds,
      recommendedPathIds,
      recommendedDropIds,
      activeClassName,
      activeAscendancy,
      showDiff,
      sheetOpen,
      focusedNodeId,
      onHoverNode,
      onSelectNode,
      heatmapScores,
      pinnedNodeIds,
      excludedNodeIds,
      onContextMenuNode,
      jewelRings,
    },
    ref
  ) {
    const containerRef = useRef<HTMLDivElement | null>(null);
    const canvasRef = useRef<HTMLCanvasElement | null>(null);
    const cameraRef = useRef<Camera>({ x: 0, y: -3500, zoom: 0.085 });
    const animRef = useRef<number | null>(null);
    const drawScheduledRef = useRef<number | null>(null);
    const imagesRef = useRef<Record<string, HTMLImageElement>>({});
    const hoverIdRef = useRef<number | null>(null);
    const dragRef = useRef<{
      active: boolean;
      moved: boolean;
      lastX: number;
      lastY: number;
    }>({ active: false, moved: false, lastX: 0, lastY: 0 });
    const hasAutoCenteredRef = useRef<string>("");

    const allocSet = useMemo(() => new Set(allocatedNodes), [allocatedNodes]);
    const addSet = useMemo(() => new Set(recommendedAddIds), [recommendedAddIds]);
    const pathSet = useMemo(() => new Set(recommendedPathIds), [recommendedPathIds]);
    const dropSet = useMemo(() => new Set(recommendedDropIds), [recommendedDropIds]);
    const pinnedSet = useMemo(() => new Set(pinnedNodeIds || []), [pinnedNodeIds]);
    const excludedSet = useMemo(() => new Set(excludedNodeIds || []), [excludedNodeIds]);

    const nodeById = useMemo(() => {
      const map = new Map<number, TreeVisualNode>();
      if (treeData) {
        for (const n of treeData.nodes) map.set(n.id, n);
      }
      return map;
    }, [treeData]);

    const getNodeStatus = useCallback(
      (id: number): HoveredTreeNode["status"] => {
        if (showDiff && addSet.has(id)) return "recommended_add";
        if (showDiff && dropSet.has(id)) return "recommended_drop";
        if (showDiff && pathSet.has(id) && !allocSet.has(id)) return "recommended_path";
        if (allocSet.has(id)) return "allocated";
        return "unallocated";
      },
      [addSet, allocSet, dropSet, pathSet, showDiff]
    );

    const drawRef = useRef<() => void>(() => {});

    const requestDraw = useCallback(() => {
      if (drawScheduledRef.current !== null) return;
      drawScheduledRef.current = window.requestAnimationFrame(() => {
        drawScheduledRef.current = null;
        drawRef.current();
      });
    }, []);

    const ensureImage = useCallback(
      (filename: string) => {
        if (!filename || imagesRef.current[filename]) return;
        const img = new Image();
        img.decoding = "async";
        img.src = `/api/tree-assets/${filename}`;
        img.onload = () => requestDraw();
        imagesRef.current[filename] = img;
      },
      [requestDraw]
    );

    // Preload core PoB2 sprite sheets and all class/ascendancy background sheets.
    useEffect(() => {
      if (!treeData) return;
      ensureImage("skills.webp");
      ensureImage("frame.webp");
      ensureImage("group-background.webp");
      for (const cls of treeData.classes) {
        if (cls.background?.image) {
          ensureImage(normalizeClassSheet(cls.name));
        }
      }
    }, [treeData, ensureImage]);

    // Main render loop.
    drawRef.current = () => {
      const canvas = canvasRef.current;
      const container = containerRef.current;
      if (!canvas || !container) return;

      const rect = container.getBoundingClientRect();
      const width = Math.max(1, rect.width);
      const height = Math.max(1, rect.height);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);

      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }

      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      // Layer 1: Nocturnal celestial PoE 2 canvas backdrop
      const grad = ctx.createRadialGradient(
        width * 0.62,
        height * 0.48,
        Math.min(width, height) * 0.05,
        width * 0.55,
        height * 0.5,
        Math.max(width, height) * 0.78
      );
      grad.addColorStop(0, "#151c2e");
      grad.addColorStop(0.55, "#0b0f19");
      grad.addColorStop(1, "#05070c");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, height);

      if (!treeData) return;

      const cam = cameraRef.current;
      const z = cam.zoom;
      const halfW = width / 2;
      const halfH = height / 2;
      const worldToScreenX = (wx: number) => (wx - cam.x) * z + halfW;
      const worldToScreenY = (wy: number) => (wy - cam.y) * z + halfH;

      const pad = 650;
      const minWX = cam.x - halfW / z - pad;
      const maxWX = cam.x + halfW / z + pad;
      const minWY = cam.y - halfH / z - pad;
      const maxWY = cam.y + halfH / z + pad;

      // Subtle atmospheric concentric astrolabe rings in tree world-space
      ctx.save();
      ctx.strokeStyle = "rgba(180, 198, 232, 0.045)";
      ctx.lineWidth = 1;
      for (const rad of [2400, 4800, 7400, 10200, 13400]) {
        ctx.beginPath();
        ctx.arc(worldToScreenX(0), worldToScreenY(0), rad * z, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.restore();

      // Layer 2: PoB2 Center Artwork & Class / Ascendancy Medallions
      const spriteCoords = treeData.sprite_coords;
      const groupBgImg = imagesRef.current["group-background.webp"];
      const groupBgCoords = spriteCoords["group-background.webp"];
      if (groupBgImg?.complete && groupBgImg.naturalWidth > 0 && groupBgCoords) {
        const bgRef: SpriteRect | undefined = groupBgCoords["BGTree"];
        if (bgRef) {
          ctx.save();
          ctx.globalAlpha = 0.65;
          const dw = 2000 * z;
          const dh = 2000 * z;
          ctx.drawImage(
            groupBgImg,
            bgRef.x,
            bgRef.y,
            bgRef.w,
            bgRef.h,
            worldToScreenX(0) - dw / 2,
            worldToScreenY(0) - dh / 2,
            dw,
            dh
          );
          ctx.restore();
        }
      }

      const activeClassLower = (activeClassName || "").trim().toLowerCase();
      const activeAscLower = (activeAscendancy || "").trim().toLowerCase();

      for (const cls of treeData.classes) {
        const sheetName = normalizeClassSheet(cls.name);
        const img = imagesRef.current[sheetName];
        const sheetCoords = spriteCoords[sheetName];
        if (!img?.complete || img.naturalWidth === 0 || !sheetCoords) continue;

        const isClsActive = cls.name.toLowerCase() === activeClassLower;
        if (cls.background && isClsActive) {
          const sp = sheetCoords[cls.background.image];
          if (sp) {
            const dw = cls.background.width * z;
            const dh = cls.background.height * z;
            const sx = worldToScreenX(cls.background.x) - dw / 2;
            const sy = worldToScreenY(cls.background.y) - dh / 2;
            ctx.save();
            ctx.globalAlpha = 0.85;
            ctx.drawImage(img, sp.x, sp.y, sp.w, sp.h, sx, sy, dw, dh);
            ctx.restore();
          }
        }

        for (const asc of cls.ascendancies) {
          if (!asc.background) continue;
          const sp = sheetCoords[asc.background.image];
          if (!sp) continue;
          const dw = asc.background.width * z;
          const dh = asc.background.height * z;
          const bx = asc.background.x;
          const by = asc.background.y;
          if (bx + dw / z < minWX || bx - dw / z > maxWX || by + dh / z < minWY || by - dh / z > maxWY) {
            continue;
          }
          const isAscActive =
            asc.name.toLowerCase() === activeAscLower || asc.id.toLowerCase() === activeAscLower;
          ctx.save();
          ctx.globalAlpha = isAscActive ? 0.92 : 0.24;
          ctx.drawImage(
            img,
            sp.x,
            sp.y,
            sp.w,
            sp.h,
            worldToScreenX(bx) - dw / 2,
            worldToScreenY(by) - dh / 2,
            dw,
            dh
          );
          ctx.restore();
        }
      }

      // Layer 3: Exact PoB2 Curved Orbit Arcs & Straight Connectors (batched by visual state)
      const orbitRadii = treeData.orbit_radii;
      const groups = treeData.groups;

      type EdgeBucket = "inactive" | "allocated" | "add" | "drop";
      const edgeBuckets: Record<EdgeBucket, Array<[TreeVisualNode, TreeVisualNode, number]>> = {
        inactive: [],
        allocated: [],
        add: [],
        drop: [],
      };

      for (const edge of treeData.edges) {
        const [uId, vId, orbit] = edge;
        const n1 = nodeById.get(uId);
        const n2 = nodeById.get(vId);
        if (!n1 || !n2) continue;

        if (
          (n1.x < minWX && n2.x < minWX) ||
          (n1.x > maxWX && n2.x > maxWX) ||
          (n1.y < minWY && n2.y < minWY) ||
          (n1.y > maxWY && n2.y > maxWY)
        ) {
          continue;
        }

        const n1Add = showDiff && (addSet.has(uId) || pathSet.has(uId));
        const n2Add = showDiff && (addSet.has(vId) || pathSet.has(vId));
        const n1Alloc = allocSet.has(uId);
        const n2Alloc = allocSet.has(vId);
        const n1Drop = showDiff && dropSet.has(uId);
        const n2Drop = showDiff && dropSet.has(vId);

        let bucket: EdgeBucket = "inactive";
        if (n1Drop && n2Drop) {
          bucket = "drop";
        } else if ((n1Add && (n2Add || n2Alloc)) || (n2Add && n1Alloc)) {
          bucket = "add";
        } else if (n1Alloc && n2Alloc) {
          bucket = "allocated";
        } else if (n1Drop || n2Drop) {
          bucket = n1Alloc && n2Alloc ? "drop" : "inactive";
        }
        edgeBuckets[bucket].push([n1, n2, orbit]);
      }

      const traceConnectorPath = (n1: TreeVisualNode, n2: TreeVisualNode, orbit: number) => {
        const absOrbit = Math.abs(orbit);
        // PoB2 uses INT_MAX sentinel (2147483647) to force straight connectors.
        if (absOrbit > 1000) {
          ctx.moveTo(worldToScreenX(n1.x), worldToScreenY(n1.y));
          ctx.lineTo(worldToScreenX(n2.x), worldToScreenY(n2.y));
          return;
        }
        // Same group & same orbit: use exact group center (zero sign ambiguity).
        if (n1.g && n1.g === n2.g && n1.o === n2.o && n1.o > 0 && n1.o < orbitRadii.length) {
          const grp = groups[n1.g];
          const r = orbitRadii[n1.o];
          if (grp && r > 0) {
            const [gx, gy] = grp;
            const a1 = Math.atan2(n1.y - gy, n1.x - gx);
            const a2 = Math.atan2(n2.y - gy, n2.x - gx);
            const { ccw } = shortestArc(a1, a2);
            const sgx = worldToScreenX(gx);
            const sgy = worldToScreenY(gy);
            const sr = r * z;
            ctx.moveTo(sgx + sr * Math.cos(a1), sgy + sr * Math.sin(a1));
            ctx.arc(sgx, sgy, sr, a1, a2, ccw);
            return;
          }
        }
        if (orbit !== 0 && absOrbit < orbitRadii.length && orbitRadii[absOrbit] > 0) {
          const r = orbitRadii[absOrbit];
          const dx = n2.x - n1.x;
          const dy = n2.y - n1.y;
          const dist = Math.hypot(dx, dy);
          if (dist > 0.5 && dist < r * 2) {
            const perp = Math.sqrt(Math.max(0, r * r - (dist * dist) / 4)) * (orbit > 0 ? 1 : -1);
            const cx = n1.x + dx / 2 + perp * (dy / dist);
            const cy = n1.y + dy / 2 - perp * (dx / dist);
            const a1 = Math.atan2(n1.y - cy, n1.x - cx);
            const a2 = Math.atan2(n2.y - cy, n2.x - cx);
            const { ccw } = shortestArc(a1, a2);
            const scx = worldToScreenX(cx);
            const scy = worldToScreenY(cy);
            const sr = r * z;
            ctx.moveTo(scx + sr * Math.cos(a1), scy + sr * Math.sin(a1));
            ctx.arc(scx, scy, sr, a1, a2, ccw);
            return;
          }
        }
        ctx.moveTo(worldToScreenX(n1.x), worldToScreenY(n1.y));
        ctx.lineTo(worldToScreenX(n2.x), worldToScreenY(n2.y));
      };

      const drawBucket = (
        items: Array<[TreeVisualNode, TreeVisualNode, number]>,
        stroke: string,
        lineWidth: number,
        glow?: string,
        dashed?: number[]
      ) => {
        if (!items.length) return;
        ctx.save();
        ctx.strokeStyle = stroke;
        ctx.lineWidth = lineWidth;
        ctx.lineCap = "round";
        if (dashed) ctx.setLineDash(dashed);
        if (glow) {
          ctx.shadowColor = glow;
          ctx.shadowBlur = Math.max(6, 18 * z * 4);
        }
        ctx.beginPath();
        for (const [n1, n2, orbit] of items) {
          traceConnectorPath(n1, n2, orbit);
        }
        ctx.stroke();
        ctx.restore();
      };

      drawBucket(edgeBuckets.inactive, "rgba(130, 146, 178, 0.34)", Math.max(1.1, 14 * z));
      drawBucket(edgeBuckets.allocated, "#d8a449", Math.max(2.2, 26 * z), "rgba(229, 181, 103, 0.58)");
      drawBucket(
        edgeBuckets.drop,
        "#f87171",
        Math.max(2.4, 26 * z),
        "rgba(248, 113, 113, 0.58)",
        [Math.max(4, 34 * z), Math.max(4, 24 * z)]
      );
      drawBucket(edgeBuckets.add, "#34d399", Math.max(2.8, 30 * z), "rgba(52, 211, 153, 0.78)");

      // Layer 4: All 5,422 Nodes (Real PoB2 Skill Icons + Frames)
      const skillsImg = imagesRef.current["skills.webp"];
      const frameImg = imagesRef.current["frame.webp"];
      const skillCoords = spriteCoords["skills.webp"] || {};
      const frameCoords = spriteCoords["frame.webp"] || {};
      const spritesReady =
        Boolean(skillsImg?.complete && skillsImg.naturalWidth > 0) &&
        Boolean(frameImg?.complete && frameImg.naturalWidth > 0);
      const drawDetailedSprites = spritesReady && z >= 0.032;

      const drawNode = (node: TreeVisualNode) => {
        if (node.x < minWX || node.x > maxWX || node.y < minWY || node.y > maxWY) return;
        const status = getNodeStatus(node.id);
        const sx = worldToScreenX(node.x);
        const sy = worldToScreenY(node.y);
        const { iconR, frameSize, typeKey } = getNodeRadii(node.kind);
        const r = iconR * z;
        const fs = frameSize * z;
        const isHovered = hoverIdRef.current === node.id;
        const isFocused = focusedNodeId === node.id;

        if (node.kind === "class_start") {
          ctx.save();
          ctx.beginPath();
          ctx.arc(sx, sy, Math.max(4, r * 0.9), 0, Math.PI * 2);
          ctx.fillStyle = status === "allocated" ? "rgba(229, 181, 103, 0.25)" : "rgba(28, 34, 48, 0.75)";
          ctx.fill();
          ctx.lineWidth = Math.max(1.5, 10 * z);
          ctx.strokeStyle = status === "allocated" ? "#e5b567" : "rgba(180, 196, 224, 0.45)";
          ctx.stroke();
          ctx.restore();
          return;
        }

        // Glow halos for diff / focus states
        if (
          status === "recommended_add" ||
          status === "recommended_path" ||
          status === "recommended_drop" ||
          isFocused ||
          isHovered
        ) {
          ctx.save();
          ctx.beginPath();
          ctx.arc(sx, sy, Math.max(5, fs * 0.62), 0, Math.PI * 2);
          if (status === "recommended_add") {
            ctx.fillStyle = "rgba(52, 211, 153, 0.24)";
            ctx.strokeStyle = "#34d399";
            ctx.lineWidth = Math.max(2, 10 * z);
            ctx.shadowColor = "rgba(52, 211, 153, 0.9)";
            ctx.shadowBlur = 16;
          } else if (status === "recommended_path") {
            ctx.fillStyle = "rgba(52, 211, 153, 0.14)";
            ctx.strokeStyle = "rgba(52, 211, 153, 0.85)";
            ctx.lineWidth = Math.max(1.5, 7 * z);
          } else if (status === "recommended_drop") {
            ctx.fillStyle = "rgba(248, 113, 113, 0.22)";
            ctx.strokeStyle = "#f87171";
            ctx.lineWidth = Math.max(2, 10 * z);
            ctx.shadowColor = "rgba(248, 113, 113, 0.85)";
            ctx.shadowBlur = 14;
          } else {
            ctx.fillStyle = "rgba(255, 255, 255, 0.12)";
            ctx.strokeStyle = "rgba(255, 255, 255, 0.92)";
            ctx.lineWidth = Math.max(1.5, 8 * z);
          }
          ctx.fill();
          ctx.stroke();
          ctx.restore();
        }

        if (drawDetailedSprites) {
          // Real circular skill icon clipped inside frame
          const sRect = node.icon ? skillCoords[node.icon] : undefined;
          ctx.save();
          ctx.beginPath();
          ctx.arc(sx, sy, Math.max(1.5, r), 0, Math.PI * 2);
          ctx.fillStyle = "#101420";
          ctx.fill();
          if (sRect) {
            ctx.clip();
            if (status === "unallocated") {
              ctx.globalAlpha = 0.56;
            }
            ctx.drawImage(skillsImg, sRect.x, sRect.y, sRect.w, sRect.h, sx - r, sy - r, r * 2, r * 2);
          }
          ctx.restore();

          // Real PoB2 ornate frame overlay
          const ovKey =
            status === "allocated"
              ? "alloc"
              : status === "recommended_add" || status === "recommended_path"
                ? "path"
                : "unalloc";
          const frameName =
            node.overlay?.[ovKey] ||
            treeData.node_overlay[typeKey]?.[ovKey] ||
            treeData.node_overlay["Normal"]?.[ovKey];
          const fRect = frameName ? frameCoords[frameName] : undefined;
          if (fRect) {
            ctx.save();
            if (status === "unallocated") ctx.globalAlpha = 0.72;
            ctx.drawImage(frameImg, fRect.x, fRect.y, fRect.w, fRect.h, sx - fs / 2, sy - fs / 2, fs, fs);
            ctx.restore();
          }
        } else {
          // Crisp LOD dots when zoomed far out for smooth 60 FPS overview
          ctx.beginPath();
          const dotR =
            node.kind === "keystone"
              ? Math.max(3.2, r)
              : node.kind === "notable"
                ? Math.max(2.3, r)
                : Math.max(1.4, r);
          ctx.arc(sx, sy, dotR, 0, Math.PI * 2);
          if (status === "recommended_add") ctx.fillStyle = "#34d399";
          else if (status === "recommended_path") ctx.fillStyle = "#6ee7b7";
          else if (status === "recommended_drop") ctx.fillStyle = "#f87171";
          else if (status === "allocated") ctx.fillStyle = "#e5b567";
          else ctx.fillStyle = node.kind === "notable" || node.kind === "keystone" ? "#5c6882" : "#374158";
          ctx.fill();
        }
      };

      // Planner Synergy Heatmap & Pin/Exclude overlay
      drawPlannerOverlay(
        ctx,
        treeData.nodes,
        heatmapScores,
        pinnedSet,
        excludedSet,
        worldToScreenX,
        worldToScreenY,
        z,
        { minWX, maxWX, minWY, maxWY }
      );

      // Jewel Radius Rings
      drawJewelRings(
        ctx,
        nodeById,
        jewelRings,
        worldToScreenX,
        worldToScreenY,
        z
      );

      // Draw unallocated first, then allocated, then highlighted recommendations on top.
      const topQueue: TreeVisualNode[] = [];
      for (const node of treeData.nodes) {
        const st = getNodeStatus(node.id);
        if (st === "unallocated") drawNode(node);
        else topQueue.push(node);
      }
      for (const node of topQueue) drawNode(node);

      // Crisp mid-zoom cluster/keystone labels
      drawClusterLabels(
        ctx,
        treeData.nodes,
        allocSet,
        addSet,
        worldToScreenX,
        worldToScreenY,
        z,
        { minWX, maxWX, minWY, maxWY }
      );
    };

    const animateTo = useCallback(
      (targetX: number, targetY: number, targetZoom: number, duration = 460) => {
        if (animRef.current !== null) {
          cancelAnimationFrame(animRef.current);
          animRef.current = null;
        }
        const start = { ...cameraRef.current };
        const t0 = performance.now();
        const step = (now: number) => {
          const t = Math.min(1, (now - t0) / duration);
          const ease = 1 - Math.pow(1 - t, 3);
          cameraRef.current = {
            x: start.x + (targetX - start.x) * ease,
            y: start.y + (targetY - start.y) * ease,
            zoom: start.zoom + (targetZoom - start.zoom) * ease,
          };
          requestDraw();
          if (t < 1) {
            animRef.current = requestAnimationFrame(step);
          } else {
            animRef.current = null;
          }
        };
        animRef.current = requestAnimationFrame(step);
      },
      [requestDraw]
    );

    const centerOnBuild = useCallback(
      (instant = false) => {
        if (!treeData || !containerRef.current) return;
        const rect = containerRef.current.getBoundingClientRect();
        const targetIds = allocatedNodes.length > 0 ? allocatedNodes : [];
        let minX = Infinity;
        let maxX = -Infinity;
        let minY = Infinity;
        let maxY = -Infinity;

        for (const id of targetIds) {
          const n = nodeById.get(id);
          if (!n) continue;
          if (n.x < minX) minX = n.x;
          if (n.x > maxX) maxX = n.x;
          if (n.y < minY) minY = n.y;
          if (n.y > maxY) maxY = n.y;
        }

        if (!Number.isFinite(minX)) {
          minX = -6500;
          maxX = 6500;
          minY = -6500;
          maxY = 6500;
        }

        const spanX = Math.max(1200, maxX - minX + 1800);
        const spanY = Math.max(1200, maxY - minY + 1800);
        const availW = Math.max(360, rect.width - (sheetOpen ? SHEET_SAFE_OFFSET * 2 : 80));
        const availH = Math.max(320, rect.height - 150);
        const zoom = Math.max(0.035, Math.min(0.24, Math.min(availW / spanX, availH / spanY)));
        const shiftWorldX = sheetOpen ? -SHEET_SAFE_OFFSET / zoom : 0;
        const cx = (minX + maxX) / 2 + shiftWorldX;
        const cy = (minY + maxY) / 2 - 200;

        if (instant) {
          cameraRef.current = { x: cx, y: cy, zoom };
          requestDraw();
        } else {
          animateTo(cx, cy, zoom, 520);
        }
      },
      [allocatedNodes, animateTo, nodeById, requestDraw, sheetOpen, treeData]
    );

    const flyToNode = useCallback(
      (nodeId: number, targetZoom = 0.17) => {
        const node = nodeById.get(nodeId);
        if (!node) return;
        const vw = containerRef.current?.getBoundingClientRect().width ?? 1280;
        const safeOffset = sheetOpen ? Math.min(200, vw * 0.21) : 0;
        const shiftWorldX = -safeOffset / targetZoom;
        animateTo(node.x + shiftWorldX, node.y, targetZoom, 480);
      },
      [animateTo, nodeById, sheetOpen]
    );

    useImperativeHandle(
      ref,
      () => ({
        zoomIn: () => {
          const cam = cameraRef.current;
          animateTo(cam.x, cam.y, Math.min(0.55, cam.zoom * 1.38), 200);
        },
        zoomOut: () => {
          const cam = cameraRef.current;
          animateTo(cam.x, cam.y, Math.max(0.025, cam.zoom / 1.38), 200);
        },
        centerOnBuild: () => centerOnBuild(false),
        flyToNode,
      }),
      [animateTo, centerOnBuild, flyToNode]
    );

    // Auto-center once when treeData loads or a new build is analyzed.
    useEffect(() => {
      if (!treeData) return;
      const sig = `${allocatedNodes.length}:${allocatedNodes[0] ?? 0}:${allocatedNodes[allocatedNodes.length - 1] ?? 0}`;
      if (hasAutoCenteredRef.current !== sig) {
        hasAutoCenteredRef.current = sig;
        centerOnBuild(allocatedNodes.length === 0);
      }
      requestDraw();
    }, [allocatedNodes, centerOnBuild, requestDraw, treeData]);

    // Redraw on state changes & window resize.
    useEffect(() => {
      requestDraw();
    }, [showDiff, focusedNodeId, activeClassName, activeAscendancy, allocSet, addSet, pathSet, dropSet, requestDraw]);

    useEffect(() => {
      const container = containerRef.current;
      if (!container) return;
      const ro = new ResizeObserver(() => requestDraw());
      ro.observe(container);
      return () => ro.disconnect();
    }, [requestDraw]);

    // Hit-test helper for hover popover & click.
    const findNodeAt = useCallback(
      (clientX: number, clientY: number): { node: TreeVisualNode; sx: number; sy: number } | null => {
        if (!treeData || !containerRef.current) return null;
        const rect = containerRef.current.getBoundingClientRect();
        const lx = clientX - rect.left;
        const ly = clientY - rect.top;
        const cam = cameraRef.current;
        const wx = (lx - rect.width / 2) / cam.zoom + cam.x;
        const wy = (ly - rect.height / 2) / cam.zoom + cam.y;

        let best: TreeVisualNode | null = null;
        let bestDist = Infinity;
        for (const n of treeData.nodes) {
          const { hitR } = getNodeRadii(n.kind);
          const d = Math.hypot(wx - n.x, wy - n.y);
          if (d <= hitR * 1.15 && d < bestDist) {
            best = n;
            bestDist = d;
          }
        }
        if (!best) return null;
        return {
          node: best,
          sx: (best.x - cam.x) * cam.zoom + rect.width / 2 + rect.left,
          sy: (best.y - cam.y) * cam.zoom + rect.height / 2 + rect.top,
        };
      },
      [treeData]
    );

    const handleWheel = (e: React.WheelEvent<HTMLDivElement>) => {
      e.preventDefault();
      if (animRef.current !== null) {
        cancelAnimationFrame(animRef.current);
        animRef.current = null;
      }
      const rect = e.currentTarget.getBoundingClientRect();
      const lx = e.clientX - rect.left;
      const ly = e.clientY - rect.top;
      const cam = cameraRef.current;
      const beforeX = (lx - rect.width / 2) / cam.zoom + cam.x;
      const beforeY = (ly - rect.height / 2) / cam.zoom + cam.y;
      const factor = e.deltaY < 0 ? 1.16 : 1 / 1.16;
      const nextZoom = Math.max(0.025, Math.min(0.55, cam.zoom * factor));
      cameraRef.current = {
        x: beforeX - (lx - rect.width / 2) / nextZoom,
        y: beforeY - (ly - rect.height / 2) / nextZoom,
        zoom: nextZoom,
      };
      requestDraw();
    };

    const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
      if (e.button !== 0) return;
      if (animRef.current !== null) {
        cancelAnimationFrame(animRef.current);
        animRef.current = null;
      }
      e.currentTarget.setPointerCapture(e.pointerId);
      dragRef.current = { active: true, moved: false, lastX: e.clientX, lastY: e.clientY };
      onHoverNode(null);
    };

    const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
      const drag = dragRef.current;
      if (drag.active) {
        const dx = e.clientX - drag.lastX;
        const dy = e.clientY - drag.lastY;
        if (Math.abs(dx) > 2 || Math.abs(dy) > 2) drag.moved = true;
        drag.lastX = e.clientX;
        drag.lastY = e.clientY;
        const cam = cameraRef.current;
        cameraRef.current = {
          x: cam.x - dx / cam.zoom,
          y: cam.y - dy / cam.zoom,
          zoom: cam.zoom,
        };
        requestDraw();
        return;
      }

      const hit = findNodeAt(e.clientX, e.clientY);
      if (hit) {
        if (hoverIdRef.current !== hit.node.id) {
          hoverIdRef.current = hit.node.id;
          requestDraw();
        }
        onHoverNode({
          node: hit.node,
          screenX: hit.sx,
          screenY: hit.sy,
          status: getNodeStatus(hit.node.id),
        });
      } else if (hoverIdRef.current !== null) {
        hoverIdRef.current = null;
        requestDraw();
        onHoverNode(null);
      }
    };

    const handlePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
      const drag = dragRef.current;
      if (!drag.active) return;
      drag.active = false;
      if (e.currentTarget.hasPointerCapture(e.pointerId)) {
        e.currentTarget.releasePointerCapture(e.pointerId);
      }
      if (!drag.moved && onSelectNode) {
        const hit = findNodeAt(e.clientX, e.clientY);
        if (hit) onSelectNode(hit.node);
      }
    };

    return (
      <div
        ref={containerRef}
        className="tree-canvas-layer"
        style={{ cursor: dragRef.current.active ? "grabbing" : "grab" }}
        onWheel={handleWheel}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onContextMenu={(e) => {
          if (!onContextMenuNode) return;
          const hit = findNodeAt(e.clientX, e.clientY);
          if (hit) {
            e.preventDefault();
            onContextMenuNode(hit.node);
          }
        }}
        onPointerLeave={() => {
          dragRef.current.active = false;
          if (hoverIdRef.current !== null) {
            hoverIdRef.current = null;
            requestDraw();
            onHoverNode(null);
          }
        }}
      >
        <canvas ref={canvasRef} />
      </div>
    );
  }
);
