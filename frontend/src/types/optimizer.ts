export type OptimizerMode = "balanced" | "dps" | "defense";

export type InspectorTab = "quick" | "tree" | "gear" | "components";

export interface SpriteRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface TreeBackgroundRef {
  image: string;
  x: number;
  y: number;
  width: number;
  height: number;
  bg?: { width: number; height: number };
  active?: { width: number; height: number };
}

export interface TreeAscendancyInfo {
  name: string;
  id: string;
  background: TreeBackgroundRef | null;
}

export interface TreeClassInfo {
  name: string;
  integer_id: number;
  start_node_id: number | null;
  background: TreeBackgroundRef | null;
  ascendancies: TreeAscendancyInfo[];
}

export type TreeNodeKind = "keystone" | "notable" | "socket" | "class_start" | "asc_start" | "small";

export interface TreeVisualNode {
  id: number;
  name: string;
  x: number;
  y: number;
  g: string;
  o: number;
  kind: TreeNodeKind;
  icon: string;
  overlay: Record<string, string> | null;
  asc: string | null;
  stats: string[];
}

export type TreeVisualEdge = [number, number, number, string | null];

export interface TreeVisualData {
  version: string;
  bounds: { min_x: number; max_x: number; min_y: number; max_y: number };
  orbit_radii: number[];
  node_overlay: Record<string, { alloc?: string; path?: string; unalloc?: string }>;
  sprite_coords: Record<string, Record<string, SpriteRect>>;
  classes: TreeClassInfo[];
  groups: Record<string, [number, number]>;
  nodes: TreeVisualNode[];
  edges: TreeVisualEdge[];
}

export interface SkillGemDetail {
  name: string;
  icon?: string | null;
  color?: number;
}

export interface TopCurrencyEntry {
  name: string;
  price_ex: number;
  price_div: number;
  volume_ex?: number;
  icon?: string | null;
}

export interface EquippedItem {
  slot: string;
  name: string;
  base_type: string;
  rarity: string;
  corrupted?: boolean;
  anoint?: string | null;
  sockets?: number;
  socket_count?: number;
  socketed_runes?: string[];
  rune_details?: Array<{ name: string; icon?: string | null }>;
  implicits?: string[];
  explicits?: string[];
  icon?: string | null;
}

export interface BuildGap {
  id?: string;
  category: string;
  title?: string;
  label?: string;
  severity: "critical" | "high" | "medium" | "low" | string;
  current?: string | number;
  target?: string | number;
  reason?: string;
  detail?: string;
  message?: string;
  target_stat?: string;
}

export interface BuildProfile {
  archetype: string;
  mode: OptimizerMode;
  damage_focus?: string[];
  defense_focus?: string[];
  gaps: BuildGap[];
  has_ci?: boolean;
  keystones?: string[];
  weights?: Record<string, number>;
}

export interface PoBDeltaFields {
  dps_pct?: number;
  ehp_pct?: number;
  dps_delta?: number;
  ehp_delta?: number;
  es_delta?: number;
  pob_verified?: boolean;
}

export interface PoBBaseline {
  engine: string;
  dps: number;
  ehp: number;
  es: number;
  life: number;
  fire_res?: number;
  cold_res?: number;
  lightning_res?: number;
  chaos_res?: number;
  max_hit_phys?: number;
  max_hit_ele?: number;
  eval_ms?: number;
}

export interface PassiveAddition extends PoBDeltaFields {
  node_id: number;
  name: string;
  kind: string;
  stats: string[];
  points_needed: number;
  hops?: number;
  path_node_ids: number[];
  score: number;
  score_per_point: number;
  offense_gain?: number;
  defense_gain?: number;
  reasons: string[];
}

export interface PassiveRemoval extends PoBDeltaFields {
  node_id: number;
  name: string;
  kind: string;
  stats: string[];
  score: number;
  reasons: string[];
}

export interface PassiveSwap extends PoBDeltaFields {
  add_node_id: number;
  add_name: string;
  drop_nodes: Array<{
    node_id: number;
    name: string;
    score: number;
  }>;
  points: number;
  net_score_gain: number;
}

export interface AnointRecommendation extends PoBDeltaFields {
  node_id: number;
  name: string;
  stats: string[];
  recipe: string[];
  emotion_names?: string[];
  emotion_icons?: Array<string | null>;
  price_ex: number | null;
  price_div: number | null;
  score: number;
  score_delta?: number;
  value_per_ex?: number | null;
  value_per_div?: number | null;
  reasons: string[];
  replaces?: string | null;
}

export interface ComponentRecommendation extends PoBDeltaFields {
  slot: string;
  item_name: string;
  component_type: string;
  suggested_component: string;
  icon?: string | null;
  replaces: string | null;
  stats: string[];
  price_ex: number | null;
  price_div: number | null;
  score_delta: number;
  value_per_ex: number | null;
  reasons: string[];
  is_empty_socket: boolean;
}

