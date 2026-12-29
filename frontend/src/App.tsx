import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  analyzeBuild,
  fetchEconomyStatus,
  fetchPatchStatus,
  fetchTreeVisuals,
  launchPoB2Updater,
  runGearAuditApi,
  triggerSystemSync,
} from "./api/client";
import { analyzeSkillKitApi, generateSkillPlanApi } from "./api/plannerClient";
import { fetchLiveStatus, selectLiveCharacter, fetchActiveLiveBuild } from "./api/studioClient";
import type { LiveStatusResponse } from "./types/studio";
import { PassiveTreeCanvas, type PassiveTreeCanvasHandle } from "./components/PassiveTreeCanvas";
import { TopCommandPill } from "./components/TopCommandPill";
import { TreeControlsPill } from "./components/TreeControlsPill";
import { TreeOverlayControls } from "./components/TreeOverlayControls";
import { NodePopover } from "./components/NodePopover";
import { InspectorSheet } from "./components/InspectorSheet";
import { GearWorkbenchDrawer } from "./components/GearWorkbenchDrawer";
import { BuildDiffDrawer } from "./components/BuildDiffDrawer";
import { CommandPalette, type PaletteAction } from "./components/CommandPalette";
import { EconomyCraftStudio } from "./components/EconomyCraftStudio";
import { WelcomeHeroCard } from "./components/WelcomeHeroCard";
import LevelTimelinePill from "./components/LevelTimelinePill";
import { SkillPlanOutputDrawer } from "./components/SkillPlanOutputDrawer";
import SkillPlannerSheet from "./components/SkillPlannerSheet";
import type { JewelRadiusRing } from "./utils/treeHeatmap";
import { formatPoBDelta } from "./utils/pobFormat";
import {
  loadRecentBuilds,
  loadString,
  pushRecentBuild,
  saveString,
  STORAGE_KEYS,
  type RecentBuildEntry,
} from "./utils/storage";
import type {
  AnalyzeResponse,
  BuildDiffResponse,
  EconomyStatus,
  GearAuditResponse,
  HoveredTreeNode,
  InspectorTab,
  OptimizerMode,
  PatchStatus,
  TreeVisualData,
} from "./types/optimizer";
import type {
  AppMode,
  DefensePref,
  KitAnalysisResponse,
  PlannerPlanResponse,
  PlaystylePref,
  ProgressionStage,
} from "./types/planner";

const SAMPLE_BUILD_URL = "https://pobb.in/qlXUlx_6e6T6";

