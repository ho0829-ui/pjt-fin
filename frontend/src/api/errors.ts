import axios from "axios";

/**
 * 04-api.md §0 공통 에러 코드 + 클라이언트 네트워크·취소 오류.
 * 생성 스키마에 ErrorCode enum이 추가되면 이 파일 한 곳에서 교체한다.
 */
export const ERROR_CODES = [
  "VALIDATION_FAILED",
  "AUTH_REQUIRED",
  "AUTH_TOKEN_EXPIRED",
  "AUTH_INVALID_CREDENTIALS",
  "FORBIDDEN",
  "GUEST_NOT_ALLOWED",
  "EMAIL_NOT_VERIFIED",
  "NOT_FOUND",
  "EMAIL_TAKEN",
  "NICKNAME_TAKEN",
  "ALREADY_SUBMITTED",
  "INVALID_STATE",
  "ACCOUNT_LOCKED",
  "RATE_LIMITED",
  "AI_BUDGET_EXCEEDED",
  "INTERNAL_ERROR",
  "SERVICE_UNAVAILABLE",
  "AI_UNAVAILABLE",
  "NETWORK_ERROR",
  "CANCELED",
] as const;

export type ErrorCode = (typeof ERROR_CODES)[number];

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
    trace_id?: string;
  };
}

export interface ApiErrorInit {
  status: number;
  code: ErrorCode;
  message: string;
  details?: Record<string, unknown>;
  traceId?: string;
  retryAfter?: number;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: ErrorCode;
  readonly details: Record<string, unknown>;
  readonly traceId?: string;
  readonly retryAfter?: number;

  constructor(init: ApiErrorInit) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.details = init.details ?? {};
    this.traceId = init.traceId;
    this.retryAfter = init.retryAfter;
  }
}

export function isCanceledError(error: unknown): boolean {
  if (error instanceof ApiError) {
    return error.code === "CANCELED";
  }
  return axios.isCancel(error) || (axios.isAxiosError(error) && error.code === "ERR_CANCELED");
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isApiErrorBody(value: unknown): value is ApiErrorBody {
  if (!isPlainObject(value) || !isPlainObject(value.error)) return false;
  return typeof value.error.code === "string" && typeof value.error.message === "string";
}

function readHeader(headers: unknown, name: string): string | undefined {
  if (!headers || typeof headers !== "object") return undefined;
  const target = name.toLowerCase();

  if ("get" in headers && typeof (headers as { get: unknown }).get === "function") {
    const val = (headers as { get: (key: string) => unknown }).get(name);
    if (typeof val === "string" && val.trim() !== "") return val.trim();
  }

  for (const [key, value] of Object.entries(headers as Record<string, unknown>)) {
    if (key.toLowerCase() === target && value != null) {
      const str = String(value).trim();
      if (str !== "") return str;
    }
  }
  return undefined;
}

export function parseRetryAfter(headers: unknown): number | undefined {
  const raw = readHeader(headers, "retry-after");
  if (!raw) return undefined;
  const seconds = Number(raw);
  if (Number.isFinite(seconds) && seconds >= 0) {
    return Math.ceil(seconds);
  }
  return undefined;
}

export function normalizeApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }

  if (isCanceledError(error)) {
    return new ApiError({
      status: 0,
      code: "CANCELED",
      message: "요청이 취소됐어요.",
    });
  }

  if (axios.isAxiosError(error)) {
    const response = error.response;
    if (!response) {
      return new ApiError({
        status: 0,
        code: "NETWORK_ERROR",
        message: "서버에 연결하지 못했어요.",
      });
    }

    const headerTraceId = readHeader(response.headers, "x-request-id");
    const retryAfter = response.status === 429 ? parseRetryAfter(response.headers) : undefined;

    if (isApiErrorBody(response.data)) {
      const { code, message, details, trace_id } = response.data.error;
      return new ApiError({
        status: response.status,
        code: code as ErrorCode,
        message,
        details: isPlainObject(details) ? details : {},
        traceId: trace_id || headerTraceId,
        retryAfter,
      });
    }

    return new ApiError({
      status: response.status,
      code: "INTERNAL_ERROR",
      message: "예상하지 못한 응답을 받았어요.",
      traceId: headerTraceId,
      retryAfter,
    });
  }

  return new ApiError({
    status: 0,
    code: "INTERNAL_ERROR",
    message: "요청 처리 중 알 수 없는 오류가 발생했어요.",
  });
}

function collectFieldErrors(
  source: Record<string, unknown>,
  prefix: string,
  out: Record<string, string[]>,
): void {
  for (const [key, value] of Object.entries(source)) {
    const fieldKey = prefix ? `${prefix}.${key}` : key;
    if (Array.isArray(value)) {
      const messages = value.filter((item): item is string => typeof item === "string");
      if (messages.length > 0) {
        out[fieldKey] = messages;
      }
    } else if (typeof value === "string") {
      out[fieldKey] = [value];
    } else if (isPlainObject(value)) {
      collectFieldErrors(value, fieldKey, out);
    }
  }
}

/**
 * DRF 검증 실패 `details` (`{ field: ["메시지"], non_field_errors: [...] }`)를
 * 필드별 문자열 배열 맵으로 추출한다.
 */
export function fieldErrors(error: ApiError): Record<string, string[]> {
  const result: Record<string, string[]> = {};
  if (!isPlainObject(error.details)) {
    return result;
  }
  collectFieldErrors(error.details, "", result);
  return result;
}
