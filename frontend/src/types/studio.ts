export interface StudioRates {
  ex_per_div: number;
  chaos_per_div: number;
  ex_per_chaos: number;
}

export interface StudioCategorySummary {
  category: string;
  count: number;
  top_item: string;
  top_price_ex: number;
  icon: string | null;
}

export interface StudioHighlight {
  name: string;
  category: string;
  price_ex: number;
  price_div: number;
  icon: string | null;
}

export interface StudioOverviewResponse {
  league: string;
  fetched_at: number | null;
  rates: StudioRates;
  counts: {
    materials: number;
    uniques: number;
    categories: number;
  };
  category_summary: StudioCategorySummary[];
  highlights: StudioHighlight[];
}

export interface StudioMaterialItem {
  name: string;
  category: string;
  price_ex: number;
  price_div: number;
  volume_ex?: number | null;
  icon?: string | null;
}

export interface StudioMaterialsResponse {
  total: number;
  categories: string[];
  items: StudioMaterialItem[];
}

export interface StudioUniqueItem {
  name: string;
  base_type: string;
  category: string;
  price_ex: number;
  price_div: number;
  listing_count: number;
  corrupted: boolean;
  change_pct: number;
  icon?: string | null;
}

export interface StudioUniquesResponse {
  total: number;
  categories: string[];
  items: StudioUniqueItem[];
}

export interface StudioCraftIO {
  name: string;
  qty?: number;
  price_ex?: number;
  prob?: number;
  value_ex?: number;
  icon?: string | null;
}

export interface StudioCraftRoute {
  id: string;
  name: string;
  category: string;
  risk_level: string;
  verification_tier?: "deterministic" | "empirical" | "estimate";
  verdict?: "PROFITABLE" | "BREAK-EVEN" | "LOSS — BUY INSTEAD";
  break_even_ex?: number;
  break_even_div?: number;
  expected_attempts?: number | null;
  total_investment_ex?: number;
  data_source?: string;
  liquidity_tier?: "High" | "Medium" | "Thin" | string;
  min_volume_ex?: number;
  cycle_sec?: number;
  crafts_per_hour?: number;
  div_per_hour?: number;
  max_buy_ex?: number;
  min_sell_ex?: number;
  batch_runs?: number;
  batch_cost_div?: number;
  batch_net_profit_div?: number;
  batch_minutes?: number;
  zero_hit_risk_pct?: number;
  atlas_farm_link?: { strategy_id: string; label: string } | null;
  coach_sample_id?: string | null;
  is_custom?: boolean;
  watched?: boolean;
  total_cost_ex: number;
  total_cost_div: number;
  expected_value_ex: number;
  net_profit_ex: number;
  net_profit_div: number;
  roi_pct: number;
  inputs: StudioCraftIO[];
  outcomes: StudioCraftIO[];
  steps?: string[];
  math_note?: string;
  warnings?: string[];
}

export interface CraftWatchAlert {
  id: string;
  name: string;
  roi_pct: number;
  net_profit_ex: number;
  div_per_hour: number;
  min_roi_pct: number;
}

export interface StudioCraftsResponse {
  items: StudioCraftRoute[];
  alerts?: CraftWatchAlert[];
  watchlist?: Record<string, number>;
}

export interface CustomCraftRecipeInput {
  name: string;
  category: string;
  inputs: Array<{ name: string; qty: number; price_ex: number }>;
  outcomes: Array<{ name: string; prob: number; value_ex: number }>;
  cycle_sec?: number;
  notes?: string;
}

export interface StudioKeyDrop {
  name: string;
  price_ex: number;
  icon?: string | null;
}

export interface StudioAtlasBreakdownItem {
  name: string;
  qty_per_run: number;
  unit_ex: number;
  total_ex: number;
  icon?: string | null;
  note?: string;
}

export interface StudioMetaShift {
  item: string;
  strategy_id: string;
  change_pct: number;
  current_ex: number;
  note: string;
}

export interface StudioAtlasLivePace {
  available: boolean;
  live_maps_per_hour: number;
  maps_completed: number;
  deaths: number;
  character_name: string;
}