export interface CatalystRecommendation {
  slot: string;
  item_name: string;
  catalyst: string;
  icon?: string | null;
  focus: string;
  price_ex: number | null;
  price_div: number | null;
  score: number;
  reasons: string[];
}

export interface UniqueUpgrade extends PoBDeltaFields {
  slot: string;
  current_item: string;
  current_icon?: string | null;
  current_score: number;
  suggested_unique: string;
  base_type: string;
  icon?: string | null;
  price_ex: number | null;
  price_div: number | null;
  listing_count: number | null;
  score: number;
  score_delta: number;
  value_per_div: number | null;
  stats: string[];
  reasons: string[];
}

export interface RareTarget {
  slot: string;
  current_item: string;
  current_rarity: string;
  current_score: number;
  priority_mods: string[];
  reason: string;
}

export interface EconomyStatus {
  loaded: boolean;
  league: string;
  fetched_at: number | null;
  rates: Record<string, number>;
  currency_count: number;
  unique_count: number;
  currency_icons?: Record<string, string>;
  top_currencies?: TopCurrencyEntry[];
}

export interface AnalyzeResponse {
  build: {
    class_name: string;
    ascendancy: string;
    level: number;
    tree_version: string;
    main_skill: string;
    main_skill_icon?: string | null;
    main_supports: string[];
    main_supports_detail?: SkillGemDetail[];
    player_stats: Record<string, number | string>;
    equipped_items: Record<string, EquippedItem>;
    allocated_count: number;
    allocated_nodes: number[];
  };
  economy: {
    loaded: boolean;
    league: string;
    ex_per_div: number;
    fetched_at: number | null;
    currency_icons?: Record<string, string>;
  };
  pob_baseline?: PoBBaseline | null;
  accessories?: AccessoryAuditResponse | null;
  profile: BuildProfile;
  passive_additions: PassiveAddition[];
  passive_removals: PassiveRemoval[];
  passive_swaps: PassiveSwap[];
  anoint_recommendations: AnointRecommendation[];
  component_recommendations: ComponentRecommendation[];
  catalyst_recommendations: CatalystRecommendation[];
  item_recommendations: {
    slot_scores: Record<string, number>;
    unique_upgrades: UniqueUpgrade[];
    rare_targets: RareTarget[];
  };
  tree_graph: {
    nodes: Array<{ id: number; name: string; x: number; y: number; kind: string; status: string; stats: string[] }>;
    edges: Array<[number, number]>;
  };
}

export interface JewelAuditItem {
  node_id: number;
  slot: string;
  name: string;
  base_type: string;
  rarity: string;
  implicits: string[];
  explicits: string[];
  corrupted: boolean;
  radius: number;
  affected_notables: string[];
  dps_pct: number | null;
  ehp_pct: number | null;
  pob_verified: boolean;
}

export interface FlaskAuditItem {
  slot: string;
  equipped: boolean;
  name: string;
  base_type: string;
  rarity: string;
  quality: number;
  mods: string[];
  status: "good" | "warn" | "missing";
  issues: string[];
}

export interface CharmAuditItem {
  slot: string;
  equipped: boolean;
  name: string;
  base_type: string;
  rarity: string;
  protections: string[];
  status: "good" | "warn" | "missing";
  issues: string[];
}

export interface AccessoryAuditResponse {
  jewels: JewelAuditItem[];
  empty_sockets: Array<{ node_id: number; name: string }>;
  flasks: FlaskAuditItem[];
  charms: CharmAuditItem[];
  summary: {
    total_jewels: number;
    empty_socket_count: number;
    covered_charm_protections: string[];
    missing_charm_protections: string[];
    warnings: string[];
  };
}

export interface HoveredTreeNode {
  node: TreeVisualNode;
  screenX: number;
  screenY: number;
  status: "allocated" | "recommended_add" | "recommended_drop" | "recommended_path" | "unallocated";
}

export interface StatWeightEntry {
  key: string;
  label: string;
  line: string;
  dps_pct: number;
  ehp_pct: number;
  es_delta: number;
}

export interface AuditedModLine {
  line: string;
  affix_type: string;
  dps_pct: number;
  ehp_pct: number;
  es_delta: number;
  is_dead: boolean;
  crafted?: boolean;
}

export interface SlotAudit {
  slot: string;
  name: string;
  base_type: string;
  rarity: string;
  corrupted: boolean;
  raw: string;
  prefixes: number;
  suffixes: number;
  open_prefixes: number;
  open_suffixes: number;
  open_affixes?: number;
  total_explicits?: number;
  dead_mod_count: number;
  total_dps_pct: number;
  total_ehp_pct: number;
  is_chase_unique: boolean;
  upgrade_opportunity: number;
  mods: AuditedModLine[];
}

