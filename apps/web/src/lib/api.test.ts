import { ApiError, request, unwrap } from "./api";

const res = (status: number, headers: Record<string, string> = {}) =>
  new Response(status === 204 ? null : "{}", { status, headers });

function caught(fn: () => unknown): ApiError {
  try {
    fn();
  } catch (e) {
    if (e instanceof ApiError) return e;
    throw e;
  }
  throw new Error("ApiError가 나지 않았다");
}

describe("unwrap", () => {
  it("성공 본문을 돌려준다", () => {
    expect(unwrap({ data: { ok: 1 }, response: res(200) })).toEqual({ ok: 1 });
  });

  it("204 성공은 에러가 아니라 undefined", () => {
    expect(unwrap({ data: undefined, response: res(204) })).toBeUndefined();
  });

  it("Content-Length: 0인 200도 성공", () => {
    expect(
      unwrap({ data: undefined, response: res(200, { "Content-Length": "0" }) }),
    ).toBeUndefined();
  });

  it("표준 에러 본문을 ApiError로", () => {
    const e = caught(() =>
      unwrap({
        error: {
          error: { code: "NOT_FOUND", message: "없음", details: { a: 1 }, trace_id: "t-1" },
        },
        response: res(404),
      }),
    );
    expect(e).toMatchObject({ status: 404, code: "NOT_FOUND", traceId: "t-1", details: { a: 1 } });
  });

  it.each([
    ["error: null", { error: null }],
    ["code 없음", { error: { detail: "x" } }],
    ["message가 문자열 아님", { error: { code: "X", message: 1 } }],
    ["본문 없음", undefined],
  ])("비표준 에러(%s)는 TypeError 없이 UNKNOWN", (_, body) => {
    const e = caught(() => unwrap({ error: body, response: res(500) }));
    expect(e).toMatchObject({ status: 500, code: "UNKNOWN" });
  });

  it("Retry-After(초)를 retryAfter로 담는다 — 423 잠금", () => {
    const e = caught(() =>
      unwrap({
        error: { error: { code: "ACCOUNT_LOCKED", message: "잠김", details: {}, trace_id: "t" } },
        response: res(423, { "Retry-After": "900" }),
      }),
    );
    expect(e.retryAfter).toBe(900);
  });

  it.each([
    ["없음", {}, undefined],
    ["숫자 아님", { "Retry-After": "soon" }, undefined],
    ["음수", { "Retry-After": "-1" }, undefined],
  ])("Retry-After %s → undefined", (_, headers, expected) => {
    const e = caught(() => unwrap({ error: undefined, response: res(429, headers) }));
    expect(e.retryAfter).toBe(expected);
  });
});

describe("request", () => {
  it("fetch 실패는 NETWORK_ERROR", async () => {
    await expect(
      request(() => Promise.reject(new TypeError("Failed to fetch"))),
    ).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
    });
  });

  it("취소(AbortError)는 그대로 다시 던진다", async () => {
    const abort = new DOMException("aborted", "AbortError");
    await expect(request(() => Promise.reject(abort))).rejects.toBe(abort);
  });
});