export interface StudioAtlasStrategy {
  id: string;
  name: string;
  focus: string;
  icon?: string | null;
  cost_per_map_ex: number;
  gross_per_map_ex: number;
  net_per_map_ex: number;
  div_per_hour: number;
  roi_pct: number;
  difficulty: string;
  variance_level?: "Low" | "Medium" | "High" | string;
  unit_label?: "map" | "run";
  runs_per_hour?: number;
  recommended_bankroll_div?: number;
  break_even_runs?: number;
  profit_in_10_runs_pct?: number;
  jackpot_share_pct?: number;
  budget_fit?: string;
  build_fit?: string;
  build_fit_reason?: string;
  atlas_tree_order?: string[];
  avoid_waystone_mods?: string[];
  craft_synergy?: { target_tab: "crafts" | "coach"; label: string; detail: string };
  cost_breakdown?: StudioAtlasBreakdownItem[];
  drop_breakdown?: StudioAtlasBreakdownItem[];
  key_drops: StudioKeyDrop[];
  tips: string[];
  sample_note?: string;
  data_source?: string;
}

export interface StudioAtlasResponse {
  league: string;
  maps_per_hour: number;
  tablet_tier: "alch_go" | "mid" | "juiced";
  completion_rate_pct?: number;
  starting_budget_div?: number;
  live_pace?: StudioAtlasLivePace;
  meta_shifts?: StudioMetaShift[];
  rates: StudioRates;
  methodology?: string;
  strategies: StudioAtlasStrategy[];
}

export interface HybridAtlasResponse {
  mechanics: string[];
  mechanic_labels: string[];
  tower_overlaps: number;
  overlap_mult: number;
  maps_per_hour: number;
  completion_rate_pct: number;
  tablet_price_source: string;
  cost_per_map_ex: number;
  gross_per_map_ex: number;
  net_per_map_ex: number;
  div_per_hour: number;
  roi_pct: number;
  cost_breakdown: StudioAtlasBreakdownItem[];
  drop_breakdown: StudioAtlasBreakdownItem[];
  atlas_tree_order: string[];
  avoid_waystone_mods: string[];
  summary_note: string;
}

export interface AtlasSessionSummary {
  active: boolean;
  strategy_id: string;
  strategy_name: string;
  started_at: number;
  elapsed_min: number;
  maps_run: number;
  deaths_in_session: number;
  actual_maps_per_hour: number;
  gross_logged_ex: number;
  extra_costs_ex: number;
  net_logged_ex: number;
  actual_div: number;
  actual_div_per_hour: number;
  expected_div_per_hour: number;
  variance_vs_expected_pct: number;
  drops: Array<{ ts: number; name: string; qty: number; unit_ex: number; total_ex: number }>;
  quick_drop_presets: Array<{ name: string; qty: number; unit_ex: number }>;
}

export interface CraftVsBuyMaterial {
  name: string;
  qty: number;
  unit_ex: number;
  total_ex: number;
  icon?: string | null;
}

export interface CraftVsBuyResponse {
  slot: string;
  budget_tier: string;
  craft_cost_ex: number;
  craft_cost_div: number;
  estimated_buy_div: number;
  estimated_buy_ex: number;
  savings_div: number;
  verdict: "CRAFT" | "BUY" | "CLOSE";
  socket_upgrade?: {
    kind: "Rune" | "Catalyst";
    name: string;
    icon?: string | null;
    price_ex: number;
  };
  materials: CraftVsBuyMaterial[];
  steps: string[];
  target_mods: string[];
}

export interface CraftCoachSample {
  id: string;
  label: string;
  archetype: string;
  item_text: string;
}

export interface CraftCoachCurrency {
  name: string;
  qty: number;
  unit_ex: number;
  total_ex: number;
  icon?: string | null;
}

export interface CraftCoachModSlot {
  slot_num: number;
  status: "keeper" | "useful" | "dead" | "open";
  current_mod: string | null;
  tier_label: string | null;
  ilvl_req: number | null;
  fractured: boolean;
  whittling_target: boolean;
  target_hint: string;
}

