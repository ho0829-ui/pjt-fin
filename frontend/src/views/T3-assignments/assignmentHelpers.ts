import type { AdvisorAssignmentStatus } from "@/api/advisor";

const KST_OFFSET_MS = 9 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

export interface AssignmentTab {
  status: AdvisorAssignmentStatus;
  label: string;
}

export const ASSIGNMENT_TABS: readonly AssignmentTab[] = [
  { status: "assigned", label: "진행 중" },
  { status: "done", label: "완료" },
  { status: "expired", label: "만료" },
] as const;

export const ASSIGNMENT_STATUS_LABELS: Record<string, string> = {
  assigned: "진행 중",
  done: "완료",
  expired: "만료",
};

export const ASSIGNMENTS_PAGE_SIZE = 20;
export const TODAY_REVIEWS_PREVIEW = 3;

const KST_DATE_FORMATTER = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  month: "long",
  day: "numeric",
  weekday: "short",
});

/** KST 기준 날짜 번호(1970-01-01 KST = 0). KST에는 일광 절약 시간이 없다. */
function kstDayNumber(ms: number): number {
  return Math.floor((ms + KST_OFFSET_MS) / DAY_MS);
}

export function isAssignmentStatus(value: unknown): value is AdvisorAssignmentStatus {
  return value === "assigned" || value === "done" || value === "expired";
}

export interface DueLabel {
  /** "12월 24일 (목)" (KST) */
  date: string;
  /** "D-3", "오늘 마감", "기한 지남" — 진행 중 과제만 */
  remaining: string | null;
  urgent: boolean;
}

/**
 * 기한 표시. 남은 일수는 KST 서비스 날짜 차이로 센다(자정 경계 = KST 0시).
 * 기한이 없으면 `null`.
 */
export function formatDueLabel(
  dueAt: string | null | undefined,
  status: string,
  nowMs: number = Date.now(),
): DueLabel | null {
  if (!dueAt) return null;
  const ts = Date.parse(dueAt);
  if (Number.isNaN(ts)) return null;

  const date = KST_DATE_FORMATTER.format(new Date(ts));
  if (status !== "assigned") {
    return { date, remaining: null, urgent: false };
  }

  if (ts < nowMs) {
    return { date, remaining: "기한 지남", urgent: true };
  }
  const dayDiff = kstDayNumber(ts) - kstDayNumber(nowMs);
  if (dayDiff <= 0) {
    return { date, remaining: "오늘 마감", urgent: true };
  }
  return { date, remaining: `D-${dayDiff}`, urgent: dayDiff <= 1 };
}

/** S13 과제 모드 진입 경로: `/experiments/:slug?assignment={id}` */
export function assignmentStartLink(item: { id: number; experiment_slug: string }): {
  path: string;
  query: { assignment: string };
} {
  return {
    path: `/experiments/${encodeURIComponent(item.experiment_slug)}`,
    query: { assignment: String(item.id) },
  };
}
