import type { ErrorCode } from "@/api/errors";

export type AiState = "budget" | "email" | "guest" | "login" | "unavailable" | null;

const AI_STATE_BY_CODE = new Map<string, Exclude<AiState, null>>([
  ["AI_BUDGET_EXCEEDED", "budget"],
  ["EMAIL_NOT_VERIFIED", "email"],
  ["GUEST_NOT_ALLOWED", "guest"],
  ["AUTH_REQUIRED", "login"],
  ["AI_UNAVAILABLE", "unavailable"],
]);

/**
 * API / SSE 에러 코드를 AI 화면 상태로 변환한다.
 * 표에 없는 코드는 null을 반환하며 공용 ErrorState로 처리한다.
 */
export function aiStateFromCode(code: ErrorCode | string | null | undefined): AiState {
  if (!code) return null;
  return AI_STATE_BY_CODE.get(code) ?? null;
}
