import type { LocationQuery } from "vue-router";

import { BUILDING_SLUGS, buildingColorVar, type BuildingSlug } from "@/styles/tokens";
import type { SubmissionStatus } from "@/api/myLab";

export const MY_LAB_TABS = [
  { key: "progress", label: "진행도" },
  { key: "attempts", label: "풀이 기록" },
  { key: "posts", label: "내 게시글" },
  { key: "submissions", label: "학회 제출물" },
  { key: "follow", label: "팔로우" },
] as const;

export type MyLabTab = (typeof MY_LAB_TABS)[number]["key"];

export const DEFAULT_TAB: MyLabTab = "progress";

export function parseTab(query: LocationQuery): MyLabTab {
  const raw = query.tab;
  const value = typeof raw === "string" ? raw : null;
  return MY_LAB_TABS.some((t) => t.key === value) ? (value as MyLabTab) : DEFAULT_TAB;
}

/** 알 수 없는 연구동은 중립 선 색으로 그린다. */
export function buildingColor(slug: string): string {
  return (BUILDING_SLUGS as readonly string[]).includes(slug)
    ? buildingColorVar(slug as BuildingSlug)
    : "var(--color-line)";
}

export const SUBMISSION_STATUS_LABEL: Record<SubmissionStatus, string> = {
  draft: "작성 중",
  reviewing: "검수 중",
  accepted: "채택",
  rejected: "반려",
};

/** 채택된 제출물만 수정할 수 없다(S29 수정 모드 규칙과 같음). */
export function canEditSubmission(status: SubmissionStatus): boolean {
  return status !== "accepted";
}

const DATE_FORMAT = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export function formatKst(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : DATE_FORMAT.format(date);
}
