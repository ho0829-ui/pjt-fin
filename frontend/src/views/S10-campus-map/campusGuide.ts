import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";
import type { RecommendationItem } from "@/api/recommendations";

/** 연구동 하나의 실험 목록 (화면에 나오는 순서) */
export interface LabExperiments {
  slug: string;
  name: string;
  experiments: readonly BuildingExperimentItem[];
}

export interface LabSummary {
  total: number;
  /** 로그인하지 않았거나 진행도를 못 받았으면 null */
  completed: number | null;
}

export type GuideKind = "first" | "continue" | "next" | "done";

export interface CampusGuide {
  kind: GuideKind;
  /** done이면 null */
  experiment: { slug: string; title: string; labSlug: string; labName: string } | null;
  /** 추천 API가 고른 실험이면 클릭을 기록할 번호 */
  recommendationLogId: number | null;
  total: number;
  completed: number;
}

export function summarizeLab(
  lab: LabExperiments,
  progress: readonly MyProgressItem[] | null,
): LabSummary {
  if (!progress) return { total: lab.experiments.length, completed: null };
  const done = new Set(
    progress.filter((item) => item.status === "completed").map((item) => item.experiment_slug),
  );
  return {
    total: lab.experiments.length,
    completed: lab.experiments.filter((exp) => done.has(exp.slug)).length,
  };
}

/**
 * 지도에서 권할 다음 행동 하나.
 * 하던 실험(가장 최근) → 추천 API의 첫 항목 → 아직 안 끝낸 첫 실험 → 모두 끝냄 순서로 고른다.
 * 추천은 단말기 "오늘의 추천"과 같은 실험을 권하기 위한 것이라 로그인했을 때만 넘긴다.
 */
export function pickGuide(
  labs: readonly LabExperiments[],
  progress: readonly MyProgressItem[] | null,
  recommendation: RecommendationItem | null = null,
): CampusGuide | null {
  const all = labs.flatMap((lab) => lab.experiments.map((exp) => ({ lab, exp })));
  if (all.length === 0) return null;

  const bySlug = new Map((progress ?? []).map((item) => [item.experiment_slug, item]));
  const statusOf = (slug: string) => bySlug.get(slug)?.status ?? "not_started";
  const completed = all.filter(({ exp }) => statusOf(exp.slug) === "completed").length;
  const visitedAt = (slug: string) => Date.parse(bySlug.get(slug)?.last_visited_at ?? "") || 0;

  const running = all
    .filter(({ exp }) => statusOf(exp.slug) === "in_progress")
    .sort((a, b) => visitedAt(b.exp.slug) - visitedAt(a.exp.slug))[0];
  const open = all.filter(({ exp }) => statusOf(exp.slug) !== "completed");
  const recommended = open.find(({ exp }) => exp.slug === recommendation?.experiment.slug);
  const target = running ?? recommended ?? open[0];

  let kind: GuideKind = "next";
  if (!target) kind = "done";
  else if (running) kind = "continue";
  else if (completed === 0) kind = "first";

  return {
    kind,
    experiment: target
      ? {
          slug: target.exp.slug,
          title: target.exp.title,
          labSlug: target.lab.slug,
          labName: target.lab.name,
        }
      : null,
    recommendationLogId:
      recommendation && target && target === recommended ? recommendation.log_id : null,
    total: all.length,
    completed,
  };
}
