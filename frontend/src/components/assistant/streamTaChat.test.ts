import { describe, expect, it, vi } from "vitest";

import { streamTaChat, toTaStreamEvent, type TaStreamEvent } from "@/api/assistant";
import { ApiError } from "@/api/errors";

import {
  controlledSseResponse,
  jsonErrorResponse,
  recordRequest,
  sseEvent,
  sseResponse,
  type RecordedRequest,
} from "./testing";

const BODY = {
  experiment_slug: "cpu-scheduling",
  conversation_id: null,
  message: "왜 RR이 느려?",
  hint_level: 1 as const,
};

function okStream(): Response {
  return sseResponse([
    sseEvent("meta", { conversation_id: "c-1", cache_hit: false }),
    sseEvent("token", { text: "생각" }),
    sseEvent("token", { text: "해 볼까요?" }),
    sseEvent("sources", [{ experiment_slug: "cpu-scheduling", heading: "RR" }]),
    sseEvent("done", { tokens_in: 10, tokens_out: 3 }),
  ]);
}

describe("streamTaChat", () => {
  it("Bearer 토큰으로 POST하고 meta → token → sources → done을 순서대로 전달한다", async () => {
    const requests: RecordedRequest[] = [];
    const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      requests.push(recordRequest(input, init));
      return okStream();
    });
    const events: TaStreamEvent[] = [];

    const result = await streamTaChat(BODY, {
      onEvent: (e) => events.push(e),
      getAccessToken: () => "tok-1",
      refreshSession: vi.fn(),
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });

    expect(result.terminated).toBe(true);
    expect(requests).toHaveLength(1);
    expect(requests[0]!.url).toBe("/api/v1/ta/chat");
    expect(requests[0]!.headers.Authorization).toBe("Bearer tok-1");
    expect(requests[0]!.headers.Accept).toBe("text/event-stream");
    expect(requests[0]!.body).toEqual(BODY);
    expect(events).toEqual([
      { type: "meta", conversationId: "c-1", cacheHit: false },
      { type: "token", text: "생각" },
      { type: "token", text: "해 볼까요?" },
      { type: "sources", sources: [{ experiment_slug: "cpu-scheduling", heading: "RR" }] },
      { type: "done", tokensIn: 10, tokensOut: 3 },
    ]);
  });

  it("UTF-8 글자가 바이트 청크 경계에서 잘려도 온전히 디코딩한다", async () => {
    const bytes = new TextEncoder().encode(
      sseEvent("token", { text: "한글" }) + sseEvent("done", { tokens_in: 0, tokens_out: 0 }),
    );
    const cut = bytes.indexOf(0xed) + 1; // "한"(ED 95 9C)의 첫 바이트 뒤에서 자른다
    const fetchImpl = vi.fn(async () => sseResponse([bytes.slice(0, cut), bytes.slice(cut)]));
    const events: TaStreamEvent[] = [];

    await streamTaChat(BODY, {
      onEvent: (e) => events.push(e),
      getAccessToken: () => "t",
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });

    expect(events[0]).toEqual({ type: "token", text: "한글" });
  });

  it("스트림 전 401이면 세션을 한 번 갱신하고 새 토큰으로 다시 보낸다", async () => {
    const requests: RecordedRequest[] = [];
    const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      requests.push(recordRequest(input, init));
      return requests.length === 1
        ? jsonErrorResponse(401, "AUTH_TOKEN_EXPIRED", "만료")
        : okStream();
    });
    const refreshSession = vi.fn(async () => ({ access_token: "tok-2" }));
    const events: TaStreamEvent[] = [];

    await streamTaChat(BODY, {
      onEvent: (e) => events.push(e),
      getAccessToken: () => "tok-1",
      refreshSession,
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });

    expect(refreshSession).toHaveBeenCalledTimes(1);
    expect(requests.map((r) => r.headers.Authorization)).toEqual(["Bearer tok-1", "Bearer tok-2"]);
    expect(events.at(-1)).toEqual({ type: "done", tokensIn: 10, tokensOut: 3 });
  });

  it("갱신에 실패하거나 갱신 뒤에도 401이면 더 시도하지 않고 401 ApiError를 던진다", async () => {
    const fetchImpl = vi.fn(async () => jsonErrorResponse(401, "AUTH_REQUIRED", "로그인 필요"));

    await expect(
      streamTaChat(BODY, {
        onEvent: () => {},
        getAccessToken: () => null,
        refreshSession: vi.fn(async () => {
          throw new Error("refresh failed");
        }),
        fetchImpl: fetchImpl as unknown as typeof fetch,
      }),
    ).rejects.toMatchObject({ status: 401, code: "AUTH_REQUIRED" });
    expect(fetchImpl).toHaveBeenCalledTimes(1);

    const twice = vi.fn(async () => jsonErrorResponse(401, "AUTH_TOKEN_EXPIRED"));
    await expect(
      streamTaChat(BODY, {
        onEvent: () => {},
        getAccessToken: () => "old",
        refreshSession: vi.fn(async () => ({ access_token: "new" })),
        fetchImpl: twice as unknown as typeof fetch,
      }),
    ).rejects.toMatchObject({ status: 401 });
    expect(twice).toHaveBeenCalledTimes(2);
  });

  it.each([
    [400, "VALIDATION_FAILED", {}],
    [403, "GUEST_NOT_ALLOWED", {}],
    [403, "EMAIL_NOT_VERIFIED", {}],
    [404, "NOT_FOUND", {}],
    [429, "RATE_LIMITED", { "Retry-After": "12" }],
    [503, "AI_UNAVAILABLE", {}],
  ])("스트림 전 HTTP %i %s를 ApiError로 정규화한다", async (status, code, headers) => {
    const fetchImpl = vi.fn(async () => jsonErrorResponse(status, code, "msg", headers));
    const refreshSession = vi.fn();

    const err = await streamTaChat(BODY, {
      onEvent: () => {},
      getAccessToken: () => "t",
      refreshSession,
      fetchImpl: fetchImpl as unknown as typeof fetch,
    }).catch((e: unknown) => e);

    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status, code, message: "msg", traceId: "trace-test" });
    if (status === 429) expect((err as ApiError).retryAfter).toBe(12);
    expect(refreshSession).not.toHaveBeenCalled();
  });

  it("JSON이 아닌 오류 본문은 INTERNAL_ERROR, 연결 실패는 NETWORK_ERROR다", async () => {
    const html = vi.fn(async () => new Response("<html>502</html>", { status: 502 }));
    await expect(
      streamTaChat(BODY, {
        onEvent: () => {},
        getAccessToken: () => "t",
        fetchImpl: html as unknown as typeof fetch,
      }),
    ).rejects.toMatchObject({ status: 502, code: "INTERNAL_ERROR" });

    const down = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    await expect(
      streamTaChat(BODY, {
        onEvent: () => {},
        getAccessToken: () => "t",
        fetchImpl: down as unknown as typeof fetch,
      }),
    ).rejects.toMatchObject({ status: 0, code: "NETWORK_ERROR" });
  });

  it("AbortController로 끊으면 CANCELED를 던지고 이후 조각은 전달하지 않는다", async () => {
    const controller = new AbortController();
    let sse: ReturnType<typeof controlledSseResponse> | null = null;
    const fetchImpl = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      sse = controlledSseResponse(init?.signal);
      return sse.response;
    });
    const events: TaStreamEvent[] = [];

    const promise = streamTaChat(BODY, {
      signal: controller.signal,
      onEvent: (e) => events.push(e),
      getAccessToken: () => "t",
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });
    await vi.waitFor(() => expect(sse).not.toBeNull());
    sse!.push(sseEvent("meta", { conversation_id: "c", cache_hit: false }));
    sse!.push(sseEvent("token", { text: "부분" }));
    await vi.waitFor(() => expect(events).toHaveLength(2));

    controller.abort();
    await expect(promise).rejects.toMatchObject({ code: "CANCELED" });
    sse!.push(sseEvent("token", { text: "늦은 조각" }));
    expect(events).toHaveLength(2);
  });

  it("스트림 시작 뒤 연결이 끊기면 던지지 않고 terminated=false를 돌려준다", async () => {
    let sse: ReturnType<typeof controlledSseResponse> | null = null;
    const fetchImpl = vi.fn(async (_i: RequestInfo | URL, init?: RequestInit) => {
      sse = controlledSseResponse(init?.signal);
      return sse.response;
    });
    const events: TaStreamEvent[] = [];
    const promise = streamTaChat(BODY, {
      onEvent: (e) => events.push(e),
      getAccessToken: () => "t",
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });
    await vi.waitFor(() => expect(sse).not.toBeNull());
    sse!.push(sseEvent("token", { text: "반쯤" }));
    await vi.waitFor(() => expect(events).toHaveLength(1));
    sse!.fail();

    await expect(promise).resolves.toEqual({ terminated: false });
  });
});

describe("toTaStreamEvent", () => {
  it("모르는 이벤트·깨진 JSON·잘못된 모양은 null이다", () => {
    expect(toTaStreamEvent("ping", "{}")).toBeNull();
    expect(toTaStreamEvent("token", "{not json")).toBeNull();
    expect(toTaStreamEvent("token", '{"text":1}')).toBeNull();
    expect(toTaStreamEvent("meta", "{}")).toBeNull();
    expect(toTaStreamEvent("sources", "{}")).toBeNull();
  });

  it("error 이벤트의 빈 fallback_hint는 null로 바꾼다", () => {
    expect(toTaStreamEvent("error", '{"code":"AI_BUDGET_EXCEEDED","fallback_hint":""}')).toEqual({
      type: "error",
      code: "AI_BUDGET_EXCEEDED",
      fallbackHint: null,
    });
    expect(
      toTaStreamEvent("error", '{"code":"AI_UNAVAILABLE","fallback_hint":"큐를 봐요"}'),
    ).toEqual({ type: "error", code: "AI_UNAVAILABLE", fallbackHint: "큐를 봐요" });
  });
});
