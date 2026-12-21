/**
 * 조교 채팅 테스트 도우미(테스트에서만 import한다).
 * `fetch` 대역으로 SSE 응답·JSON 오류 응답·조금씩 흘려보내는 스트림을 만든다.
 */
export function sseEvent(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

function abortError(): Error {
  const err = new Error("The operation was aborted.");
  err.name = "AbortError";
  return err;
}

export function sseResponse(chunks: Array<string | Uint8Array>): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(typeof chunk === "string" ? encoder.encode(chunk) : chunk);
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream; charset=utf-8" },
  });
}

export function jsonErrorResponse(
  status: number,
  code: string,
  message = "error",
  headers: Record<string, string> = {},
): Response {
  return new Response(
    JSON.stringify({ error: { code, message, details: {}, trace_id: "trace-test" } }),
    { status, headers: { "Content-Type": "application/json", ...headers } },
  );
}

export interface ControlledSse {
  response: Response;
  push: (chunk: string) => void;
  close: () => void;
  fail: () => void;
}

/** 테스트가 직접 조각을 흘려보내는 SSE 응답. `signal`이 끊기면 읽기가 AbortError로 끝난다. */
export function controlledSseResponse(signal?: AbortSignal | null): ControlledSse {
  const encoder = new TextEncoder();
  let ctrl!: ReadableStreamDefaultController<Uint8Array>;
  let closed = false;
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      ctrl = controller;
    },
  });
  signal?.addEventListener("abort", () => {
    if (!closed) {
      closed = true;
      ctrl.error(abortError());
    }
  });
  return {
    response: new Response(stream, {
      status: 200,
      headers: { "Content-Type": "text/event-stream; charset=utf-8" },
    }),
    push(chunk) {
      if (!closed) ctrl.enqueue(encoder.encode(chunk));
    },
    close() {
      if (!closed) {
        closed = true;
        ctrl.close();
      }
    },
    fail() {
      if (!closed) {
        closed = true;
        ctrl.error(new TypeError("network error"));
      }
    },
  };
}

export interface RecordedRequest {
  url: string;
  headers: Record<string, string>;
  body: Record<string, unknown>;
  signal: AbortSignal | null;
}

export function recordRequest(input: RequestInfo | URL, init?: RequestInit): RecordedRequest {
  const headers: Record<string, string> = {};
  const raw = init?.headers;
  if (raw && typeof raw === "object" && !Array.isArray(raw) && !(raw instanceof Headers)) {
    Object.assign(headers, raw as Record<string, string>);
  }
  return {
    url: String(input),
    headers,
    body: typeof init?.body === "string" ? (JSON.parse(init.body) as Record<string, unknown>) : {},
    signal: init?.signal ?? null,
  };
}
