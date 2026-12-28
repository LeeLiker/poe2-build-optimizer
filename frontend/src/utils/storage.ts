export const STORAGE_KEYS = {
  maxBudget: "poe2_max_budget",
  recentBuilds: "poe2_recent_builds",
  craftGoal: "poe2_craft_goal",
  pinnedMaterials: "poe2_pinned_materials",
  autoSyncPob: "poe2_auto_sync_pob",
} as const;

export interface RecentBuildEntry {
  label: string;
  input: string;
  savedAt: number;
}

export function loadString(key: string, fallback: string): string {
  try {
    const val = window.localStorage.getItem(key);
    return val !== null ? val : fallback;
  } catch {
    return fallback;
  }
}

export function saveString(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Ignore storage quota/access errors
  }
}

export function loadJson<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export function saveJson(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota/access errors
  }
}

export function loadRecentBuilds(): RecentBuildEntry[] {
  const list = loadJson<RecentBuildEntry[]>(STORAGE_KEYS.recentBuilds, []);
  if (!Array.isArray(list)) return [];
  return list
    .filter((x) => x && typeof x.label === "string" && typeof x.input === "string" && x.input.trim().length > 0)
    .slice(0, 5);
}

export function pushRecentBuild(entry: { label: string; input: string }): RecentBuildEntry[] {
  const trimmedInput = entry.input.trim();
  if (!trimmedInput || trimmedInput.length > 40_000) {
    return loadRecentBuilds();
  }
  const current = loadRecentBuilds().filter((x) => x.input !== trimmedInput);
  const next: RecentBuildEntry[] = [
    {
      label: entry.label.trim() || "Saved Build",
      input: trimmedInput,
      savedAt: Date.now(),
    },
    ...current,
  ].slice(0, 5);
  saveJson(STORAGE_KEYS.recentBuilds, next);
  return next;
}