export default function App() {
  const treeRef = useRef<PassiveTreeCanvasHandle | null>(null);

  // ── Optimize mode state ──────────────────────────────────────────────
  const [treeData, setTreeData] = useState<TreeVisualData | null>(null);
  const [economyStatus, setEconomyStatus] = useState<EconomyStatus | null>(null);
  const [patchStatus, setPatchStatus] = useState<PatchStatus | null>(null);
  const lastDataRevRef = useRef<number | null>(null);
  const [buildInput, setBuildInput] = useState<string>(SAMPLE_BUILD_URL);
  const [activeBuildInput, setActiveBuildInput] = useState<string>("");
  const effectiveBuildInput = (activeBuildInput || buildInput).trim();
  const [mode, setMode] = useState<OptimizerMode>("balanced");
  const [maxBudgetStr, setMaxBudgetStr] = useState<string>(() =>
    loadString(STORAGE_KEYS.maxBudget, "15")
  );
  const [recentBuilds, setRecentBuilds] = useState<RecentBuildEntry[]>(() => loadRecentBuilds());
  const [welcomeDismissed, setWelcomeDismissed] = useState<boolean>(false);
  const [data, setData] = useState<AnalyzeResponse | null>(null);
  const [activeTab, setActiveTab] = useState<InspectorTab>("quick");
  const [sheetOpen, setSheetOpen] = useState<boolean>(true);
  const [showDiff, setShowDiff] = useState<boolean>(true);
  const [analyzing, setAnalyzing] = useState<boolean>(false);
  const [syncing, setSyncing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [hovered, setHovered] = useState<HoveredTreeNode | null>(null);
  const [focusedNodeId, setFocusedNodeId] = useState<number | null>(null);
  const [auditData, setAuditData] = useState<GearAuditResponse | null>(null);
  const [auditLoading, setAuditLoading] = useState<boolean>(false);
  const [workbenchSlot, setWorkbenchSlot] = useState<string | null>(null);
  const [diffOpen, setDiffOpen] = useState<boolean>(false);
  const [diffResult, setDiffResult] = useState<BuildDiffResponse | null>(null);
  const [showDiffOverlay, setShowDiffOverlay] = useState<boolean>(false);

  // ── App mode toggle ──────────────────────────────────────────────────
  const [appMode, setAppMode] = useState<AppMode>("optimize");

  // ── Planner mode state ───────────────────────────────────────────────
  const [plannerSheetOpen, setPlannerSheetOpen] = useState<boolean>(true);
  const [plannerOutputOpen, setPlannerOutputOpen] = useState<boolean>(true);
  const [showHeatmap, setShowHeatmap] = useState<boolean>(true);
  const [plannerMainSkill, setPlannerMainSkill] = useState<string>("");
  const [plannerSecondary, setPlannerSecondary] = useState<string[]>([]);
  const [plannerDefensePref, setPlannerDefensePref] = useState<DefensePref>("auto");
  const [plannerPlaystyle, setPlannerPlaystyle] = useState<PlaystylePref>("auto");
  const [plannerTargetLevel, setPlannerTargetLevel] = useState<number>(95);
  const plannerReqSeqRef = useRef<number>(0);
  const [plannerClass, setPlannerClass] = useState<string | null>(null);
  const [plannerAscendancy, setPlannerAscendancy] = useState<string | null>(null);
  const [plannerKit, setPlannerKit] = useState<KitAnalysisResponse | null>(null);
  const [plannerPlan, setPlannerPlan] = useState<PlannerPlanResponse | null>(null);
  const [plannerStage, setPlannerStage] = useState<ProgressionStage>("lv95");
  const [plannerPinned, setPlannerPinned] = useState<number[]>([]);
  const [plannerExcluded, setPlannerExcluded] = useState<number[]>([]);
  const [plannerLoading, setPlannerLoading] = useState<boolean>(false);
  const [plannerError, setPlannerError] = useState<string | null>(null);
  const [paletteOpen, setPaletteOpen] = useState<boolean>(false);
  const [focusedJewelRing, setFocusedJewelRing] = useState<JewelRadiusRing | null>(null);
  const [liveStatus, setLiveStatus] = useState<LiveStatusResponse | null>(null);
  const [studioSubTabReq, setStudioSubTabReq] = useState<"rates" | "crafts" | "coach" | "market" | "atlas" | null>(null);
  const [coachItemTextReq, setCoachItemTextReq] = useState<string | null>(null);
  const [autoSyncPob, setAutoSyncPob] = useState<boolean>(() =>
    loadString(STORAGE_KEYS.autoSyncPob, "1") !== "0"
  );
  const lastAutoRevRef = useRef<string>("");

  // ── Derived ──────────────────────────────────────────────────────────
  const maxBudgetDiv = useMemo(() => {
    const num = Number(maxBudgetStr);
    return Number.isFinite(num) && num > 0 ? num : null;
  }, [maxBudgetStr]);

  // ── Initial data fetch ───────────────────────────────────────────────
  useEffect(() => {
    fetchTreeVisuals()
      .then((tv) => setTreeData(tv))
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load tree visuals")
      );

    fetchEconomyStatus()
      .then((st) => setEconomyStatus(st))
      .catch(() => {});

    const pollPatch = () => {
      fetchPatchStatus()
        .then((ps) => {
          setPatchStatus(ps);
          if (
            lastDataRevRef.current !== null &&
            ps.data_revision > lastDataRevRef.current
          ) {
            fetchTreeVisuals().then((tv) => setTreeData(tv)).catch(() => {});
            fetchEconomyStatus().then((st) => setEconomyStatus(st)).catch(() => {});
          }
          lastDataRevRef.current = ps.data_revision;
        })
        .catch(() => {});
    };
    pollPatch();
    const patchTimer = window.setInterval(pollPatch, 60000);

    const pollLive = () => {
      fetchLiveStatus()
        .then((ls) => setLiveStatus(ls))
        .catch(() => {});
    };
    pollLive();
    const liveTimer = window.setInterval(pollLive, 5000);
    return () => {
      window.clearInterval(liveTimer);
      window.clearInterval(patchTimer);
    };
  }, []);

  useEffect(() => {
    if (!patchStatus?.syncing) return;
    const fastTimer = window.setInterval(() => {
      fetchPatchStatus()
        .then((ps) => {
          setPatchStatus(ps);
          if (
            lastDataRevRef.current !== null &&
            ps.data_revision > lastDataRevRef.current
          ) {
            fetchTreeVisuals().then((tv) => setTreeData(tv)).catch(() => {});
            fetchEconomyStatus().then((st) => setEconomyStatus(st)).catch(() => {});
          }
          lastDataRevRef.current = ps.data_revision;
        })
        .catch(() => {});
    }, 5000);
    return () => window.clearInterval(fastTimer);
  }, [patchStatus?.syncing]);

  const handleSelectLive = useCallback(
    async (payload: {
      character_name?: string;
      pob_file_path?: string;
      bind_to_character?: boolean;
      unbind_character_pob?: boolean;
    }) => {
      try {
        const updated = await selectLiveCharacter(payload);
        setLiveStatus(updated);
        if (payload.pob_file_path && updated.character_pob_linked && updated.character_pob_path) {
          lastAutoRevRef.current = updated.character_build_revision || "";
          const liveBuild = await fetchActiveLiveBuild(updated.character_pob_path);
          if (liveBuild.available && liveBuild.build_input) {
            await runAnalysis(liveBuild.build_input);
          }
        }
      } catch {
        // Best-effort live switcher
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [maxBudgetDiv, mode]
  );

  const handleToggleAutoSyncPob = useCallback(() => {
    setAutoSyncPob((prev) => {
      const next = !prev;
      saveString(STORAGE_KEYS.autoSyncPob, next ? "1" : "0");
      return next;
    });
  }, []);

  // ── Optimize mode handlers ───────────────────────────────────────────
  const runAnalysis = useCallback(
    async (
      inputOverride?: string,
      modeOverride?: OptimizerMode,
      budgetOverride?: number | null
    ) => {
      const targetInput = (inputOverride ?? buildInput).trim();
      if (!targetInput) return;
      setAnalyzing(true);
      setError(null);
      try {
        const res = await analyzeBuild({
          build_input: targetInput,
          mode: modeOverride ?? mode,
          max_budget_div: budgetOverride !== undefined ? budgetOverride : maxBudgetDiv,
        });
        setData(res);
        setActiveBuildInput(targetInput);
        setSheetOpen(true);
        setFocusedNodeId(null);
        setAuditData(null);
        setWorkbenchSlot(null);
        setDiffResult(null);
        setShowDiffOverlay(false);
        setWelcomeDismissed(true);
        const label = `Lv ${res.build.level} ${res.build.ascendancy || res.build.class_name}${res.build.main_skill ? ` · ${res.build.main_skill}` : ""}`;
        setRecentBuilds(pushRecentBuild({ label, input: targetInput }));
      } catch (err) {
        setError(err instanceof Error ? err.message : "Build analysis failed");
      } finally {
        setAnalyzing(false);
      }
    },
    [buildInput, maxBudgetDiv, mode]
  );

  const handleModeChange = (nextMode: OptimizerMode) => {
    setMode(nextMode);
    if (data && effectiveBuildInput) {
      void runAnalysis(effectiveBuildInput, nextMode, maxBudgetDiv);
    }
  };

  const handleMaxBudgetChange = useCallback((v: string) => {
    setMaxBudgetStr(v);
    saveString(STORAGE_KEYS.maxBudget, v);
  }, []);

  const handleLoadLiveBuild = useCallback(async () => {
    setError(null);
    try {
      const liveBuild = await fetchActiveLiveBuild();
      if (liveBuild.available && liveBuild.build_input) {
        if (!liveBuild.build_input.startsWith("<")) {
          setBuildInput(liveBuild.build_input);
        }
        await runAnalysis(liveBuild.build_input);
      } else {
        setError("No local PoB2 build found yet — loading sample build instead.");
        setBuildInput(SAMPLE_BUILD_URL);
        await runAnalysis(SAMPLE_BUILD_URL);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load live PoB2 build");
    }
  }, [runAnalysis]);

  const handleSelectRecentBuild = useCallback(
    (input: string) => {
      setBuildInput(input);
      void runAnalysis(input);
    },
    [runAnalysis]
  );

  // Auto-load & auto-reload passive tree when linked PoB2 XML changes or character switches
  useEffect(() => {
    if (!autoSyncPob) return;
    if (!liveStatus?.character_pob_linked || !liveStatus.character_pob_path) return;
    const rev = liveStatus.character_build_revision || "";
    if (!rev || rev === lastAutoRevRef.current) return;
    lastAutoRevRef.current = rev;
    fetchActiveLiveBuild(liveStatus.character_pob_path)
      .then((liveBuild) => {
        if (liveBuild.available && liveBuild.build_input) {
          void runAnalysis(liveBuild.build_input);
        }
      })
      .catch(() => {});
  }, [
    autoSyncPob,
    liveStatus?.character_pob_linked,
    liveStatus?.character_pob_path,
    liveStatus?.character_build_revision,
    runAnalysis,
  ]);

  const handleSyncEconomy = async (forcePob = false) => {
    setSyncing(true);
    setError(null);
    try {
      const res = await triggerSystemSync({
        force_pob: forcePob,
        force_economy: true,
        check_upstream: true,
      });
      setPatchStatus(res.status);
      setEconomyStatus(res.economy);
      lastDataRevRef.current = res.status.data_revision;
      if (res.recompiled) {
        const tv = await fetchTreeVisuals();
        setTreeData(tv);
      }
      if (data && effectiveBuildInput) {
        void runAnalysis(effectiveBuildInput, mode, maxBudgetDiv);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Patch & economy sync failed");
    } finally {
      setSyncing(false);
    }
  };

  const handleForceRecompilePoB = () => {
    void handleSyncEconomy(true);
  };

  const handleLaunchPoBUpdater = async () => {
    try {
      const res = await launchPoB2Updater();
      if (!res.launched && res.reason) {
        setError(res.reason);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to launch PoB2 updater");
    }
  };

  const handleRunAudit = useCallback(async () => {
    const targetInput = effectiveBuildInput;
    if (!targetInput) return;
    setAuditLoading(true);
    setError(null);
    try {
      const res = await runGearAuditApi({ build_input: targetInput, mode });
      setAuditData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Gear audit failed");
    } finally {
      setAuditLoading(false);
    }
  }, [effectiveBuildInput, mode]);

  const handleOpenWorkbench = useCallback((slot: string) => {
    setDiffOpen(false);
    setWorkbenchSlot(slot);
  }, []);

  const handleOpenDiff = useCallback(() => {
    setWorkbenchSlot(null);
    setDiffOpen(true);
  }, []);

  const handleOpenInCraftCoach = useCallback((itemText: string) => {
    setCoachItemTextReq(itemText);
    setStudioSubTabReq("coach");
    setWorkbenchSlot(null);
    setAppMode("economy");
  }, []);

  const handleOpenStudio = useCallback((subTab: "rates" | "crafts" | "coach" | "market" | "atlas" = "rates") => {
    setStudioSubTabReq(subTab);
    setAppMode("economy");
  }, []);

  const handleFocusNode = useCallback((nodeId: number) => {
    setFocusedNodeId(nodeId);
    setShowDiff(true);
    treeRef.current?.flyToNode(nodeId, 0.23);
  }, []);

  const handleFocusJewel = useCallback((nodeId: number, radius: number, name: string) => {
    setFocusedNodeId(nodeId);
    if (radius > 0) {
      setFocusedJewelRing({ nodeId, radius, label: `${name} (${radius})` });
      treeRef.current?.flyToNode(nodeId, 0.14);
    } else {
      setFocusedJewelRing(null);
      treeRef.current?.flyToNode(nodeId, 0.23);
    }
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
        return;
      }
      if (e.key === "Escape") {
        if (paletteOpen) setPaletteOpen(false);
        else if (workbenchSlot) setWorkbenchSlot(null);
        else if (diffOpen) setDiffOpen(false);
        return;
      }
      const tag = (e.target as HTMLElement | null)?.tagName || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || paletteOpen) return;
      if (e.key === "1") setAppMode("optimize");
      else if (e.key === "2") setAppMode("planner");
      else if (e.key === "3") setAppMode("economy");
      else if (e.key.toLowerCase() === "h") {
        if (appMode === "planner") setShowHeatmap((v) => !v);
        else setShowDiff((v) => !v);
      } else if (e.key === " ") {
        e.preventDefault();
        treeRef.current?.centerOnBuild();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [appMode, paletteOpen, workbenchSlot, diffOpen]);

  const paletteActions = useMemo<PaletteAction[]>(
    () => [
      { id: "mode-opt", label: "Switch to Optimize Mode", hint: "1", group: "Actions", onRun: () => setAppMode("optimize") },
      { id: "mode-plan", label: "Switch to Skill Planner", hint: "2", group: "Actions", onRun: () => setAppMode("planner") },
      { id: "mode-eco", label: "Switch to Economy & Craft Studio", hint: "3", group: "Actions", onRun: () => setAppMode("economy") },
      { id: "studio-rates", label: "Studio: Rates & Materials", hint: "Studio", group: "Actions", onRun: () => { setAppMode("economy"); setStudioSubTabReq("rates"); } },
      { id: "studio-crafts", label: "Studio: Craft Scanner", hint: "Studio", group: "Actions", onRun: () => { setAppMode("economy"); setStudioSubTabReq("crafts"); } },
      { id: "studio-coach", label: "Studio: Item Craft Coach", hint: "Studio", group: "Actions", onRun: () => { setAppMode("economy"); setStudioSubTabReq("coach"); } },
      { id: "studio-market", label: "Studio: Item Market (Uniques)", hint: "Studio", group: "Actions", onRun: () => { setAppMode("economy"); setStudioSubTabReq("market"); } },
      { id: "studio-atlas", label: "Studio: Atlas Profit Planner", hint: "Studio", group: "Actions", onRun: () => { setAppMode("economy"); setStudioSubTabReq("atlas"); } },
      { id: "center-tree", label: "Center Passive Tree", hint: "Space", group: "Actions", onRun: () => treeRef.current?.centerOnBuild() },
      {
        id: "toggle-heat",
        label: appMode === "planner" ? "Toggle Synergy Heatmap" : "Toggle Diff Highlights",
        hint: "H",
        group: "Actions",
        onRun: () => (appMode === "planner" ? setShowHeatmap((v) => !v) : setShowDiff((v) => !v)),
      },
      {
        id: "run-audit",
        label: "Run PoB2 Gear Audit",
        hint: "Gear",
        group: "Actions",
        onRun: () => {
          setAppMode("optimize");
          setActiveTab("gear");
          void handleRunAudit();
        },
      },
      {
        id: "open-diff",
        label: "Compare Builds / Snapshots",
        hint: "Diff",
        group: "Actions",
        onRun: () => {
          setAppMode("optimize");
          handleOpenDiff();
        },
      },
    ],
    [appMode, handleRunAudit, handleOpenDiff]
  );

  const jewelRings = useMemo<JewelRadiusRing[]>(() => {
    if (appMode !== "optimize") return [];
    const base = (data?.accessories?.jewels || [])
      .filter((j) => j.radius > 0)
      .map((j) => ({ nodeId: j.node_id, radius: j.radius, label: j.name }));
    if (focusedJewelRing && !base.some((r) => r.nodeId === focusedJewelRing.nodeId)) {
      base.push(focusedJewelRing);
    }
    return base;
  }, [appMode, data?.accessories?.jewels, focusedJewelRing]);

  // ── Planner mode: runPlannerBuild ────────────────────────────────────
  const runPlannerBuild = useCallback(
    async (overrides?: {
      main_skill?: string;
      secondary_skills?: string[];
      class_name?: string | null;
      ascendancy?: string | null;
      defense_pref?: DefensePref;
      playstyle?: PlaystylePref;
      target_level?: number;
      pinned_nodes?: number[];
      excluded_nodes?: number[];
    }) => {
      const skill = overrides?.main_skill ?? plannerMainSkill;
      if (!skill) return;

      const seq = ++plannerReqSeqRef.current;
      setPlannerLoading(true);
      setPlannerError(null);

      try {
        const res = await generateSkillPlanApi({
          main_skill: skill,
          secondary_skills: overrides?.secondary_skills ?? plannerSecondary,
          class_name: overrides?.class_name !== undefined ? overrides.class_name : plannerClass,
          ascendancy:
            overrides?.ascendancy !== undefined ? overrides.ascendancy : plannerAscendancy,
          defense_pref: overrides?.defense_pref ?? plannerDefensePref,
          playstyle: overrides?.playstyle ?? plannerPlaystyle,
          pinned_nodes: overrides?.pinned_nodes ?? plannerPinned,
          excluded_nodes: overrides?.excluded_nodes ?? plannerExcluded,
          target_level: overrides?.target_level ?? plannerTargetLevel,
          use_pob_engine: true,
        });
        if (seq !== plannerReqSeqRef.current) return;
        setPlannerPlan(res);
        setPlannerKit(res.kit_analysis);
        setPlannerOutputOpen(true);
        setPlannerSheetOpen(false);
        window.setTimeout(() => treeRef.current?.centerOnBuild(), 80);
      } catch (err) {
        if (seq !== plannerReqSeqRef.current) return;
        setPlannerError(err instanceof Error ? err.message : "Planner build failed");
      } finally {
        if (seq === plannerReqSeqRef.current) {
          setPlannerLoading(false);
        }
      }
    },
    [
      plannerMainSkill,
      plannerSecondary,
      plannerClass,
      plannerAscendancy,
      plannerDefensePref,
      plannerPlaystyle,
      plannerTargetLevel,
      plannerPinned,
      plannerExcluded,
    ]
  );

  // ── Planner mode: pin / exclude ──────────────────────────────────────
  const handleTogglePin = useCallback(
    (nodeId: number) => {
      setPlannerPinned((prevPinned) => {
        const nextPinned = prevPinned.includes(nodeId)
          ? prevPinned.filter((id) => id !== nodeId)
          : [...prevPinned, nodeId];

        setPlannerExcluded((prevExcluded) => {
          const nextExcluded = prevExcluded.filter((id) => id !== nodeId);
          void runPlannerBuild({ pinned_nodes: nextPinned, excluded_nodes: nextExcluded });
          return nextExcluded;
        });

        return nextPinned;
      });
    },
    [runPlannerBuild]
  );

  const handleToggleExclude = useCallback(
    (nodeId: number) => {
      setPlannerExcluded((prevExcluded) => {
        const nextExcluded = prevExcluded.includes(nodeId)
          ? prevExcluded.filter((id) => id !== nodeId)
          : [...prevExcluded, nodeId];

        setPlannerPinned((prevPinned) => {
          const nextPinned = prevPinned.filter((id) => id !== nodeId);
          void runPlannerBuild({ pinned_nodes: nextPinned, excluded_nodes: nextExcluded });
          return nextPinned;
        });

        return nextExcluded;
      });
    },
    [runPlannerBuild]
  );

  // ── Planner mode: skill selection handlers (NO forced class lock-in!) ──
  const handlePlannerMainSkillChange = useCallback(
    (skill: string) => {
      setPlannerMainSkill(skill);
      setPlannerClass(null);
      setPlannerAscendancy(null);
      setPlannerPlan(null);
      setPlannerError(null);
      setPlannerLoading(true);
      analyzeSkillKitApi({
        main_skill: skill,
        secondary_skills: plannerSecondary,
        defense_pref: plannerDefensePref,
        playstyle: plannerPlaystyle,
      })
        .then((kit) => setPlannerKit(kit))
        .catch((err) => setPlannerError(err instanceof Error ? err.message : "Skill analysis failed"))
        .finally(() => setPlannerLoading(false));
    },
    [plannerSecondary, plannerDefensePref, plannerPlaystyle]
  );

  const handleSelectMetaPreset = useCallback(
    (skill: string, className: string, ascendancy: string) => {
      setPlannerMainSkill(skill);
      setPlannerClass(className);
      setPlannerAscendancy(ascendancy);
      void runPlannerBuild({ main_skill: skill, class_name: className, ascendancy });
    },
    [runPlannerBuild]
  );

  const handleSelectAscendancy = useCallback(
    (className: string, ascendancy: string) => {
      setPlannerClass(className);
      setPlannerAscendancy(ascendancy);
      void runPlannerBuild({ class_name: className, ascendancy });
    },
    [runPlannerBuild]
  );

  const handleClearMainSkill = useCallback(() => {
    setPlannerMainSkill("");
    setPlannerKit(null);
    setPlannerPlan(null);
  }, []);

  const handleAddSecondarySkill = useCallback(
    (skill: string) => {
      setPlannerSecondary((prev) => {
        if (prev.includes(skill) || skill === plannerMainSkill) return prev;
        const next = [...prev, skill];
        if (plannerMainSkill) void runPlannerBuild({ secondary_skills: next });
        return next;
      });
    },
    [plannerMainSkill, runPlannerBuild]
  );

  const handleRemoveSecondarySkill = useCallback(
    (skill: string) => {
      setPlannerSecondary((prev) => {
        const next = prev.filter((s) => s !== skill);
        if (plannerMainSkill) void runPlannerBuild({ secondary_skills: next });
        return next;
      });
    },
    [plannerMainSkill, runPlannerBuild]
  );

  const handlePlannerDefensePrefChange = useCallback(
    (pref: DefensePref) => {
      setPlannerDefensePref(pref);
      if (plannerMainSkill) void runPlannerBuild({ defense_pref: pref });
    },
    [plannerMainSkill, runPlannerBuild]
  );

  const handlePlannerPlaystyleChange = useCallback(
    (pref: PlaystylePref) => {
      setPlannerPlaystyle(pref);
      if (plannerMainSkill) void runPlannerBuild({ playstyle: pref });
    },
    [plannerMainSkill, runPlannerBuild]
  );

  // ── Open in Optimizer handoff ────────────────────────────────────────
  const handleOpenInOptimizer = useCallback(
    (exportCode: string) => {
      setAppMode("optimize");
      setBuildInput(exportCode);
      void runAnalysis(exportCode);
    },
    [runAnalysis]
  );

  // ── Optimize mode derived data ───────────────────────────────────────
  const recommendedAddIds = useMemo(
    () => (data ? data.passive_additions.map((n) => n.node_id) : []),
    [data]
  );
  const recommendedPathIds = useMemo(
    () => (data ? data.passive_additions.flatMap((n) => n.path_node_ids) : []),
    [data]
  );
  const recommendedDropIds = useMemo(
    () => (data ? data.passive_removals.slice(0, 5).map((n) => n.node_id) : []),
    [data]
  );

  const recommendationMap = useMemo(() => {
    const map = new Map<
      number,
      { deltaLabel: string; hops?: number; reason?: string; actionKind?: "Upgrade" | "Refund" | "Anoint" }
    >();
    if (!data) return map;
    for (const a of data.passive_additions) {
      const d = formatPoBDelta(a, `+${Math.round(a.score)} score`);
      map.set(a.node_id, {
        deltaLabel: d.secondary ? `${d.primary} · ${d.secondary}` : d.primary,
        hops: a.points_needed ?? a.hops,
        reason: a.reasons[0] || "High efficiency upgrade along your current tree path.",
        actionKind: "Upgrade",
      });
    }
    for (const d of data.passive_removals.slice(0, 5)) {
      const pd = formatPoBDelta(d, `Drop (${Math.round(d.score)})`);
      map.set(d.node_id, {
        deltaLabel: d.pob_verified ? `Drop (${pd.primary})` : pd.primary,
        reason: d.reasons[0] || "Low value node — refund to fund stronger cluster.",
        actionKind: "Refund",
      });
    }
    for (const an of data.anoint_recommendations) {
      if (!map.has(an.node_id)) {
        const ad = formatPoBDelta(an, `Anoint +${Math.round(an.score)}`);
        map.set(an.node_id, {
          deltaLabel: an.pob_verified ? `Anoint ${ad.primary}` : ad.primary,
          reason: an.reasons[0] || an.recipe.join(" + "),
          actionKind: "Anoint",
        });
      }
    }
    return map;
  }, [data]);

  const leagueName = data?.economy.league || economyStatus?.league || "Offline";
  const exPerDiv = data?.economy.ex_per_div || economyStatus?.rates?.ex_per_div || 0;

  // ── Tree canvas props (mode-dependent) ───────────────────────────────
  const treeCanvasProps = useMemo(() => {
    if (appMode === "planner") {
      return {
        allocatedNodes: plannerPlan?.route.stages[plannerStage]?.all_nodes || [],
        recommendedAddIds: [] as number[],
        recommendedPathIds: [] as number[],
        recommendedDropIds: [] as number[],
        activeClassName: plannerPlan?.route.class_name || plannerClass || "Sorceress",
        activeAscendancy: plannerPlan?.route.ascendancy || plannerAscendancy || "Chronomancer",
        showDiff: false,
        sheetOpen: plannerSheetOpen,
        focusedNodeId: null as number | null,
        heatmapScores: showHeatmap ? plannerPlan?.route.heatmap : undefined,
        pinnedNodeIds: plannerPinned,
        excludedNodeIds: plannerExcluded,
        onSelectNode: (node: { id: number }) => handleTogglePin(node.id),
        onContextMenuNode: (node: { id: number }) => handleToggleExclude(node.id),
      };
    }
    if (appMode === "optimize" && showDiffOverlay && diffResult) {
      return {
        allocatedNodes: diffResult.tree_diff.shared_nodes,
        recommendedAddIds: diffResult.tree_diff.only_b_nodes,
        recommendedPathIds: [] as number[],
        recommendedDropIds: diffResult.tree_diff.only_a_nodes,
        activeClassName: diffResult.build_a_meta.class_name || data?.build.class_name || "Sorceress",
        activeAscendancy: diffResult.build_a_meta.ascendancy || data?.build.ascendancy || "Chronomancer",
        showDiff: true,
        sheetOpen,
        focusedNodeId,
        heatmapScores: undefined as Record<string, number> | undefined,
        pinnedNodeIds: undefined as number[] | undefined,
        excludedNodeIds: undefined as number[] | undefined,
        onSelectNode: undefined as ((node: { id: number }) => void) | undefined,
        onContextMenuNode: undefined as ((node: { id: number }) => void) | undefined,
      };
    }
    return {
      allocatedNodes: data?.build.allocated_nodes || [],
      recommendedAddIds,
      recommendedPathIds,
      recommendedDropIds,
      activeClassName: data?.build.class_name || "Sorceress",
      activeAscendancy: data?.build.ascendancy || "Chronomancer",
      showDiff,
      sheetOpen,
      focusedNodeId,
      heatmapScores: undefined as Record<string, number> | undefined,
      pinnedNodeIds: undefined as number[] | undefined,
      excludedNodeIds: undefined as number[] | undefined,
      onSelectNode: undefined as ((node: { id: number }) => void) | undefined,
      onContextMenuNode: undefined as ((node: { id: number }) => void) | undefined,
    };
  }, [
    appMode,
    plannerPlan,
    plannerStage,
    plannerClass,
    plannerAscendancy,
    plannerSheetOpen,
    plannerPinned,
    plannerExcluded,
    showHeatmap,
    handleTogglePin,
    handleToggleExclude,
    showDiffOverlay,
    diffResult,
    data,
    recommendedAddIds,
    recommendedPathIds,
    recommendedDropIds,
    showDiff,
    sheetOpen,
    focusedNodeId,
  ]);

  return (
    <div className="app-viewport">
      <PassiveTreeCanvas
        ref={treeRef}
        treeData={treeData}
        {...treeCanvasProps}
        jewelRings={jewelRings}
        onHoverNode={setHovered}
      />

      <TopCommandPill
        buildInput={buildInput}
        onBuildInputChange={setBuildInput}
        onAnalyze={() => void runAnalysis(buildInput)}
        analyzing={analyzing}
        mode={mode}
        onModeChange={handleModeChange}
        maxBudgetStr={maxBudgetStr}
        onMaxBudgetChange={handleMaxBudgetChange}
        leagueName={leagueName}
        exPerDiv={exPerDiv}
        economyLoaded={Boolean(economyStatus?.loaded || data?.economy.loaded)}
        syncing={syncing || Boolean(patchStatus?.syncing)}
        onSync={() => void handleSyncEconomy(false)}
        patchStatus={patchStatus}
        onForceRecompilePoB={handleForceRecompilePoB}
        onLaunchPoBUpdater={() => void handleLaunchPoBUpdater()}
        currencyIcons={data?.economy.currency_icons || economyStatus?.currency_icons}
        appMode={appMode}
        onAppModeChange={setAppMode}
        onOpenPalette={() => setPaletteOpen(true)}
        liveStatus={liveStatus}
        onSelectLive={handleSelectLive}
        onLoadLiveBuild={() => void handleLoadLiveBuild()}
        autoSyncPob={autoSyncPob}
        onToggleAutoSyncPob={handleToggleAutoSyncPob}
        onOpenPlannerForChar={() => setAppMode("planner")}
        recentBuilds={recentBuilds}
        onSelectRecentBuild={handleSelectRecentBuild}
      />

      {appMode === "optimize" && !data && !analyzing && !welcomeDismissed && (
        <WelcomeHeroCard
          localBuildLabel={
            liveStatus?.active_build_label || liveStatus?.local_pob_builds?.[0]?.name || null
          }
          analyzing={analyzing}
          onLoadLiveBuild={() => void handleLoadLiveBuild()}
          onLoadSample={() => {
            setBuildInput(SAMPLE_BUILD_URL);
            void runAnalysis(SAMPLE_BUILD_URL);
          }}
          onOpenPlanner={() => setAppMode("planner")}
          onDismiss={() => setWelcomeDismissed(true)}
        />
      )}

      {appMode === "optimize" && (
        <InspectorSheet
          open={sheetOpen}
          onToggleOpen={() => setSheetOpen((v) => !v)}
          activeTab={activeTab}
          onTabChange={setActiveTab}
          data={data}
          economyStatus={economyStatus}
          maxBudgetDiv={maxBudgetDiv}
          error={error}
          analyzing={analyzing}
          syncing={syncing}
          focusedNodeId={focusedNodeId}
          onFocusNode={handleFocusNode}
          onSyncEconomy={() => void handleSyncEconomy()}
          onLoadSample={() => {
            setBuildInput(SAMPLE_BUILD_URL);
            void runAnalysis(SAMPLE_BUILD_URL);
          }}
          auditData={auditData}
          auditLoading={auditLoading}
          workbenchSlot={workbenchSlot}
          onRunAudit={() => void handleRunAudit()}
          onOpenWorkbench={handleOpenWorkbench}
          onFocusJewel={handleFocusJewel}
          onOpenDiff={handleOpenDiff}
          onOpenStudio={handleOpenStudio}
        />
      )}

      {appMode === "optimize" && (
        <BuildDiffDrawer
          open={diffOpen}
          onClose={() => setDiffOpen(false)}
          currentBuildInput={effectiveBuildInput}
          currentData={data}
          diffResult={diffResult}
          onDiffResult={(res) => {
            setDiffResult(res);
            if (res) setShowDiffOverlay(true);
            else setShowDiffOverlay(false);
          }}
          showTreeOverlay={showDiffOverlay}
          onToggleTreeOverlay={() => setShowDiffOverlay((v) => !v)}
          onFocusNode={handleFocusNode}
        />
      )}

      {appMode === "optimize" && data && workbenchSlot && (
        <GearWorkbenchDrawer
          slot={workbenchSlot}
          equippedItem={data.build.equipped_items?.[workbenchSlot]}
          componentRecommendations={data.component_recommendations}
          buildInput={effectiveBuildInput}
          mode={mode}
          maxBudgetDiv={maxBudgetDiv}
          league={leagueName}
          auditData={auditData}
          onClose={() => setWorkbenchSlot(null)}
          onOpenInCraftCoach={handleOpenInCraftCoach}
        />
      )}

      {appMode === "planner" && (
        <>
          <SkillPlannerSheet
            open={plannerSheetOpen}
            onToggleOpen={() => setPlannerSheetOpen((v) => !v)}
            mainSkill={plannerMainSkill}
            secondarySkills={plannerSecondary}
            onSelectMainSkill={handlePlannerMainSkillChange}
            onAddSecondarySkill={handleAddSecondarySkill}
            onRemoveSecondarySkill={handleRemoveSecondarySkill}
            onClearMainSkill={handleClearMainSkill}
            defensePref={plannerDefensePref}
            onDefensePrefChange={handlePlannerDefensePrefChange}
            playstylePref={plannerPlaystyle}
            onPlaystylePrefChange={handlePlannerPlaystyleChange}
            targetLevel={plannerTargetLevel}
            onTargetLevelChange={(lvl) => {
              setPlannerTargetLevel(lvl);
              if (plannerMainSkill) void runPlannerBuild({ target_level: lvl });
            }}
            selectedClass={plannerClass}
            selectedAscendancy={plannerAscendancy}
            onSelectAscendancy={handleSelectAscendancy}
            kitAnalysis={plannerKit}
            pinnedNodes={plannerPinned}
            excludedNodes={plannerExcluded}
            onTogglePinNode={handleTogglePin}
            onToggleExcludeNode={handleToggleExclude}
            loading={plannerLoading}
            error={plannerError}
            onBuildPlan={() => void runPlannerBuild()}
            onSelectMetaPreset={handleSelectMetaPreset}
          />

          {plannerPlan && (
            <>
              <SkillPlanOutputDrawer
                open={plannerOutputOpen}
                onToggleOpen={() => setPlannerOutputOpen((v) => !v)}
                plan={plannerPlan}
                stage={plannerStage}
                pinnedNodes={plannerPinned}
                excludedNodes={plannerExcluded}
                onRemovePinned={handleTogglePin}
                onRemoveExcluded={handleToggleExclude}
                onFocusNode={handleFocusNode}
                onOpenInOptimizer={handleOpenInOptimizer}
                onSelectAscendancy={handleSelectAscendancy}
                liveLevel={liveStatus?.client_txt_found ? liveStatus.level : null}
                liveCharacterName={liveStatus?.client_txt_found ? liveStatus.character_name : null}
                onStageChange={setPlannerStage}
              />
              <LevelTimelinePill
                stage={plannerStage}
                onStageChange={setPlannerStage}
                mainPoints={plannerPlan.route.stages[plannerStage]?.main_points ?? plannerPlan.route.main_points_used}
                ascPoints={plannerPlan.route.stages[plannerStage]?.ascendancy_points ?? plannerPlan.route.ascendancy_points_used}
                showHeatmap={showHeatmap}
                onToggleHeatmap={() => setShowHeatmap((v) => !v)}
                liveLevel={liveStatus?.client_txt_found ? liveStatus.level : null}
              />
            </>
          )}
        </>
      )}

      {appMode !== "economy" && (
        <TreeOverlayControls
          appMode={appMode}
          treeNodes={treeData?.nodes || []}
          onFlyToNode={(nid, z) => treeRef.current?.flyToNode(nid, z ?? 0.24)}
          onFocusNode={handleFocusNode}
          focusedNodeId={focusedNodeId}
          data={data}
          showDiff={showDiff}
          showDiffOverlay={showDiffOverlay}
          diffResult={diffResult}
          recommendedAddCount={recommendedAddIds.length}
          recommendedDropCount={recommendedDropIds.length}
          jewelCount={jewelRings.length}
          rightDrawerOpen={Boolean(workbenchSlot) || diffOpen}
          plannerPlan={plannerPlan}
          pinnedCount={plannerPinned.length}
          excludedCount={plannerExcluded.length}
          showHeatmap={showHeatmap}
        />
      )}

      {appMode === "economy" && (
        <EconomyCraftStudio
          syncing={syncing}
          onSync={() => void handleSyncEconomy()}
          refreshToken={economyStatus?.fetched_at ?? 0}
          requestedSubTab={studioSubTabReq}
          onSubTabHandled={() => setStudioSubTabReq(null)}
          requestedCoachItemText={coachItemTextReq}
          onCoachItemConsumed={() => setCoachItemTextReq(null)}
        />
      )}

      {appMode !== "economy" && (
      <TreeControlsPill
        showDiff={showDiff}
        sheetOpen={appMode === "planner" ? plannerSheetOpen : sheetOpen}
        onZoomIn={() => treeRef.current?.zoomIn()}
        onZoomOut={() => treeRef.current?.zoomOut()}
        onCenter={() => treeRef.current?.centerOnBuild()}
        onToggleDiff={() => setShowDiff((v) => !v)}
        onToggleSheet={() =>
          appMode === "planner" ? setPlannerSheetOpen((v) => !v) : setSheetOpen((v) => !v)
        }
        isPlannerMode={appMode === "planner"}
        showHeatmap={showHeatmap}
        onToggleHeatmap={() => setShowHeatmap((v) => !v)}
      />
      )}

      {appMode !== "economy" && (
      <NodePopover
        hovered={hovered}
        recommendation={hovered && appMode === "optimize" ? recommendationMap.get(hovered.node.id) : undefined}
        plannerHint={
          hovered && appMode === "planner"
            ? {
                synergyPct: plannerPlan?.route.heatmap?.[String(hovered.node.id)]
                  ? Math.round(plannerPlan.route.heatmap[String(hovered.node.id)] * 100)
                  : undefined,
                pinned: plannerPinned.includes(hovered.node.id),
                excluded: plannerExcluded.includes(hovered.node.id),
              }
            : undefined
        }
      />
      )}
      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        actions={paletteActions}
        treeNodes={treeData?.nodes || []}
        onJumpToNode={(nid) => {
          setFocusedNodeId(nid);
          treeRef.current?.flyToNode(nid, 0.23);
        }}
        onPickSkill={(skillName) => {
          setAppMode("planner");
          handlePlannerMainSkillChange(skillName);
        }}
      />
    </div>
  );
}
