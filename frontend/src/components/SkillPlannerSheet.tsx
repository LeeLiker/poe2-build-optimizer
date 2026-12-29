import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Ban,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Compass,
  Loader2,
  Pin,
  Plus,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { fetchPlannerSkills } from "../api/plannerClient";
import { GameIcon } from "./GameIcon";
import type {
  DefensePref,
  KitAnalysisResponse,
  PlaystylePref,
  SkillCatalogItem,
} from "../types/planner";

export interface SkillPlannerSheetProps {
  open: boolean;
  onToggleOpen: () => void;
  mainSkill: string;
  secondarySkills: string[];
  onSelectMainSkill: (name: string) => void;
  onAddSecondarySkill: (name: string) => void;
  onRemoveSecondarySkill: (name: string) => void;
  onClearMainSkill: () => void;
  defensePref: DefensePref;
  onDefensePrefChange: (d: DefensePref) => void;
  playstylePref: PlaystylePref;
  onPlaystylePrefChange: (p: PlaystylePref) => void;
  targetLevel?: number;
  onTargetLevelChange?: (lvl: number) => void;
  selectedClass: string | null;
  selectedAscendancy: string | null;
  onSelectAscendancy: (className: string, ascendancy: string) => void;
  kitAnalysis: KitAnalysisResponse | null;
  pinnedNodes: number[];
  excludedNodes: number[];
  onTogglePinNode: (nodeId: number) => void;
  onToggleExcludeNode: (nodeId: number) => void;
  loading: boolean;
  error: string | null;
  onBuildPlan: () => void;
  onSelectMetaPreset?: (skill: string, className: string, ascendancy: string) => void;
}

const CATEGORIES = ["active", "spell", "attack", "minion", "spirit", "curse"] as const;
const CATEGORY_LABELS: Record<string, string> = {
  active: "All",
  spell: "Spell",
  attack: "Attack",
  minion: "Minion",
  spirit: "Spirit",
  curse: "Curse",
};

const STARTER_PRESETS = ["Flameblast", "Arc", "Lightning Arrow", "Leap Slam"];

const META_PRESETS: Array<{ skill: string; className: string; ascendancy: string; source: string }> = [
  { skill: "Lightning Arrow", className: "Ranger", ascendancy: "Deadeye", source: "poe.ninja" },
  { skill: "Spark", className: "Sorceress", ascendancy: "Stormweaver", source: "Mobalytics" },
  { skill: "Ice Nova", className: "Sorceress", ascendancy: "Stormweaver", source: "poe.ninja" },
  { skill: "Ice Strike", className: "Monk", ascendancy: "Invoker", source: "Mobalytics" },
  { skill: "Rolling Slam", className: "Warrior", ascendancy: "Titan", source: "Mobalytics" },
  { skill: "Flameblast", className: "Sorceress", ascendancy: "Chronomancer", source: "poe.ninja" },
  { skill: "Gas Arrow", className: "Ranger", ascendancy: "Pathfinder", source: "Mobalytics" },
  { skill: "Bonestorm", className: "Witch", ascendancy: "Blood Mage", source: "poe.ninja" },
  { skill: "Cyclone", className: "Duelist", ascendancy: "Master at Arms", source: "Mobalytics" },
  { skill: "Gas Arrow", className: "Shadow", ascendancy: "Assassin", source: "Mobalytics" },
];

const DEFENSE_OPTIONS: { value: DefensePref; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "es_ci", label: "ES/CI" },
  { value: "life_evasion", label: "Life+Eva" },
  { value: "life_armour", label: "Life+Arm" },
];

const PLAYSTYLE_OPTIONS: { value: PlaystylePref; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "hit_crit", label: "Hit/Crit" },
  { value: "dot_ailment", label: "DoT" },
  { value: "mana_stack", label: "Mana" },
];

function attrColor(color: number): string {
  switch (color) {
    case 1:
      return "#f87171";
    case 2:
      return "#34d399";
    case 3:
      return "#38bdf8";
    case 4:
      return "#94a3b8";
    default:
      return "#94a3b8";
  }
}

