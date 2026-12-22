import { createSseParser } from "@/components/assistant/sseParser";
import { useAuthStore } from "@/stores/auth";

import { apiClient, refreshAuthSession, unwrap, type ApiEnvelope } from "./client";
import { ApiError, parseRetryAfter, type ErrorCode } from "./errors";
import type { components } from "./schema";

export type AiUsage = components["schemas"]["AiUsage"];
export type TaConversation = components["schemas"]["TaConversation"];
export type TaMessageItem = components["schemas"]["TaMessageItem"];

export const TA_CHAT_PATH = "/api/v1/ta/chat";
export const TA_MESSAGE_MAX_CHARS = 2000;

export type TaHintLevel = 1 | 2 | 3;

export interface TaChatRequest {
  experiment_slug: string | null;
  conversation_id: string | null;
  message: string;
  hint_level: TaHintLevel;
  simulator_state?: unknown;
}

export interface TaSource {
  experiment_slug: string;
  heading: string;
}

/** `POST /ta/chat` SSE 이벤트 (backend/apps/assistant/chat.py 기준). */
export type TaStreamEvent =
  | { type: "meta"; conversationId: string; cacheHit: boolean }
  | { type: "token"; text: string }
  | { type: "sources"; sources: TaSource[] }
  | { type: "done"; tokensIn: number; tokensOut: number }
  | { type: "error"; code: string; fallbackHint: string | null };

export async function getAiUsage(): Promise<AiUsage> {
  const res = await apiClient.get<ApiEnvelope<AiUsage>>("/me/ai-usage");
  return unwrap(res).data;
}

export async function getConversation(conversationId: string): Promise<TaConversation> {
  const res = await apiClient.get<ApiEnvelope<TaConversation>>(
    `/ta/conversations/${encodeURIComponent(conversationId)}`,
  );
  return unwrap(res).data;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** SSE `data:` JSON을 이벤트 타입별로 검사해 바꾼다. 모르는 이벤트·깨진 JSON은 null. */
export function toTaStreamEvent(event: string, data: string): TaStreamEvent | null {
  let payload: unknown;
  try {
    payload = JSON.parse(data);
  } catch {
    return null;
  }

  switch (event) {
    case "meta":
      if (!isRecord(payload) || typeof payload.conversation_id !== "string") return null;
      return {
        type: "meta",
        conversationId: payload.conversation_id,
        cacheHit: payload.cache_hit === true,
      };
    case "token":
      if (!isRecord(payload) || typeof payload.text !== "string") return null;
      return { type: "token", text: payload.text };
    case "sources": {
      if (!Array.isArray(payload)) return null;
      const sources = payload.filter(
        (item): item is TaSource =>
          isRecord(item) &&
          typeof item.experiment_slug === "string" &&
          typeof item.heading === "string",
      );
      return { type: "sources", sources };
    }
    case "done":
      if (!isRecord(payload)) return null;
      return {
        type: "done",
        tokensIn: Number(payload.tokens_in) || 0,
        tokensOut: Number(payload.tokens_out) || 0,
      };
    case "error":
      if (!isRecord(payload)) return null;
      return {
        type: "error",
        code: typeof payload.code === "string" ? payload.code : "AI_UNAVAILABLE",
        fallbackHint:
          typeof payload.fallback_hint === "string" && payload.fallback_hint.trim() !== ""
            ? payload.fallback_hint
            : null,
      };
    default:
      return null;
  }
}

async function apiErrorFromResponse(res: Response): Promise<ApiError> {
  const traceHeader = res.headers.get("x-request-id") ?? undefined;
  const retryAfter = res.status === 429 ? parseRetryAfter(res.headers) : undefined;
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }

  if (
    isRecord(body) &&
    isRecord(body.error) &&
    typeof body.error.code === "string" &&
    typeof body.error.message === "string"
  ) {
    return new ApiError({
      status: res.status,
      code: body.error.code as ErrorCode,
      message: body.error.message,
      details: isRecord(body.error.details) ? body.error.details : {},
      traceId: (typeof body.error.trace_id === "string" && body.error.trace_id) || traceHeader,
      retryAfter,
    });
  }

  return new ApiError({
    status: res.status,
    code: "INTERNAL_ERROR",
    message: "예상하지 못한 응답을 받았어요.",
    traceId: traceHeader,
    retryAfter,
  });
}