export interface RankedGearSlot {
  slot: string;
  name: string;
  rarity: string;
  dead_mod_count: number;
  open_affixes: number;
  total_dps_pct: number;
  total_ehp_pct: number;
  is_chase_unique: boolean;
  upgrade_opportunity: number;
}

export interface GearAuditResponse {
  baseline: PoBBaseline;
  stat_weights: Record<string, StatWeightEntry>;
  slot_audits: Record<string, SlotAudit>;
  ranked_slots: RankedGearSlot[];
  eval_ms: number;
}

export interface ItemFullDelta {
  dps_delta: number;
  dps_pct: number;
  ehp_delta: number;
  ehp_pct: number;
  es_delta: number;
  life_delta: number;
  fire_res_delta: number;
  cold_res_delta: number;
  lightning_res_delta: number;
  chaos_res_delta: number;
  new_fire_res: number;
  new_cold_res: number;
  new_lightning_res: number;
  new_chaos_res: number;
  req_met: boolean;
  req_shortfall: string[];
}

export interface SynthesizedAffix {
  id: string;
  group: string;
  type: string;
  affix: string;
  level: number;
  templates: string[];
  lines: string[];
  score: number;
}

export interface SynthesizedTarget {
  tier: "budget" | "endgame" | "bis";
  label: string;
  base_name: string;
  base_type: string | null;
  prefixes: SynthesizedAffix[];
  suffixes: SynthesizedAffix[];
  raw_item: string;
  trade_url: string;
  trade_matched_stats: Array<{ id: string; line: string; weight: number }>;
  delta: ItemFullDelta | null;
  warnings: string[];
}

export interface GearSynthesizeResponse {
  slot: string;
  current: SlotAudit;
  baseline: PoBBaseline;
  stat_weights: Record<string, StatWeightEntry>;
  targets: SynthesizedTarget[];
}

export interface GearCompareResponse {
  slot: string;
  normalized_item: string;
  baseline: PoBBaseline;
  delta: ItemFullDelta;
  warnings: string[];
  eval_ms: number;
}

export interface BuildDiffMeta {
  class_name: string;
  ascendancy: string;
  level: number;
  main_skill: string;
  allocated_count: number;
}

export interface StatDiffEntry {
  a: number;
  b: number;
  delta: number;
  pct: number;
}

export interface DiffNodeSummary {
  id: number;
  name: string;
  kind: "keystone" | "notable" | "small" | string;
  stats: string[];
}

export interface GearDiffItemSummary {
  name: string;
  base_type: string;
  rarity: string;
}

export interface GearDiffEntry {
  slot: string;
  status: "unchanged" | "changed" | "added" | "removed" | string;
  item_a: GearDiffItemSummary | null;
  item_b: GearDiffItemSummary | null;
  added_mods?: string[];
  removed_mods?: string[];
}

export interface SkillDiffSummary {
  main_skill_a: string;
  main_skill_b: string;
  main_skill_changed: boolean;
  supports_a: string[];
  supports_b: string[];
  supports_added: string[];
  supports_removed: string[];
  supports_shared: string[];
}

export interface BuildDiffResponse {
  build_a_meta: BuildDiffMeta;
  build_b_meta: BuildDiffMeta;
  stats_diff: Record<string, StatDiffEntry>;
  tree_diff: {
    shared_nodes: number[];
    only_a_nodes: number[];
    only_b_nodes: number[];
    only_a_notables: DiffNodeSummary[];
    only_b_notables: DiffNodeSummary[];
  };
  gear_diff: GearDiffEntry[];
  skill_diff: SkillDiffSummary;
  pob_verified: boolean;
}

export interface SavedSnapshot {
  id: string;
  label: string;
  created_at: number;
  build_input: string;
  class_name: string;
  ascendancy: string;
  level: number;
  main_skill: string;
  dps: number;
  ehp: number;
  es: number;
}

export interface PatchStatus {
  pob_dir: string;
  pob_version: string;
  upstream_pob_version: string | null;
  pob_update_available: boolean;
  pob_update_exe_available: boolean;
  pob_releases_url: string;
  tree_version: string;
  tree_nodes: number;
  league: string | null;
  detected_active_league: string | null;
  economy_loaded: boolean;
  economy_fetched_at: string | number | null;
  economy_age_minutes: number | null;
  compiled_stale: boolean;
  stale_reason: string;
  last_pob_compile_at: string | null;
  data_revision: number;
  syncing: boolean;
  auto_watch_enabled: boolean;
  last_check_at: string | null;
  last_sync_summary: string;
  last_error: string | null;
}

export interface SystemSyncResponse {
  recompiled: boolean;
  stale_reason: string;
  economy_synced: boolean;
  league_changed: boolean;
  counts: Record<string, number> | null;
  errors: string[];
  status: PatchStatus;
  economy: EconomyStatus;
}

export interface LaunchUpdaterResponse {
  launched: boolean;
  executable?: string;
  message?: string;
  reason?: string;
  releases_url?: string;
}
