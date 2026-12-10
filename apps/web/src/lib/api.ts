import createClient from "openapi-fetch";

import type { components, paths } from "@/api/core";

/** openapi 스키마 타입 단축 (예: `Schemas["Building"]`) */
export type Schemas = components["schemas"];

/** 04-api.md 공통 에러 코드 + 서버에 닿지 못한 경우 */
export type ApiErrorCode = Schemas["ErrorCode"] | "NETWORK_ERROR" | "UNKNOWN";

/** API 실패를 하나의 형태로. 화면은 code로 분기한다 (예: AI_BUDGET_EXCEEDED) */
export class ApiError extends Error {
  readonly status: number;
  readonly code: ApiErrorCode;
  readonly traceId?: string;
  readonly details?: Record<string, unknown>;
  /** `Retry-After`(초). 423 ACCOUNT_LOCKED·429 RATE_LIMITED가 준다 (04-api §0·§1) */
  readonly retryAfter?: number;

  constructor(init: {
    status: number;
    code: ApiErrorCode;
    message: string;
    traceId?: string;
    details?: Record<string, unknown>;
    retryAfter?: number;
  }) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.traceId = init.traceId;
    this.details = init.details;
    this.retryAfter = init.retryAfter;
  }
}

function isErrorResponse(body: unknown): body is Schemas["ErrorResponse"] {
  if (typeof body !== "object" || body === null || !("error" in body)) return false;
  const inner = (body as { error: unknown }).error;
  return (
    typeof inner === "object" &&
    inner !== null &&
    typeof (inner as { code?: unknown }).code === "string" &&
    typeof (inner as { message?: unknown }).message === "string"
  );
}

/** `Retry-After` 헤더를 초 단위 정수로 (없거나 숫자가 아니면 undefined) */
function readRetryAfter(response: Response): number | undefined {
  const raw = response.headers.get("Retry-After");
  if (raw === null || raw.trim() === "") return undefined;
  const sec = Number(raw);
  return Number.isFinite(sec) && sec >= 0 ? Math.ceil(sec) : undefined;
}

/** 본문 없는 성공 (204 또는 Content-Length: 0) — openapi-fetch는 이때 data를 undefined로 준다 */
function isEmptySuccess(response: Response): boolean {
  return response.ok && (response.status === 204 || response.headers.get("Content-Length") === "0");
}

/**
 * Core API 클라이언트. 경로는 openapi와 같은 `/api/v1/...` (Vite 프록시 → Prism 또는 Core).
 * 생성된 타입을 그대로 쓰므로 없는 경로·필드는 컴파일 단계에서 막힌다.
 */
export const coreApi = createClient<paths>({
  baseUrl: globalThis.location?.origin ?? "",
  // 호출 시점의 fetch를 쓴다 (테스트에서 바꿔 끼울 수 있게)
  fetch: (request) => globalThis.fetch(request),
  // refresh 쿠키(Path=/api/v1/auth)는 같은 출처에서만 보낸다
  credentials: "same-origin",
});

/**
 * openapi-fetch 결과에서 성공 본문을 꺼내고, 실패면 ApiError를 던진다.
 * 사용: `unwrap(await coreApi.GET("/api/v1/campus/map"))`
 * 본문 없는 성공(204, 예: `POST /auth/logout`·`DELETE /me`)은 undefined를 돌려준다.
 */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  const { data, error, response } = result;
  if (response.ok && data !== undefined) return data;
  if (isEmptySuccess(response)) return undefined as T;

  const retryAfter = readRetryAfter(response);
  if (isErrorResponse(error)) {
    const { code, message, trace_id, details } = error.error;
    throw new ApiError({
      status: response.status,
      code,
      message,
      traceId: trace_id,
      details,
      retryAfter,
    });
  }
  throw new ApiError({
    status: response.status,
    code: "UNKNOWN",
    message: "예상하지 못한 응답이에요.",
    retryAfter,
  });
}

/** fetch 자체가 실패했을 때(서버 꺼짐·네트워크 끊김)도 ApiError로. 취소(AbortError)는 그대로 던진다 */
export async function request<T>(
  call: () => Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result: Awaited<ReturnType<typeof call>>;
  try {
    result = await call();
  } catch (e) {
    // DOMException은 환경에 따라 Error를 상속하지 않으므로 name으로 본다
    if ((e as { name?: unknown } | null)?.name === "AbortError") throw e;
    throw new ApiError({
      status: 0,
      code: "NETWORK_ERROR",
      message: "서버에 연결하지 못했어요.",
    });
  }
  return unwrap(result);
}