export function SkillPlannerSheet({
  open,
  onToggleOpen,
  mainSkill,
  secondarySkills,
  onSelectMainSkill,
  onAddSecondarySkill,
  onRemoveSecondarySkill,
  onClearMainSkill,
  defensePref,
  onDefensePrefChange,
  playstylePref,
  onPlaystylePrefChange,
  targetLevel = 95,
  onTargetLevelChange,
  selectedClass: _selectedClass,
  selectedAscendancy,
  onSelectAscendancy,
  kitAnalysis,
  pinnedNodes,
  excludedNodes,
  onTogglePinNode,
  onToggleExcludeNode,
  loading,
  error,
  onBuildPlan,
  onSelectMetaPreset,
}: SkillPlannerSheetProps) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<string>("active");
  const [skills, setSkills] = useState<SkillCatalogItem[]>([]);
  const [fetching, setFetching] = useState(false);
  const [showAllClasses, setShowAllClasses] = useState(false);
  const [showSkillBrowser, setShowSkillBrowser] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => {
      setFetching(true);
      fetchPlannerSkills(query, category, 18)
        .then((res) => setSkills(res.items))
        .catch(() => setSkills([]))
        .finally(() => setFetching(false));
    }, 160);
    return () => clearTimeout(timer);
  }, [query, category]);

  if (!open) {
    if (mainSkill) {
      const ascLabel =
        selectedAscendancy ||
        kitAnalysis?.recommended_ascendancies?.[0]?.ascendancy ||
        "Auto Asc";
      const defLabel = DEFENSE_OPTIONS.find((d) => d.value === defensePref)?.label || "Auto";
      const playLabel = PLAYSTYLE_OPTIONS.find((p) => p.value === playstylePref)?.label || "Auto";
      return (
        <button
          type="button"
          className="planner-setup-summary-pill glass-pill"
          onClick={onToggleOpen}
          aria-label="Edit Skill Planner Setup"
          title="Reopen Skill Planner setup drawer"
        >
          <GameIcon
            src={kitAnalysis?.main_skill?.icon ?? undefined}
            alt={mainSkill}
            size="sm"
            frame="gem-int"
          />
          <div className="planner-summary-text">
            <span className="planner-summary-main">
              {mainSkill} · {ascLabel}
            </span>
            <span className="planner-summary-sub">
              {defLabel} / {playLabel}
            </span>
          </div>
          <span className="planner-summary-edit">Edit Setup</span>
        </button>
      );
    }
    return (
      <button
        className="planner-collapsed-pill"
        onClick={onToggleOpen}
        aria-label="Open Skill Planner"
      >
        <Compass size={18} />
        <span>Skill Planner</span>
        <ChevronRight size={16} />
      </button>
    );
  }

  const spiritBudget = kitAnalysis?.spirit_budget;
  const spiritPct =
    spiritBudget && spiritBudget.base_spirit > 0
      ? Math.min(100, (spiritBudget.total_reserved / spiritBudget.base_spirit) * 100)
      : 0;
  const spiritOver = spiritBudget ? spiritBudget.deficit > 0 : false;

  const allSkillsSelected = new Set<string>();
  if (mainSkill) allSkillsSelected.add(mainSkill);
  secondarySkills.forEach((s) => allSkillsSelected.add(s));

  return (
    <div className="planner-sheet">
      {/* Header */}
      <div className="planner-sheet-header">
        <div>
          <h2 className="planner-sheet-title">
            <Sparkles size={16} /> Skill Planner
          </h2>
          <p className="planner-sheet-subtitle">Skill-First Setup</p>
        </div>
        <button className="planner-collapse-btn" onClick={onToggleOpen} aria-label="Collapse">
          <ChevronLeft size={18} />
        </button>
      </div>

      {/* Scrollable Body */}
      <div className="planner-sheet-scroll">
      {/* Section 1 — Skill Picker */}
      <div className="planner-section">
        <div className="planner-search-row">
          <Search size={14} className="planner-search-icon" />
          <input
            className="planner-search-input"
            type="text"
            placeholder="Search PoE 2 skills..."
            value={query}
            onFocus={() => setShowSkillBrowser(true)}
            onChange={(e) => {
              setQuery(e.target.value);
              setShowSkillBrowser(true);
            }}
          />
          {query && (
            <button className="planner-clear-btn" onClick={() => setQuery("")}>
              <X size={14} />
            </button>
          )}
        </div>

        <div className="planner-category-pills">
          {CATEGORIES.map((cat) => (
            <button
              key={cat}
              className={`planner-cat-pill${category === cat ? " active" : ""}`}
              onClick={() => {
                setCategory(cat);
                setShowSkillBrowser(true);
              }}
            >
              {CATEGORY_LABELS[cat]}
            </button>
          ))}
        </div>

        {mainSkill && !showSkillBrowser && !query.trim() ? (
          <button
            type="button"
            className="planner-expand-classes-btn"
            onClick={() => setShowSkillBrowser(true)}
          >
            <Plus size={13} /> Add Secondary Skill / Change Skill
          </button>
        ) : (
        <div className="planner-browser-list">
          {fetching && (
            <div className="planner-loading-row">
              <Loader2 size={14} className="planner-spin" /> Loading skills...
            </div>
          )}
          {!fetching && skills.length === 0 && (
            <div className="planner-empty-row">No skills found</div>
          )}
          {skills.map((sk) => {
            const isSelected = allSkillsSelected.has(sk.name);
            const isMain = mainSkill === sk.name;
            return (
              <button
                key={sk.name + sk.variant_id}
                className={`planner-skill-row${isSelected ? " selected" : ""}${isMain ? " main-skill" : ""}`}
                onClick={() => {
                  if (!mainSkill) {
                    onSelectMainSkill(sk.name);
                    setShowSkillBrowser(false);
                    setQuery("");
                  } else {
                    onAddSecondarySkill(sk.name);
                  }
                }}
              >
                <GameIcon src={sk.icon ?? undefined} alt={sk.name} size="sm" />
                <span className="planner-skill-name">{sk.name}</span>
                <span
                  className="planner-attr-dot"
                  style={{ background: attrColor(sk.color) }}
                  title={`Color ${sk.color}`}
                />
                <span className="planner-gem-type">{sk.gem_type}</span>
                {sk.spirit_cost > 0 && (
                  <span className="planner-spirit-badge">{sk.spirit_cost}</span>
                )}
              </button>
            );
          })}
        </div>
        )}

        {!mainSkill && (
          <>
            <div className="planner-starter-row">
              {STARTER_PRESETS.map((name) => (
                <button
                  key={name}
                  className="planner-starter-chip"
                  onClick={() => {
                    onSelectMainSkill(name);
                    setShowSkillBrowser(false);
                  }}
                >
                  {name}
                </button>
              ))}
            </div>
            {onSelectMetaPreset && (
              <div className="planner-meta-box">
                <div className="planner-section-label">Meta Builds · Mobalytics / poe.ninja</div>
                <div className="planner-meta-grid">
                  {META_PRESETS.map((mp) => (
                    <button
                      key={`${mp.skill}-${mp.ascendancy}`}
                      type="button"
                      className="planner-meta-btn"
                      onClick={() => {
                        setShowSkillBrowser(false);
                        onSelectMetaPreset(mp.skill, mp.className, mp.ascendancy);
                      }}
                    >
                      <span className="planner-meta-skill">{mp.skill}</span>
                      <span className="planner-meta-asc">{mp.ascendancy}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </>
        )}

        {/* Active Kit Chips */}
        {(mainSkill || secondarySkills.length > 0) && (
          <div className="planner-active-kit">
            {mainSkill && (
              <span className="planner-kit-chip main">
                <GameIcon src={kitAnalysis?.main_skill?.icon ?? undefined} alt={mainSkill} size="xs" />
                {mainSkill}
                <button onClick={onClearMainSkill} aria-label="Remove main skill">
                  <X size={12} />
                </button>
              </span>
            )}
            {secondarySkills.map((name) => (
              <span key={name} className="planner-kit-chip secondary">
                {name}
                <button onClick={() => onRemoveSecondarySkill(name)} aria-label={`Remove ${name}`}>
                  <X size={12} />
                </button>
                {!mainSkill && (
                  <button
                    className="planner-promote-btn"
                    onClick={() => {
                      onClearMainSkill();
                      onSelectMainSkill(name);
                    }}
                    title="Promote to Main"
                  >
                    Main
                  </button>
                )}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* Section 2 — DNA, Spirit & Missing Links */}
      {kitAnalysis && (
        <div className="planner-section">
          <div className="planner-dna-pills">
            <span className="planner-dna-pill">{kitAnalysis.dna.delivery}</span>
            {kitAnalysis.dna.damage_types.map((dt) => (
              <span key={dt} className="planner-dna-pill">
                {dt}
              </span>
            ))}
            <span className="planner-dna-pill">
              {kitAnalysis.dna.dominant_attribute.toUpperCase()}
            </span>
            {kitAnalysis.dna.mechanics.slice(0, 3).map((m) => (
              <span key={m} className="planner-dna-pill">
                {m}
              </span>
            ))}
          </div>

          {kitAnalysis.weapon_compatibility.weapon_swap_needed && (
            <div className="planner-warning-banner">
              <AlertTriangle size={14} />
              <span>
                {kitAnalysis.weapon_compatibility.warning ||
                  "Weapon swap needed for optimal performance"}
              </span>
            </div>
          )}

          {spiritBudget && (
            <div className="planner-spirit-meter">
              <div className="planner-spirit-label">
                Spirit: {spiritBudget.total_reserved} / {spiritBudget.base_spirit}
              </div>
              <div className="planner-spirit-bar-track">
                <div
                  className={`planner-spirit-bar-fill${spiritOver ? " over" : ""}`}
                  style={{ width: `${spiritPct}%` }}
                />
              </div>
              {spiritOver && (
                <div className="planner-spirit-deficit">
                  <AlertTriangle size={12} /> Deficit: {spiritBudget.deficit}
                </div>
              )}
            </div>
          )}

          {kitAnalysis.missing_links.length > 0 && (
            <div className="planner-missing-links">
              <div className="planner-missing-links-title">Missing Links</div>
              {kitAnalysis.missing_links.map((ml) => (
                <div key={ml.role} className="planner-missing-link-row">
                  <GameIcon src={ml.icon ?? undefined} alt={ml.skill_name} size="xs" />
                  <span className="planner-missing-link-name">{ml.skill_name}</span>
                  <span className="planner-missing-link-reason">{ml.reason}</span>
                  <button
                    className="planner-add-link-btn"
                    onClick={() => onAddSecondarySkill(ml.skill_name)}
                  >
                    <Plus size={12} /> Add
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Section 3 — Ascendancy & Style */}
      <div className="planner-section">
        {kitAnalysis && kitAnalysis.recommended_ascendancies.length > 0 && (
          <div className="planner-ascendancy-section">
            <div className="planner-section-label">
              {selectedAscendancy ? "Recommended Ascendancies" : "Choose Class & Ascendancy"}
            </div>
            {!selectedAscendancy && (
              <div className="planner-choice-hint">
                Pick any ascendancy below (or expand <strong>All Classes</strong>) to generate your PoB2-optimized route.
              </div>
            )}
            <div className="planner-asc-cards">
              {kitAnalysis.recommended_ascendancies.slice(0, 3).map((rec) => {
                const isActive = selectedAscendancy === rec.ascendancy;
                return (
                  <button
                    key={rec.ascendancy}
                    className={`planner-asc-card${isActive ? " active" : ""}`}
                    onClick={() => onSelectAscendancy(rec.class_name, rec.ascendancy)}
                  >
                    <div className="planner-asc-card-header">
                      <span className="planner-asc-class">{rec.class_name}</span>
                      <span className="planner-asc-name">{rec.ascendancy}</span>
                    </div>
                    <div className="planner-asc-score">Score: {rec.score.toFixed(1)}</div>
                    {rec.reasons.length > 0 && (
                      <div className="planner-asc-reasons">
                        {rec.reasons.slice(0, 2).join(" · ")}
                      </div>
                    )}
                  </button>
                );
              })}
            </div>

            {kitAnalysis.all_classes && kitAnalysis.all_classes.length > 0 && (
              <>
                <button
                  className="planner-expand-classes-btn"
                  onClick={() => setShowAllClasses((v) => !v)}
                >
                  All Classes ({kitAnalysis.all_classes.length}){" "}
                  {showAllClasses ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                </button>
                {showAllClasses && (
                  <div className="planner-all-classes-grid">
                    {kitAnalysis.all_classes.map((cls) => (
                      <div key={cls.class_name} className="planner-class-group">
                        <div className="planner-class-group-name">{cls.class_name}</div>
                        <div className="planner-class-asc-pills">
                          {cls.ascendancies.map((asc) => (
                            <button
                              key={asc}
                              className={`planner-asc-pill${
                                selectedAscendancy === asc ? " active" : ""
                              }`}
                              onClick={() => onSelectAscendancy(cls.class_name, asc)}
                            >
                              {asc}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* Defense */}
        <div className="planner-pref-row">
          <span className="planner-pref-label">Defense</span>
          <div className="planner-segmented-pills">
            {DEFENSE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                className={`planner-seg-pill${defensePref === opt.value ? " active" : ""}`}
                onClick={() => onDefensePrefChange(opt.value)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {/* Playstyle */}
        <div className="planner-pref-row">
          <span className="planner-pref-label">Playstyle</span>
          <div className="planner-segmented-pills">
            {PLAYSTYLE_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                className={`planner-seg-pill${playstylePref === opt.value ? " active" : ""}`}
                onClick={() => onPlaystylePrefChange(opt.value)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {/* Target Level */}
        {onTargetLevelChange && (
          <div className="planner-pref-row">
            <span className="planner-pref-label">Target Lv</span>
            <div className="planner-segmented-pills">
              {[25, 50, 75, 95].map((lvl) => (
                <button
                  key={lvl}
                  type="button"
                  className={`planner-seg-pill${targetLevel === lvl ? " active" : ""}`}
                  onClick={() => onTargetLevelChange(lvl)}
                >
                  {lvl}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Keystones */}
        {kitAnalysis && kitAnalysis.recommended_keystones.length > 0 && (
          <div className="planner-keystone-section">
            <div className="planner-section-label">Keystones</div>
            <div className="planner-keystone-chips">
              {kitAnalysis.recommended_keystones.map((ks) => {
                const isPinned = pinnedNodes.includes(ks.node_id);
                const isExcluded = excludedNodes.includes(ks.node_id);
                return (
                  <button
                    key={ks.node_id}
                    className={`planner-keystone-chip${isPinned ? " pinned" : ""}${
                      isExcluded ? " excluded" : ""
                    }`}
                    onClick={() => onTogglePinNode(ks.node_id)}
                    onContextMenu={(e) => {
                      e.preventDefault();
                      onToggleExcludeNode(ks.node_id);
                    }}
                    title={ks.stats.join(", ")}
                  >
                    {isPinned && <Pin size={10} />}
                    {isExcluded && <Ban size={10} />}
                    {ks.name}
                  </button>
                );
              })}
            </div>
            <div className="planner-keystone-hint">
              Click node to Pin · Right-click to Exclude
            </div>
          </div>
        )}
      </div>
      </div>

      {/* Sticky Bottom Bar */}
      <div className="planner-bottom-bar">
        {error && (
          <div className="planner-error-banner">
            <AlertTriangle size={14} />
            <span>{error}</span>
          </div>
        )}
        <button
          className="glass-btn-primary planner-build-btn"
          disabled={!mainSkill || loading}
          onClick={onBuildPlan}
        >
          {loading ? <Loader2 size={16} className="planner-spin" /> : <Sparkles size={16} />}
          Build Passive Route
        </button>
      </div>
    </div>
  );
}

export default SkillPlannerSheet;
