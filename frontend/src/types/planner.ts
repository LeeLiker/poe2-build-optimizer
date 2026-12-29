export type AppMode = "optimize" | "planner" | "economy";

export type DefensePref = "auto" | "es_ci" | "life_evasion" | "life_armour";

export type PlaystylePref = "auto" | "hit_crit" | "dot_ailment" | "mana_stack";

export type ProgressionStage = "lv25" | "lv50" | "lv75" | "lv95";

export interface PlannerSkillSummary {
  name: string;
  icon: string | null;
  color: number;
  gem_type: string;
  tags: string[];
  weapon_requirements: string[];
  spirit_cost: number;
  is_spirit: boolean;
  description: string;
}

export interface SkillCatalogItem extends PlannerSkillSummary {
  base_type_name: string;
  game_id: string;
  variant_id: string;
  granted_effect_id: string;
  tag_string: string;
  req_str: number;
  req_dex: number;
  req_int: number;
  tier: number;
  natural_max_level: number;
  skill_types: string[];
  base_crit: number;
  is_support: boolean;
}

export interface PlannerSkillsResponse {
  total: number;
  items: SkillCatalogItem[];
}

export interface PlannerDNA {
  delivery: string;
  damage_types: string[];
  mechanics: string[];
  dominant_attribute: string;
  defense_archetype: string;
  stat_weights: Record<string, number>;
  playstyle?: PlaystylePref;
}

export interface PlannerWeaponCompat {
  compatible_weapons: string[];
  weapon_swap_needed: boolean;
  warning: string | null;
}

export interface PlannerSpiritItem {
  name: string;
  cost: number;
  icon: string | null;
}

export interface PlannerSpiritBudget {
  base_spirit: number;
  total_reserved: number;
  deficit: number;
  items: PlannerSpiritItem[];
  warning: string | null;
}

export interface PlannerMissingLink {
  role: string;
  skill_name: string;
  icon: string | null;
  reason: string;
}

export interface PlannerAscendancyRec {
  class_name: string;
  ascendancy: string;
  score: number;
  reasons: string[];
  key_notables: string[];
}

export interface PlannerKeystoneRec {
  node_id: number;
  name: string;
  stats: string[];
  fit_score: number;
  pros: string[];
  requirement: string | null;
}

export interface PlannerClassInfo {
  class_name: string;
  ascendancies: string[];
}

export interface KitAnalysisResponse {
  main_skill: PlannerSkillSummary;
  secondary_skills: PlannerSkillSummary[];
  dna: PlannerDNA;
  weapon_compatibility: PlannerWeaponCompat;
  spirit_budget: PlannerSpiritBudget;
  attribute_reqs: { str: number; dex: number; int: number };
  missing_links: PlannerMissingLink[];
  recommended_ascendancies: PlannerAscendancyRec[];
  recommended_keystones: PlannerKeystoneRec[];
  all_classes?: PlannerClassInfo[];
}

export interface PlannerSupportGem {
  name: string;
  icon: string | null;
  color: number;
  description: string;
  gem_family: string[];
  synergy_score: number;
  dps_pct: number | null;
  pob_verified: boolean;
  game_id: string;
  variant_id: string;
  granted_effect_id: string;
}

export interface PlannerRouteStage {
  main_nodes: number[];
  ascendancy_nodes: number[];
  all_nodes: number[];
  main_points: number;
  ascendancy_points: number;
}

export interface PlannerMilestone {
  node_id: number;
  name: string;
  kind: string;
  stage: ProgressionStage;
  stats: string[];
  score: number;
}

export interface StageBalance {
  offense_notables: number;
  defense_notables: number;
  utility_notables: number;
  offense_pct: number;
  defense_pct: number;
}

export interface PlannerAscendancyStep {
  trial: number;
  points: number;
  node_id: number;
  name: string;
  stats: string[];
  stage: ProgressionStage;
}

export interface PlannerRoute {
  class_name: string;
  ascendancy: string;
  class_start: number;
  target_level: number;
  main_points_used: number;
  ascendancy_points_used: number;
  allocated_nodes: number[];
  ascendancy_nodes: number[];
  ascendancy_order?: PlannerAscendancyStep[];
  stages: Record<ProgressionStage, PlannerRouteStage>;
  stage_balance?: Record<ProgressionStage, StageBalance>;
  heatmap: Record<string, number>;
  milestones: PlannerMilestone[];
  pinned_nodes: number[];
  excluded_nodes: number[];
  attribute_overrides: { str: number[]; dex: number[]; int: number[] };
}

export interface PlannerSlotBlueprint {
  slot: string;
  priority_stats: string[];
  trade_url: string;
  matched_filter_count?: number;
  recommended_base?: string;
  icon?: string | null;
  sockets?: number;
  recommended_rune?: { name: string; icon?: string | null; stat?: string } | null;
}

export interface PlannerUniqueRec {
  name: string;
  base_type?: string;
  category?: string;
  icon?: string | null;
  price_div?: number | null;
  price_ex?: number | null;
  score: number;
  implicits?: string[];
  explicits?: string[];
}

export interface PlannerAnointRec {
  node_id: number;
  name: string;
  stats: string[];
  recipe: string[];
  emotion_icons?: Array<string | null>;
  score: number;
}

export interface PlannerRuneRec {
  name: string;
  slot: string;
  stats: string[];
  score: number;
  icon?: string | null;
}

export interface PlannerGearBlueprint {
  slots: PlannerSlotBlueprint[];
  synergistic_uniques: PlannerUniqueRec[];
  recommended_anoints: PlannerAnointRec[];
  recommended_runes: PlannerRuneRec[];
}

export interface PlannerSecondarySupport {
  name: string;
  icon: string | null;
  description: string;
}

export interface PlannerSecondaryLink {
  skill_name: string;
  icon: string | null;
  spirit_cost: number;
  supports: PlannerSecondarySupport[];
}

export interface PlannerOptimizationSummary {
  rounds: number;
  swaps_applied: number;
  initial_dps: number;
  final_dps: number;
  dps_gain_pct: number;
  initial_ehp?: number;
  final_ehp?: number;
  ehp_gain_pct?: number;
  pob_optimized: boolean;
}

export interface PlannerPlanResponse {
  kit_analysis: KitAnalysisResponse;
  route: PlannerRoute;
  supports: PlannerSupportGem[];
  gear_blueprint: PlannerGearBlueprint;
  pob_baseline: { dps?: number; ehp?: number; es?: number; life?: number } | null;
  optimization_summary?: PlannerOptimizationSummary | null;
  export_code: string;
  secondary_links?: PlannerSecondaryLink[];
}

export interface PlannerPlanRequest {
  main_skill: string;
  secondary_skills?: string[];
  class_name?: string | null;
  ascendancy?: string | null;
  target_level?: number;
  defense_pref?: DefensePref;
  playstyle?: PlaystylePref;
  pinned_nodes?: number[];
  excluded_nodes?: number[];
  use_pob_engine?: boolean;
}