function canceledError(): ApiError {
  return new ApiError({ status: 0, code: "CANCELED", message: "요청이 취소됐어요." });
}

function networkError(): ApiError {
  return new ApiError({ status: 0, code: "NETWORK_ERROR", message: "서버에 연결하지 못했어요." });
}

function isAbortError(err: unknown): boolean {
  return (
    (err instanceof DOMException && err.name === "AbortError") ||
    (err instanceof Error && err.name === "AbortError")
  );
}

export interface StreamTaChatOptions {
  signal?: AbortSignal;
  onEvent: (event: TaStreamEvent) => void;
  /** 테스트 주입용. 기본값은 `stores/auth`의 access 토큰. */
  getAccessToken?: () => string | null;
  /** 테스트 주입용. 기본값은 공용 `refreshAuthSession()`. */
  refreshSession?: () => Promise<{ access_token: string }>;
  fetchImpl?: typeof fetch;
}

export interface StreamTaChatResult {
  /** `done` 또는 `error`를 받고 끝났는지. false면 스트림이 중간에 끊긴 것이다. */
  terminated: boolean;
}

/**
 * `POST /api/v1/ta/chat`을 `fetch` + `ReadableStream`으로 읽는다(Bearer 인증 POST라 EventSource 불가).
 *
 * - 스트림 시작 전 401이면 `refreshAuthSession()`으로 한 번 갱신하고 다시 보낸다.
 * - 스트림 시작 전 HTTP 오류(400·401·403·404·429·503)는 `ApiError`로 던진다.
 * - 취소(`signal`)는 `ApiError(code="CANCELED")`, 스트림 전 연결 실패는 `NETWORK_ERROR`.
 * - 스트림 시작 뒤 끊기면 던지지 않고 `terminated: false`를 돌려준다.
 */
export async function streamTaChat(
  body: TaChatRequest,
  options: StreamTaChatOptions,
): Promise<StreamTaChatResult> {
  const fetchImpl = options.fetchImpl ?? globalThis.fetch.bind(globalThis);
  const getToken = options.getAccessToken ?? (() => useAuthStore().accessToken);
  const refresh = options.refreshSession ?? refreshAuthSession;
  const { signal } = options;

  async function send(token: string | null): Promise<Response> {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    };
    if (token) headers.Authorization = `Bearer ${token}`;
    try {
      return await fetchImpl(TA_CHAT_PATH, {
        method: "POST",
        headers,
        body: JSON.stringify(body),
        credentials: "same-origin",
        signal,
      });
    } catch (err) {
      if (signal?.aborted || isAbortError(err)) throw canceledError();
      throw networkError();
    }
  }

  let res = await send(getToken());

  if (res.status === 401) {
    const firstError = await apiErrorFromResponse(res);
    let nextToken: string;
    try {
      const session = await refresh();
      nextToken = session.access_token;
    } catch {
      throw firstError;
    }
    if (signal?.aborted) throw canceledError();
    res = await send(nextToken);
  }

  if (!res.ok) {
    throw await apiErrorFromResponse(res);
  }
  if (!res.body) {
    throw networkError();
  }

  let terminated = false;
  const parser = createSseParser(({ event, data }) => {
    if (terminated) return;
    const parsed = toTaStreamEvent(event, data);
    if (!parsed) return;
    if (parsed.type === "done" || parsed.type === "error") terminated = true;
    options.onEvent(parsed);
  });

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      parser.push(decoder.decode(value, { stream: true }));
      if (terminated) break;
    }
    if (!terminated) {
      parser.push(decoder.decode());
      parser.end();
    }
  } catch (err) {
    if (signal?.aborted || isAbortError(err)) throw canceledError();
    // 스트림 시작 뒤 연결이 끊기면 받은 데까지만 두고 "중간에 끊김"으로 돌려준다.
    return { terminated };
  } finally {
    if (terminated || signal?.aborted) {
      reader.cancel().catch(() => undefined);
    }
  }

  return { terminated };
}
