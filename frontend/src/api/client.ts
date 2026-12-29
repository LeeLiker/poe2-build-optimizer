import type {
  AnalyzeResponse,
  BuildDiffResponse,
  EconomyStatus,
  GearAuditResponse,
  GearCompareResponse,
  GearSynthesizeResponse,
  LaunchUpdaterResponse,
  OptimizerMode,
  PatchStatus,
  SystemSyncResponse,
  TreeVisualData,
} from "../types/optimizer";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err?.detail) detail = err.detail;
    } catch {
      // Ignore parse errors
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function fetchTreeVisuals(): Promise<TreeVisualData> {
  return requestJson<TreeVisualData>("/api/tree/visual");
}

export function fetchEconomyStatus(): Promise<EconomyStatus> {
  return requestJson<EconomyStatus>("/api/economy/status");
}

export function syncEconomy(league?: string): Promise<EconomyStatus> {
  return requestJson<EconomyStatus>("/api/economy/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(league ? { league } : {}),
  });
}

export function fetchPatchStatus(): Promise<PatchStatus> {
  return requestJson<PatchStatus>("/api/system/patch-status");
}

export function triggerSystemSync(opts?: {
  force_pob?: boolean;
  force_economy?: boolean;
  check_upstream?: boolean;
}): Promise<SystemSyncResponse> {
  return requestJson<SystemSyncResponse>("/api/system/sync", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      force_pob: opts?.force_pob ?? false,
      force_economy: opts?.force_economy ?? true,
      check_upstream: opts?.check_upstream ?? true,
    }),
  });
}

export function launchPoB2Updater(): Promise<LaunchUpdaterResponse> {
  return requestJson<LaunchUpdaterResponse>("/api/system/launch-pob-updater", {
    method: "POST",
  });
}

export function analyzeBuild(params: {
  build_input: string;
  mode: OptimizerMode;
  max_budget_div: number | null;
  max_hops?: number;
}): Promise<AnalyzeResponse> {
  return requestJson<AnalyzeResponse>("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      build_input: params.build_input,
      mode: params.mode,
      max_budget_div: params.max_budget_div && params.max_budget_div > 0 ? params.max_budget_div : null,
      max_hops: params.max_hops ?? 3,
    }),
  });
}

export function runGearAuditApi(params: {
  build_input: string;
  mode: OptimizerMode;
}): Promise<GearAuditResponse> {
  return requestJson<GearAuditResponse>("/api/gear/audit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
}

export function synthesizeGearApi(params: {
  build_input: string;
  slot: string;
  mode: OptimizerMode;
  max_budget_div: number | null;
  league?: string;
  base_type?: string;
}): Promise<GearSynthesizeResponse> {
  return requestJson<GearSynthesizeResponse>("/api/gear/synthesize", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      build_input: params.build_input,
      slot: params.slot,
      mode: params.mode,
      max_budget_div: params.max_budget_div && params.max_budget_div > 0 ? params.max_budget_div : null,
      league: params.league,
      base_type: params.base_type,
    }),
  });
}

export function compareGearItemApi(params: {
  build_input: string;
  slot: string;
  item_text: string;
}): Promise<GearCompareResponse> {
  return requestJson<GearCompareResponse>("/api/gear/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
}

export function compareBuildsApi(params: {
  build_a_input: string;
  build_b_input: string;
  use_pob_engine?: boolean;
}): Promise<BuildDiffResponse> {
  return requestJson<BuildDiffResponse>("/api/build/diff", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      build_a_input: params.build_a_input,
      build_b_input: params.build_b_input,
      use_pob_engine: params.use_pob_engine ?? true,
    }),
  });
}