export interface CraftCoachStep {
  step_num: number;
  phase: string;
  action_title: string;
  currencies: CraftCoachCurrency[];
  instruction: string;
  stop_rule: string;
}

export interface CraftCoachTargetAffix {
  stat: string;
  why: string;
  min_ilvl: number;
  essence_hint: string;
}

export interface CraftPoolOdds {
  open_prefix_hit_pct: number;
  open_suffix_hit_pct: number;
  expected_prefix_attempts: number | null;
  expected_suffix_attempts: number | null;
  expected_ev_cost_ex: number;
  expected_ev_cost_div: number;
  top_possible_prefixes: Array<{ line: string; tier_ilvl: number; prob_pct: number; matches_target: boolean }>;
  top_possible_suffixes: Array<{ line: string; tier_ilvl: number; prob_pct: number; matches_target: boolean }>;
  ilvl_breakpoints: {
    item_level: number;
    max_possible_ilvl: number;
    locked_t1_mods: Array<{ stat: string; required_ilvl: number; deficit: number }>;
    unlocked_t1_count: number;
    note: string;
  };
  prefix_pool_count: number;
  suffix_pool_count: number;
}

export interface CraftAdvancedOptions {
  fracture_ev: {
    available: boolean;
    reason?: string;
    keeper_count?: number;
    total_mods?: number;
    hit_chance_pct?: number;
    orb_cost_ex?: number;
    orb_cost_div?: number;
    expected_cost_div?: number;
    target_mods?: string[];
    verdict?: string;
  };
  annul_options: Array<{
    name: string;
    cost_ex: number;
    cost_div: number;
    save_chance_pct: number;
    cheaper_than_whittling: boolean;
    note: string;
  }>;
  whittling_cost_ex: number;
}

export interface CraftStepDiff {
  added_mods: Array<{ text: string; mod_type: string; quality: string }>;
  removed_mods: Array<{ text: string; mod_type: string; quality: string }>;
  unchanged_count: number;
  keeper_delta: number;
  dead_delta: number;
  corrupted_now: boolean;
  decision: string;
  summary: string;
}

export interface CraftFundingBridge {
  craft_cost_div: number;
  fastest_strategy: { id: string; name: string; div_per_hour: number; minutes_needed: number };
  self_farm_strategy?: { id: string; name: string; material_name: string; reason: string } | null;
}

export interface CraftSimulateResponse {
  ok: boolean;
  action: string;
  action_cost_ex: number;
  action_cost_div: number;
  outcome_summary: string;
  hit_keeper: boolean;
  new_item_text: string;
  monte_carlo: {
    trials: number;
    keeper_hit_pct: number;
    avg_attempts_to_hit: number | null;
    avg_cost_ex: number;
    avg_cost_div: number;
    brick_pct: number;
    sample_outcomes: string[];
  };
  diff: CraftStepDiff;
}

export interface CraftRecombineResponse {
  compatible: boolean;
  slot: string;
  left_keepers: string[];
  right_keepers: string[];
  combined_targets: Array<{ source: string; text: string; mod_type: string; tier_label: string; ilvl_req: number }>;
  success_chance_pct: number;
  expected_attempts: number | null;
  verdict: string;
  reason: string;
  tips: string[];
}

export interface ActiveLiveBuildResponse {
  available: boolean;
  label: string;
  source: string;
  build_input: string;
  local_builds: Array<{ name: string; path: string }>;
}

export interface QuickPriceCheckMatch {
  kind: "material" | "unique" | "rare_item" | "unknown";
  name: string;
  base_type: string;
  category: string;
  price_ex: number;
  price_div: number;
  listing_count: number | null;
  change_pct: number;
  icon: string | null;
  corrupted?: boolean;
  can_open_coach?: boolean;
  slot?: string;
  rarity?: string;
  note?: string;
}

export interface QuickPriceCheckResponse extends QuickPriceCheckMatch {
  found: boolean;
  matches: QuickPriceCheckMatch[];
}

export type CraftGoal = "quick_upgrade" | "endgame_bis" | "profit_flip";

