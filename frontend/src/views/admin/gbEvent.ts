import type { GbEvent } from "@/api/admin";

export const GB_STATUS: Record<GbEvent["status"], { label: string; tag: string }> = {
  scheduled: { label: "예정", tag: "tag--wait" },
  live: { label: "진행 중", tag: "tag--good" },
  ended: { label: "끝남", tag: "" },
};

/** backend/apps/goldenbell/serializers.py와 같다(검증 원천은 서버). */
export const GB_TITLE_MAX_LENGTH = 100;
export const GB_QUESTIONS_MAX = 30;
export const GB_TIME_LIMIT = { min: 5, max: 60, default: 15 } as const;

/** 참가자·호스트 화면(G1~G7)이 생기기 전까지 진행 버튼 자리에 적는 말 */
export const GB_RUN_NOT_READY = "진행 화면은 준비 중이에요.";

export const LAB_FILTERS = [
  { slug: "os", label: "운영체제" },
  { slug: "network", label: "네트워크" },
  { slug: "db", label: "데이터베이스" },
  { slug: "ds", label: "자료구조" },
] as const;

export function labLabel(slug: string): string {
  return LAB_FILTERS.find((lab) => lab.slug === slug)?.label ?? slug;
}

/**
 * `datetime-local` 값을 KST 시각으로 읽어 UTC ISO로 바꾼다. 형식이 아니면 null.
 * 브라우저 시간대와 상관없이 화면에 적은 시각이 그대로 한국 시각이다.
 */
export function kstInputToIso(value: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) return null;
  const ms = Date.parse(`${value}:00+09:00`);
  return Number.isNaN(ms) ? null : new Date(ms).toISOString();
}

/** 예정인데 시작 시각이 지난 회차 */
export function isOverdue(event: GbEvent, nowMs = Date.now()): boolean {
  return event.status === "scheduled" && Date.parse(event.scheduled_at) < nowMs;
}
