import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";
import { BUILDING_SLUGS, type BuildingSlug } from "@/styles/tokens";

export type LabViewMode = "3d" | "2d";

export const LAB_VIEW_MODE_STORAGE_KEY = "lab-view-mode";
export const MOBILE_BREAKPOINT_PX = 768;

export type NormalizedProgressStatus = "not_started" | "in_progress" | "completed";

export function normalizeProgressStatus(status?: string | null): NormalizedProgressStatus {
  if (status === "completed") return "completed";
  if (status === "in_progress") return "in_progress";
  return "not_started";
}

export function progressStatusLabel(status?: string | null): string {
  const normalized = normalizeProgressStatus(status);
  if (normalized === "completed") return "완료";
  if (normalized === "in_progress") return "진행 중";
  return "시작 전";
}

export function difficultyLabel(level?: number): string {
  if (!level || level <= 1) return "난이도 1 · 입문";
  if (level === 2) return "난이도 2 · 중급";
  return "난이도 3 · 심화";
}

export function buildingAccentSlug(slug?: string | null): BuildingSlug | null {
  if (slug && (BUILDING_SLUGS as readonly string[]).includes(slug)) {
    return slug as BuildingSlug;
  }
  return null;
}

/**
 * 2D 목록에서 대표 실험을 먼저 배치하되 각 그룹 내부는 서버 순서를 유지한다.
 */
export function sortExperimentsFlagshipFirst(
  experiments: BuildingExperimentItem[],
): BuildingExperimentItem[] {
  const flagships: BuildingExperimentItem[] = [];
  const rest: BuildingExperimentItem[] = [];
  for (const exp of experiments) {
    if (exp.is_flagship) flagships.push(exp);
    else rest.push(exp);
  }
  return [...flagships, ...rest];
}

export function readSavedViewMode(): LabViewMode | null {
  try {
    const raw = window.localStorage.getItem(LAB_VIEW_MODE_STORAGE_KEY);
    if (raw === "2d" || raw === "3d") return raw;
    return null;
  } catch {
    return null;
  }
}

export function saveViewMode(mode: LabViewMode): void {
  try {
    window.localStorage.setItem(LAB_VIEW_MODE_STORAGE_KEY, mode);
  } catch {
    // 저장소 비활성 환경에서는 무시한다.
  }
}

export function isMobileViewport(): boolean {
  if (typeof window === "undefined") return false;
  return window.innerWidth < MOBILE_BREAKPOINT_PX;
}

export function formatProgressSummary(progress?: MyProgressItem | null): {
  status: NormalizedProgressStatus;
  label: string;
  scoreText: string | null;
} {
  const status = normalizeProgressStatus(progress?.status);
  const label = progressStatusLabel(status);
  const score = progress?.best_score;
  const scoreText =
    status === "completed" && typeof score === "number" && Number.isFinite(score)
      ? `${Math.round(score)}점`
      : null;
  return { status, label, scoreText };
}
