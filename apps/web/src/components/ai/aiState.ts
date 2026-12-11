import type { components } from "@/api/ai";

/**
 * AI 응답 실패를 화면 상태로 바꾼다 (T2 조교 채팅·S13 조교 패널 공용).
 * 코드는 04-api.md 공통 에러 코드와 ai.yaml SSE `error` 이벤트의 `code`.
 */
export type ErrorCode = components["schemas"]["ErrorCode"];

export type AiAccessReason = "email_not_verified" | "guest" | "anonymous";

export type AiState =
  | { kind: "budget_exceeded" }
  | { kind: "access"; reason: AiAccessReason }
  | { kind: "error"; code: string };

/** 키를 생성 타입 ErrorCode로 검사한다: 코드 이름이 바뀌면 컴파일에서 잡힌다 */
const STATE_BY_CODE: Partial<Record<ErrorCode, AiState>> = {
  AI_BUDGET_EXCEEDED: { kind: "budget_exceeded" },
  EMAIL_NOT_VERIFIED: { kind: "access", reason: "email_not_verified" },
  GUEST_NOT_ALLOWED: { kind: "access", reason: "guest" },
  AUTH_REQUIRED: { kind: "access", reason: "anonymous" },
};

/**
 * `ApiError.code`(NETWORK_ERROR·UNKNOWN 포함)와 SSE `code`를 모두 받는다.
 * 표에 없는 코드(AI_UNAVAILABLE, RATE_LIMITED, INTERNAL_ERROR …)는 공용 ErrorState로.
 */
export function aiStateForCode(code: ErrorCode | (string & {})): AiState {
  return STATE_BY_CODE[code as ErrorCode] ?? { kind: "error", code };
}
