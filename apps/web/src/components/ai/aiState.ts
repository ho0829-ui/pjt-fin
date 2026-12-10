/**
 * AI 응답 실패를 화면 상태로 바꾼다 (T2 조교 채팅·S13 조교 패널 공용).
 * 코드는 04-api.md 공통 에러 코드와 ai.yaml SSE `error` 이벤트의 `code`.
 */
export type AiAccessReason = "email_not_verified" | "guest" | "anonymous";

export type AiState =
  | { kind: "budget_exceeded" }
  | { kind: "access"; reason: AiAccessReason }
  | { kind: "error"; code: string };

export function aiStateForCode(code: string): AiState {
  switch (code) {
    case "AI_BUDGET_EXCEEDED":
      return { kind: "budget_exceeded" };
    case "EMAIL_NOT_VERIFIED":
      return { kind: "access", reason: "email_not_verified" };
    case "GUEST_NOT_ALLOWED":
      return { kind: "access", reason: "guest" };
    case "AUTH_REQUIRED":
      return { kind: "access", reason: "anonymous" };
    default:
      // AI_UNAVAILABLE, RATE_LIMITED, INTERNAL_ERROR … → 공용 ErrorState
      return { kind: "error", code };
  }
}