export interface CraftTooltipLine {
  side: "Prefix" | "Suffix";
  text: string;
  badge: "KEEP" | "OK" | "REMOVE THIS" | "OPEN";
  tone: "emerald" | "sky" | "coral" | "open";
  tier_label?: string | null;
  ilvl_req?: number | null;
  fractured?: boolean;
  whittling_arrow?: boolean;
  is_open?: boolean;
  target_hint?: string;
  hit_pct?: number;
  hint?: string;
}

export interface CraftGuidedPayload {
  stage_progress: Array<{ key: string; label: string; status: "done" | "current" | "upcoming" }>;
  next_move: {
    headline: string;
    phase: string;
    why: string;
    stop_if: string;
    currencies: CraftCoachCurrency[];
    primary_action: string | null;
    mechanic_tips: string[];
  };
  craft_vs_buy: {
    craft_cost_div: number;
    est_buy_div: number;
    savings_div: number;
    recommendation: "BUY" | "USE_AS_IS" | "CRAFT";
    headline: string;
  };
  tooltip_lines: CraftTooltipLine[];
}

export type CraftCoachMode = "character_leveling" | "endgame_trading";

export interface CraftCharacterModeView {
  character_name: string;
  active_build_label: string;
  character_level: number;
  context_mode: string;
  item_req_level: number;
  usable_now: boolean;
  level_gap: number;
  ilvl: number;
  locked_t1_count: number;
  locked_t1_note: string;
  safe_currencies: string[];
  recommended_budget_cap_ex: number;
  priority_stats: string[];
  summary: string;
}

export interface CraftEndgameTradingModeView {
  league: string;
  ilvl: number;
  ilvl_endgame_ready: boolean;
  craft_cost_ex: number;
  craft_cost_div: number;
  ev_cost_ex: number;
  ev_cost_div: number;
  finished_value_ex: number;
  finished_value_div: number;
  net_margin_ex: number;
  net_margin_div: number;
  roi_pct: number;
  keeper_prefix_hit_pct: number;
  keeper_suffix_hit_pct: number;
  any_tier_prefix_hit_pct: number;
  any_tier_suffix_hit_pct: number;
  fracture_verdict: string;
  similar_trade_url?: string | null;
  funding_minutes?: number | null;
  trade_verdict: "PROFITABLE_CRAFT" | "CRAFT_FOR_USE" | "BUY_ON_TRADE" | string;
}

export interface ItemCraftCoachResponse {
  parsed: {
    item_class: string;
    slot: string;
    rarity: string;
    name: string;
    base_type: string;
    item_level: number;
    quality: number;
    sockets: number;
    corrupted: boolean;
    prefix_count: number;
    suffix_count: number;
    open_prefixes: number;
    open_suffixes: number;
  };
  archetype: string;
  budget_tier: string;
  craft_goal?: CraftGoal;
  guided?: CraftGuidedPayload;
  verdict: string;
  verdict_tone: "emerald" | "sky" | "amber" | "coral";
  summary_reason: string;
  estimated_craft_cost_ex: number;
  estimated_craft_cost_div: number;
  estimated_finished_value_ex: number;
  estimated_finished_value_div: number;
  profitable_to_craft: boolean;
  prefix_slots: CraftCoachModSlot[];
  suffix_slots: CraftCoachModSlot[];
  steps: CraftCoachStep[];
  warnings: string[];
  target_upgrade: {
    recommended_base: string;
    target_prefixes: CraftCoachTargetAffix[];
    target_suffixes: CraftCoachTargetAffix[];
    missing_key_stats: string[];
    finisher: { kind: string; title: string; detail: string };
    build_target?: {
      base_name?: string;
      trade_url?: string;
      prefixes?: Array<{ lines?: string[] }>;
      suffixes?: Array<{ lines?: string[] }>;
      delta?: { dps_pct?: number; ehp_pct?: number };
    } | null;
  };
  pool_odds?: CraftPoolOdds;
  advanced_options?: CraftAdvancedOptions;
  step_diff?: CraftStepDiff | null;
  similar_trade_url?: string | null;
  build_personalization?: {
    active_build_label?: string;
    priority_stats?: string[];
    notes?: string;
  } | null;
  funding_bridge?: CraftFundingBridge | null;
  pob_delta?: {
    dps_pct?: number;
    ehp_pct?: number;
    es_delta?: number;
    req_met?: boolean;
  } | null;
  data_source: string;
  coach_mode?: CraftCoachMode;
  character_mode?: CraftCharacterModeView;
  endgame_trading_mode?: CraftEndgameTradingModeView;
}

