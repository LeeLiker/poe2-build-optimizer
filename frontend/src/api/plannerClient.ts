import type {
  PlannerSkillsResponse,
  KitAnalysisResponse,
  PlannerPlanRequest,
  PlannerPlanResponse,
  DefensePref,
  PlaystylePref,
} from "../types/planner";

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `HTTP ${res.status}: ${res.statusText}`;
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string") {
        detail = body.detail;
      }
    } catch {
      // ignore parse errors on error responses
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export async function fetchPlannerSkills(
  q = "",
  category = "all",
  limit = 40,
): Promise<PlannerSkillsResponse> {
  const params = new URLSearchParams({ q, category, limit: String(limit) });
  const res = await fetch(`/api/planner/skills?${params.toString()}`);
  return handleResponse<PlannerSkillsResponse>(res);
}

export async function analyzeSkillKitApi(req: {
  main_skill: string;
  secondary_skills?: string[];
  defense_pref?: DefensePref;
  playstyle?: PlaystylePref;
}): Promise<KitAnalysisResponse> {
  const res = await fetch("/api/planner/analyze-kit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  return handleResponse<KitAnalysisResponse>(res);
}

export async function generateSkillPlanApi(
  req: PlannerPlanRequest,
): Promise<PlannerPlanResponse> {
  const res = await fetch("/api/planner/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
  });
  return handleResponse<PlannerPlanResponse>(res);
}
