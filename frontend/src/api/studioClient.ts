import type {
  StudioOverviewResponse,
  StudioMaterialsResponse,
  StudioUniquesResponse,
  StudioCraftsResponse,
  CustomCraftRecipeInput,
  CraftWatchAlert,
  StudioAtlasResponse,
  CraftVsBuyResponse,
  CraftCoachSample,
  ItemCraftCoachResponse,
  CraftSimulateResponse,
  CraftRecombineResponse,
  HybridAtlasResponse,
  AtlasSessionSummary,
  LiveStatusResponse,
  ActiveLiveBuildResponse,
  QuickPriceCheckResponse,
} from "../types/studio";

const BASE = "/api/studio";

function buildParams(params?: Record<string, unknown>): string {
  if (!params) return "";
  const entries = Object.entries(params).filter(
    ([, v]) => v !== undefined && v !== null && v !== ""
  );
  if (entries.length === 0) return "";
  const sp = new URLSearchParams();
  for (const [k, v] of entries) {
    sp.set(k, String(v));
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : "";
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers as Record<string, string>) },
    ...init,
  });

  if (!res.ok) {
    let detail = `HTTP ${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") {
        detail = body.detail;
      } else if (body && typeof body.detail === "object" && body.detail !== null) {
        detail = JSON.stringify(body.detail);
      }
    } catch {
      // If JSON parsing fails, keep the default detail message
    }
    throw new Error(detail);
  }

  return res.json() as Promise<T>;
}

export function fetchStudioOverview(): Promise<StudioOverviewResponse> {
  return request<StudioOverviewResponse>(`${BASE}/overview`);
}

export function fetchStudioMaterials(params?: {
  category?: string;
  q?: string;
  sort_by?: string;
  limit?: number;
}): Promise<StudioMaterialsResponse> {
  return request<StudioMaterialsResponse>(`${BASE}/materials${buildParams(params)}`);
}

export function fetchStudioUniques(params?: {
  category?: string;
  q?: string;
  min_div?: number;
  sort_by?: string;
  limit?: number;
}): Promise<StudioUniquesResponse> {
  return request<StudioUniquesResponse>(`${BASE}/uniques${buildParams(params)}`);
}

export function fetchStudioCrafts(params?: {
  fee_rate?: number;
  spread_rate?: number;
  batch_size?: number;
  budget_div?: number;
  sort_by?: string;
}): Promise<StudioCraftsResponse> {
  return request<StudioCraftsResponse>(`${BASE}/crafts${buildParams(params)}`);
}

export function createCustomCraft(req: CustomCraftRecipeInput): Promise<{ ok: boolean; recipe: { id: string; name: string } }> {
  return request<{ ok: boolean; recipe: { id: string; name: string } }>(`${BASE}/crafts/custom`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function deleteCustomCraft(recipeId: string): Promise<{ ok: boolean; deleted: boolean }> {
  return request<{ ok: boolean; deleted: boolean }>(`${BASE}/crafts/custom/${encodeURIComponent(recipeId)}`, {
    method: "DELETE",
  });
}

export function toggleCraftWatchlist(req: {
  route_id: string;
  min_roi_pct?: number;
  watch?: boolean;
}): Promise<{ watched: boolean; route_id: string; alerts: CraftWatchAlert[]; watchlist: Record<string, number> }> {
  return request<{ watched: boolean; route_id: string; alerts: CraftWatchAlert[]; watchlist: Record<string, number> }>(
    `${BASE}/crafts/watchlist`,
    { method: "POST", body: JSON.stringify(req) }
  );
}

export function fetchAtlasProfit(params?: {
  maps_per_hour?: number;
  tablet_tier?: "alch_go" | "mid" | "juiced";
  completion_rate?: number;
  budget_div?: number;
  use_live_pace?: boolean;
}): Promise<StudioAtlasResponse> {
  return request<StudioAtlasResponse>(`${BASE}/atlas-profit${buildParams(params)}`);
}

export function computeHybridAtlas(req: {
  mechanics: string[];
  tower_overlaps: number;
  maps_per_hour: number;
  completion_rate?: number;
}): Promise<HybridAtlasResponse> {
  return request<HybridAtlasResponse>(`${BASE}/atlas-profit/hybrid`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function fetchAtlasSession(): Promise<AtlasSessionSummary> {
  return request<AtlasSessionSummary>(`${BASE}/atlas-session`);
}

export function startAtlasSession(req: {
  strategy_id: string;
  strategy_name: string;
  expected_div_hr: number;
}): Promise<AtlasSessionSummary> {
  return request<AtlasSessionSummary>(`${BASE}/atlas-session/start`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function logAtlasDrop(req: {
  name: string;
  qty?: number;
  unit_ex?: number;
}): Promise<AtlasSessionSummary> {
  return request<AtlasSessionSummary>(`${BASE}/atlas-session/drop`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function logAtlasMap(count = 1): Promise<AtlasSessionSummary> {
  return request<AtlasSessionSummary>(`${BASE}/atlas-session/map`, {
    method: "POST",
    body: JSON.stringify({ count }),
  });
}

export function stopAtlasSession(): Promise<AtlasSessionSummary> {
  return request<AtlasSessionSummary>(`${BASE}/atlas-session/stop`, {
    method: "POST",
  });
}

export function fetchCraftVsBuy(req: {
  slot: string;
  target_mods: string[];
  budget_tier?: "budget" | "mid" | "endgame";
}): Promise<CraftVsBuyResponse> {
  return request<CraftVsBuyResponse>(`${BASE}/craft-vs-buy`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function fetchCraftCoachSamples(): Promise<{ items: CraftCoachSample[] }> {
  return request<{ items: CraftCoachSample[] }>(`${BASE}/item-craft-coach/samples`);
}

export function analyzeItemCraftCoach(req: {
  item_text: string;
  archetype?: string;
  budget_tier?: "budget" | "mid" | "endgame";
  craft_goal?: "quick_upgrade" | "endgame_bis" | "profit_flip";
  coach_mode?: "character_leveling" | "endgame_trading";
  character_level?: number | null;
  context_mode?: string | null;
  build_input?: string | null;
  previous_item_text?: string | null;
}): Promise<ItemCraftCoachResponse> {
  return request<ItemCraftCoachResponse>(`${BASE}/item-craft-coach`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function simulateCraftCoach(req: {
  item_text: string;
  action: string;
  archetype?: string;
  trials?: number;
  seed?: number | null;
}): Promise<CraftSimulateResponse> {
  return request<CraftSimulateResponse>(`${BASE}/item-craft-coach/simulate`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function evaluateRecombinator(req: {
  left_item_text: string;
  right_item_text: string;
  archetype?: string;
}): Promise<CraftRecombineResponse> {
  return request<CraftRecombineResponse>(`${BASE}/item-craft-coach/recombine`, {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function fetchLiveStatus(): Promise<LiveStatusResponse> {
  return request<LiveStatusResponse>("/api/live/status");
}

export function selectLiveCharacter(req: {
  character_name?: string;
  class_name?: string;
  level?: number;
  pob_file_path?: string;
  bind_to_character?: boolean;
  unbind_character_pob?: boolean;
  client_txt_path?: string;
}): Promise<LiveStatusResponse> {
  return request<LiveStatusResponse>("/api/live/select-character", {
    method: "POST",
    body: JSON.stringify(req),
  });
}


import type { OverlayInventoryResponse } from "../types/studio";

export function fetchOverlayInventory(source: "live" | "build" = "live"): Promise<OverlayInventoryResponse> {
  return request<OverlayInventoryResponse>(`/api/overlay/inventory?source=${encodeURIComponent(source)}`);
}

export function clearCharGear(): Promise<{ ok: boolean; inventory: OverlayInventoryResponse }> {
  return request("/api/overlay/clear-char-gear", { method: "POST" });
}

export function syncOverlaySlot(req: {
  item_text: string;
  slot?: string;
  prefer_ring2?: boolean;
}): Promise<{ ok: boolean; slot: string; inventory: OverlayInventoryResponse }> {
  return request("/api/overlay/sync-slot", {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function deleteOverlayOverride(slot: string): Promise<{
  ok: boolean;
  removed: boolean;
  inventory: OverlayInventoryResponse;
}> {
  return request(`/api/overlay/override/${encodeURIComponent(slot)}`, {
    method: "DELETE",
  });
}

export function deleteLootTrayItem(itemId: string): Promise<{ ok: boolean; removed: boolean }> {
  return request(`/api/overlay/loot-tray/${encodeURIComponent(itemId)}`, {
    method: "DELETE",
  });
}

export function clearLootTray(): Promise<{ ok: boolean }> {
  return request("/api/overlay/loot-tray/clear", { method: "POST" });
}

export function analyzeOverlayItemApi(req: {
  item_text: string;
  build_input?: string | null;
  slot?: string | null;
  archetype?: string;
  budget_tier?: "budget" | "mid" | "endgame";
  craft_goal?: "quick_upgrade" | "endgame_bis" | "profit_flip";
  previous_item_text?: string | null;
}): Promise<{
  ok: boolean;
  slot: string;
  name: string;
  rarity: string;
  delta?: { dps_pct?: number; ehp_pct?: number; es_delta?: number; req_met?: boolean };
  warnings?: string[];
  price_div?: number | null;
  price_ex?: number | null;
  craft_coach: ItemCraftCoachResponse;
  live_context?: Record<string, unknown>;
}> {
  return request("/api/gear/overlay-analyze", {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function fetchActiveLiveBuild(pobFilePath?: string): Promise<ActiveLiveBuildResponse> {
  const qs = pobFilePath ? `?pob_file_path=${encodeURIComponent(pobFilePath)}` : "";
  return request<ActiveLiveBuildResponse>(`/api/live/active-build${qs}`);
}

export function quickPriceCheck(text: string): Promise<QuickPriceCheckResponse> {
  return request<QuickPriceCheckResponse>(`${BASE}/quick-price-check`, {
    method: "POST",
    body: JSON.stringify({ text }),
  });
}