export interface LiveCharacterInfo {
  name: string;
  class_name: string;
  level: number;
  last_seen_ts: number;
}

export interface LocalPobBuildInfo {
  name: string;
  path: string;
  mtime: number;
}

export interface LiveStatusResponse {
  client_txt_found: boolean;
  client_txt_path: string;
  game_running: boolean;
  account_name: string;
  character_name: string;
  class_name: string;
  level: number;
  deaths: number;
  zone_name: string;
  area_code: string;
  area_level: number;
  act_label: string;
  context_mode: "town_hideout" | "leveling" | "endgame_map" | "trial" | string;
  recommended_tab: "coach" | "eval" | string;
  zone_elapsed_sec: number;
  live_maps_per_hour: number;
  maps_completed: number;
  seen_characters: LiveCharacterInfo[];
  pinned_character: string;
  character_source?: string;
  character_uncertain?: boolean;
  switch_hint?: string;
  has_active_build: boolean;
  active_build_source: string;
  active_build_label: string;
  local_pob_builds: LocalPobBuildInfo[];
  character_pob_linked?: boolean;
  character_pob_path?: string;
  character_pob_name?: string;
  character_pob_mtime?: number;
  character_build_revision?: string;
  character_pob_hint?: string;
  character_pob_map?: Record<string, string>;
  equipped_overrides: string[];
  next_passives: Array<{
    node_id: number;
    name: string;
    kind: string;
    stage: string;
    stats: string[];
  }>;
  upcoming_trial: {
    trial: number;
    points: number;
    node_id: number;
    name: string;
    stage: string;
  } | null;
  plan_main_skill: string;
  plan_ascendancy: string;
}


export interface OverlaySlotItem {
  slot: string;
  name: string;
  base_type: string;
  rarity: string;
  item_level: number;
  quality: number;
  socket_count: number;
  socketed_runes: string[];
  implicits: string[];
  explicits: string[];
  corrupted: boolean;
  raw_text: string;
  is_override: boolean;
  icon: string | null;
  score: number;
  band: "low" | "mid" | "high";
  is_bis: boolean;
  keeper_count: number;
  dead_mod_count: number;
  upgrade_hint: string;
}

export interface OverlayLootTrayItem {
  id: string;
  slot: string;
  name: string;
  base_type?: string;
  rarity: string;
  icon?: string | null;
  item_text: string;
  dps_pct?: number | null;
  ehp_pct?: number | null;
  price_div?: number | null;
  craft_verdict?: string | null;
  ts?: number;
}

export interface OverlayCurrencyChip {
  name: string;
  short: string;
  price_ex: number;
  price_div: number;
  icon?: string | null;
}

export interface OverlayInventoryResponse {
  inventory_source?: "live" | "build";
  pob_matches_live?: boolean;
  build_mismatch?: {
    is_mismatch: boolean;
    live_level: number;
    live_class: string;
    build_level: number;
    build_class: string;
    reason: string;
  };
  synced_slot_count?: number;
  reference_targets?: Record<string, { name: string; base_type: string; rarity: string; item_level: number }>;
  character: {
    name: string;
    class_name: string;
    ascendancy: string;
    level: number;
    zone_name: string;
    act_label: string;
    context_mode: string;
    build_label: string;
    has_weapon_swap: boolean;
  };
  slots: Record<string, OverlaySlotItem | null>;
  weakest_slots: Array<{
    slot: string;
    name: string;
    score: number;
    band: "low" | "mid" | "high";
    upgrade_hint: string;
  }>;
  loot_tray: OverlayLootTrayItem[];
  currency_strip: OverlayCurrencyChip[];
  override_slots: string[];
}
