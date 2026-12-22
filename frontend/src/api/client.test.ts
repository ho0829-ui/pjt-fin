import {
  AxiosError,
  AxiosHeaders,
  CanceledError,
  type AxiosAdapter,
  type AxiosResponse,
} from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  createApiClient,
  DEFAULT_REFRESH_TIMEOUT_MS,
  fieldErrors,
  normalizeApiError,
  unwrap,
  type ApiRequestConfig,
  type AuthSession,
  type AuthUser,
} from "@/api";

const sampleUser: AuthUser = {
  id: 1,
  email: "researcher@example.com",
  nickname: "연구원",
  role: "user",
  email_verified: true,
  auth_provider: "local",
  created_at: "2026-12-01T00:00:00Z",
};

function makeSession(token: string): AuthSession {
  return {
    access_token: token,
    token_type: "Bearer",
    expires_in: 900,
    user: sampleUser,
  };
}

function makeResponse<T>(
  status: number,
  data: T,
  headers: Record<string, string> = {},
  config: Parameters<AxiosAdapter>[0] = { headers: new AxiosHeaders() },
): AxiosResponse<T> {
  return {
    status,
    statusText: String(status),
    data,
    headers: new AxiosHeaders(headers),
    config,
  };
}

function makeAxiosError(
  status: number,
  data: unknown,
  config: Parameters<AxiosAdapter>[0],
  headers: Record<string, string> = {},
): AxiosError {
  const response = makeResponse(status, data, headers, config);
  return new AxiosError("Request failed", "ERR_BAD_REQUEST", config, null, response);
}

describe("API client", () => {
  it("unwraps { data, meta } envelope and returns data: null for 204", async () => {
    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/campus/map") {
        return makeResponse(200, { data: { buildings: ["os"] }, meta: { version: 2 } }, {}, config);
      }
      return makeResponse(204, "", {}, config);
    };

    const { client } = createApiClient({ adapter });

    const ok = unwrap<{ buildings: string[] }>(await client.get("/campus/map"));
    expect(ok).toEqual({ data: { buildings: ["os"] }, meta: { version: 2 } });

    const empty = unwrap<null>(await client.delete("/posts/1/like"));
    expect(empty).toEqual({ data: null, meta: {} });
  });

  it("normalizes structured error response into ApiError with traceId fallback", async () => {
    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/body-trace") {
        throw makeAxiosError(
          400,
          {
            error: {
              code: "VALIDATION_FAILED",
              message: "입력값이 올바르지 않아요.",
              details: { email: ["형식이 올바르지 않아요."] },
              trace_id: "tr_body123",
            },
          },
          config,
          { "X-Request-ID": "tr_header999" },
        );
      }
      throw makeAxiosError(
        503,
        {
          error: {
            code: "SERVICE_UNAVAILABLE",
            message: "일시적으로 사용할 수 없어요.",
            details: {},
          },
        },
        config,
        { "X-Request-ID": "tr_from_header" },
      );
    };

    const { client } = createApiClient({ adapter });

    await expect(client.get("/body-trace")).rejects.toMatchObject({
      name: "ApiError",
      status: 400,
      code: "VALIDATION_FAILED",
      message: "입력값이 올바르지 않아요.",
      details: { email: ["형식이 올바르지 않아요."] },
      traceId: "tr_body123",
    });

    await expect(client.get("/header-trace")).rejects.toMatchObject({
      status: 503,
      code: "SERVICE_UNAVAILABLE",
      traceId: "tr_from_header",
    });
  });

  it("normalizes missing response to NETWORK_ERROR, HTML/unknown body to INTERNAL_ERROR, and 429 Retry-After", async () => {
    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/offline") {
        throw new AxiosError("Network Error", "ERR_NETWORK", config);
      }
      if (config.url === "/html") {
        throw makeAxiosError(502, "<html>Bad Gateway</html>", config, {
          "X-Request-ID": "tr_proxy502",
        });
      }
      throw makeAxiosError(
        429,
        {
          error: {
            code: "RATE_LIMITED",
            message: "요청이 너무 많아요.",
            details: {},
            trace_id: "tr_rl",
          },
        },
        config,
        { "Retry-After": "42" },
      );
    };

    const { client } = createApiClient({ adapter });

    await expect(client.get("/offline")).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
    });

    await expect(client.get("/html")).rejects.toMatchObject({
      status: 502,
      code: "INTERNAL_ERROR",
      traceId: "tr_proxy502",
    });

    await expect(client.get("/limited")).rejects.toMatchObject({
      status: 429,
      code: "RATE_LIMITED",
      retryAfter: 42,
    });
  });

  it("normalizes canceled requests into ApiError(CANCELED)", async () => {
    const adapter: AxiosAdapter = async (config) => {
      throw new CanceledError("canceled", config);
    };

    const { client } = createApiClient({ adapter });
    const controller = new AbortController();
    controller.abort();

    await expect(client.get("/cancel-me", { signal: controller.signal })).rejects.toMatchObject({
      name: "ApiError",
      status: 0,
      code: "CANCELED",
    });
  });

  it("returns ApiError(CANCELED) from normalizeApiError without throwing and maps non-axios errors to INTERNAL_ERROR", () => {
    const normalizedCancel = normalizeApiError(new CanceledError("aborted"));
    expect(normalizedCancel).toBeInstanceOf(ApiError);
    expect(normalizedCancel.code).toBe("CANCELED");
    expect(normalizedCancel.status).toBe(0);

    const unknownErr = normalizeApiError(new TypeError("unexpected"));
    expect(unknownErr).toBeInstanceOf(ApiError);
    expect(unknownErr.code).toBe("INTERNAL_ERROR");
  });

  it("does not clear auth session when a request is canceled", async () => {
    let accessToken: string | null = "active-token";
    const clear = vi.fn(() => {
      accessToken = null;
    });

    const adapter: AxiosAdapter = async (config) => {
      throw new CanceledError("canceled", config);
    };

    const { client } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession: () => {},
        clear,
      },
    });

    await expect(client.get("/cancel-me")).rejects.toMatchObject({
      code: "CANCELED",
    });
    expect(clear).not.toHaveBeenCalled();
    expect(accessToken).toBe("active-token");
  });

  it("extracts DRF validation details via fieldErrors()", () => {
    const err = new ApiError({
      status: 400,
      code: "VALIDATION_FAILED",
      message: "입력 오류",
      details: {
        nickname: ["2자 이상 입력하세요.", "사용할 수 없는 문자가 있어요."],
        non_field_errors: ["이메일과 비밀번호가 맞지 않아요."],
        config: { quantum: ["1 이상이어야 해요."] },
      },
    });

    expect(fieldErrors(err)).toEqual({
      nickname: ["2자 이상 입력하세요.", "사용할 수 없는 문자가 있어요."],
      non_field_errors: ["이메일과 비밀번호가 맞지 않아요."],
      "config.quantum": ["1 이상이어야 해요."],
    });
  });

  it("refreshes once on 401 AUTH_TOKEN_EXPIRED with default timeout and retries original request with new token", async () => {
    let accessToken: string | null = "expired-token";
    const setSession = vi.fn((session: AuthSession) => {
      accessToken = session.access_token;
    });
    const clear = vi.fn(() => {
      accessToken = null;
    });

    let refreshCount = 0;
    let meCalls = 0;
    let observedRefreshTimeout: number | undefined;

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        refreshCount += 1;
        observedRefreshTimeout = config.timeout;
        expect(AxiosHeaders.from(config.headers).get("Authorization")).toBeUndefined();
        return makeResponse(200, { data: makeSession("fresh-token"), meta: {} }, {}, config);
      }

      meCalls += 1;
      const authHeader = AxiosHeaders.from(config.headers).get("Authorization");
      if (authHeader === "Bearer expired-token") {
        throw makeAxiosError(
          401,
          {
            error: {
              code: "AUTH_TOKEN_EXPIRED",
              message: "로그인이 만료되었어요.",
              details: {},
              trace_id: "tr_exp",
            },
          },
          config,
        );
      }

      expect(authHeader).toBe("Bearer fresh-token");
      return makeResponse(200, { data: { ok: true }, meta: {} }, {}, config);
    };

    const { client } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession,
        clear,
      },
    });

    const result = unwrap<{ ok: boolean }>(await client.get("/me"));
    expect(result.data).toEqual({ ok: true });
    expect(refreshCount).toBe(1);
    expect(observedRefreshTimeout).toBe(DEFAULT_REFRESH_TIMEOUT_MS);
    expect(meCalls).toBe(2);
    expect(setSession).toHaveBeenCalledTimes(1);
    expect(clear).not.toHaveBeenCalled();
  });

  it("proceeds with waiting public GET unauthenticated and clears auth when refresh times out", async () => {
    let accessToken: string | null = "stale-token";
    const clear = vi.fn(() => {
      accessToken = null;
    });
    const seenAuthHeaders: Array<string | undefined> = [];

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        // 응답하지 않는 서버 시뮬레이션 (timeout으로 종료돼야 한다)
        return new Promise((_resolve, reject) => {
          config.signal?.addEventListener?.("abort", () => {
            reject(new CanceledError("aborted", config));
          });
        });
      }

      const authHeader = AxiosHeaders.from(config.headers).get("Authorization");
      seenAuthHeaders.push(typeof authHeader === "string" ? authHeader : undefined);
      return makeResponse(200, { data: { buildings: ["os"] }, meta: {} }, {}, config);
    };

    const { client, refreshSession } = createApiClient({
      adapter,
      refreshTimeoutMs: 25,
      auth: {
        getAccessToken: () => accessToken,
        setSession: (session) => {
          accessToken = session.access_token;
        },
        clear,
      },
    });

    const refreshPromise = refreshSession().catch((err: unknown) => err);
    const publicGetPromise = client.get("/campus/map");

    const [refreshResult, publicRes] = await Promise.all([refreshPromise, publicGetPromise]);
    expect(refreshResult).toBeInstanceOf(ApiError);
    expect(refreshResult).toMatchObject({ status: 0, code: "NETWORK_ERROR" });
    expect(clear).toHaveBeenCalled();
    expect(accessToken).toBeNull();
    expect(unwrap<{ buildings: string[] }>(publicRes).data).toEqual({ buildings: ["os"] });
    expect(seenAuthHeaders).toEqual([undefined]);
  });

  it("propagates 409 NICKNAME_TAKEN from retry after successful refresh without clearing session", async () => {
    let accessToken: string | null = "expired-token";
    const setSession = vi.fn((session: AuthSession) => {
      accessToken = session.access_token;
    });
    const clear = vi.fn(() => {
      accessToken = null;
    });

    let refreshCount = 0;

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        refreshCount += 1;
        return makeResponse(200, { data: makeSession("fresh-token"), meta: {} }, {}, config);
      }

      const authHeader = AxiosHeaders.from(config.headers).get("Authorization");
      if (authHeader === "Bearer expired-token") {
        throw makeAxiosError(
          401,
          {
            error: {
              code: "AUTH_TOKEN_EXPIRED",
              message: "로그인이 만료되었어요.",
              details: {},
              trace_id: "tr_exp_409",
            },
          },
          config,
        );
      }

      throw makeAxiosError(
        409,
        {
          error: {
            code: "NICKNAME_TAKEN",
            message: "이미 사용 중인 닉네임이에요.",
            details: { nickname: ["이미 사용 중이에요."] },
            trace_id: "tr_conflict",
          },
        },
        config,
      );
    };

    const { client } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession,
        clear,
      },
    });

    await expect(client.patch("/me", { nickname: "중복닉" })).rejects.toMatchObject({
      status: 409,
      code: "NICKNAME_TAKEN",
      message: "이미 사용 중인 닉네임이에요.",
      traceId: "tr_conflict",
    });

    expect(refreshCount).toBe(1);
    expect(clear).not.toHaveBeenCalled();
    expect(accessToken).toBe("fresh-token");
  });

  it("propagates NETWORK_ERROR from retry after successful refresh without clearing session", async () => {
    let accessToken: string | null = "expired-token";
    const clear = vi.fn(() => {
      accessToken = null;
    });

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        return makeResponse(200, { data: makeSession("fresh-token"), meta: {} }, {}, config);
      }

      const authHeader = AxiosHeaders.from(config.headers).get("Authorization");
      if (authHeader === "Bearer expired-token") {
        throw makeAxiosError(
          401,
          {
            error: {
              code: "AUTH_TOKEN_EXPIRED",
              message: "만료",
              details: {},
              trace_id: "tr_exp_net",
            },
          },
          config,
        );
      }

      throw new AxiosError("Network Error", "ERR_NETWORK", config);
    };

    const { client } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession: (session) => {
          accessToken = session.access_token;
        },
        clear,
      },
    });

    await expect(client.get("/me")).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
    });

    expect(clear).not.toHaveBeenCalled();
    expect(accessToken).toBe("fresh-token");
  });

  it("deduplicates concurrent refresh calls when two requests expire simultaneously", async () => {
    let accessToken: string | null = "expired-token";
    let refreshCount = 0;

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        refreshCount += 1;
        await new Promise((resolve) => setTimeout(resolve, 15));
        return makeResponse(200, { data: makeSession("new-shared-token"), meta: {} }, {}, config);
      }

      const authHeader = AxiosHeaders.from(config.headers).get("Authorization");
      if (authHeader === "Bearer expired-token") {
        throw makeAxiosError(
          401,
          {
            error: {
              code: "AUTH_TOKEN_EXPIRED",
              message: "만료",
              details: {},
              trace_id: "tr_exp_2",
            },
          },
          config,
        );
      }

      return makeResponse(200, { data: { path: config.url }, meta: {} }, {}, config);
    };

    const { client } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession: (session) => {
          accessToken = session.access_token;
        },
        clear: () => {
          accessToken = null;
        },
      },
    });

    const [first, second] = await Promise.all([client.get("/me/lab"), client.get("/me/progress")]);

    expect(refreshCount).toBe(1);
    expect(unwrap(first).data).toEqual({ path: "/me/lab" });
    expect(unwrap(second).data).toEqual({ path: "/me/progress" });
  });

  it("retries directly with current token without extra refresh when another request already refreshed", async () => {
    let accessToken: string | null = "expired-token";
    let refreshCount = 0;

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        refreshCount += 1;
        return makeResponse(200, { data: makeSession("already-fresh"), meta: {} }, {}, config);
      }

      const authHeader = AxiosHeaders.from(config.headers).get("Authorization");
      if (authHeader === "Bearer expired-token") {
        if (config.url === "/slow-401") {
          await new Promise((resolve) => setTimeout(resolve, 25));
        }
        throw makeAxiosError(
          401,
          {
            error: {
              code: "AUTH_TOKEN_EXPIRED",
              message: "만료",
              details: {},
              trace_id: "tr_staggered",
            },
          },
          config,
        );
      }

      expect(authHeader).toBe("Bearer already-fresh");
      return makeResponse(200, { data: { url: config.url }, meta: {} }, {}, config);
    };

    const { client } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession: (session) => {
          accessToken = session.access_token;
        },
        clear: () => {
          accessToken = null;
        },
      },
    });

    const [fast, slow] = await Promise.all([client.get("/fast-401"), client.get("/slow-401")]);

    expect(refreshCount).toBe(1);
    expect(unwrap(fast).data).toEqual({ url: "/fast-401" });
    expect(unwrap(slow).data).toEqual({ url: "/slow-401" });
  });

  it("waits for an in-flight refresh on both normal GET and _skipAuthRefresh requests (such as logout)", async () => {
    let accessToken: string | null = null;
    const order: string[] = [];
    const seenHeaders: Record<string, string | undefined> = {};

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        order.push("refresh:start");
        await new Promise((resolve) => setTimeout(resolve, 20));
        order.push("refresh:end");
        return makeResponse(200, { data: makeSession("restored-token"), meta: {} }, {}, config);
      }

      order.push(`req:${config.url}`);
      const authHeader = AxiosHeaders.from(config.headers).get("Authorization");
      seenHeaders[config.url ?? ""] = typeof authHeader === "string" ? authHeader : undefined;
      return makeResponse(200, { data: { ok: true }, meta: {} }, {}, config);
    };

    const { client, refreshSession } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession: (session) => {
          accessToken = session.access_token;
        },
        clear: () => {
          accessToken = null;
        },
      },
    });

    const refreshPromise = refreshSession();
    const getPromise = client.get("/me/lab");
    const logoutPromise = client.post("/auth/logout", undefined, {
      _skipAuthRefresh: true,
    } as Partial<ApiRequestConfig>);

    const [, getRes] = await Promise.all([refreshPromise, getPromise, logoutPromise]);
    expect(unwrap<{ ok: boolean }>(getRes).data).toEqual({ ok: true });
    expect(seenHeaders["/me/lab"]).toBe("Bearer restored-token");
    expect(order.indexOf("refresh:end")).toBeLessThan(order.indexOf("req:/auth/logout"));
  });

  it("clears auth store and throws original error when refresh fails", async () => {
    let accessToken: string | null = "expired-token";
    const clear = vi.fn(() => {
      accessToken = null;
    });
    let refreshCalls = 0;

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        refreshCalls += 1;
        throw makeAxiosError(
          401,
          {
            error: {
              code: "AUTH_TOKEN_EXPIRED",
              message: "refresh 만료",
              details: {},
              trace_id: "tr_refresh_fail",
            },
          },
          config,
        );
      }

      throw makeAxiosError(
        401,
        {
          error: {
            code: "AUTH_TOKEN_EXPIRED",
            message: "원래 요청 만료",
            details: {},
            trace_id: "tr_origin",
          },
        },
        config,
      );
    };

    const { client } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession: () => {},
        clear,
      },
    });

    await expect(client.get("/me")).rejects.toMatchObject({
      status: 401,
      code: "AUTH_TOKEN_EXPIRED",
      message: "원래 요청 만료",
      traceId: "tr_origin",
    });

    expect(refreshCalls).toBe(1);
    expect(clear).toHaveBeenCalled();
    expect(accessToken).toBeNull();
  });

  it("keeps the new session when a late 401 from the previous user ends in a failed refresh", async () => {
    let accessToken: string | null = "token-a";
    const clear = vi.fn(() => {
      accessToken = null;
    });
    let failLateRequest!: () => void;
    const lateRequest = new Promise<void>((resolve) => {
      failLateRequest = resolve;
    });
    let failRefresh!: () => void;
    const refreshResponse = new Promise<void>((resolve) => {
      failRefresh = resolve;
    });
    let refreshCalls = 0;

    const adapter: AxiosAdapter = async (config) => {
      const isRefresh = config.url === "/auth/token/refresh";
      if (isRefresh) refreshCalls += 1;
      await (isRefresh ? refreshResponse : lateRequest);
      throw makeAxiosError(
        401,
        {
          error: {
            code: "AUTH_TOKEN_EXPIRED",
            message: isRefresh ? "refresh 만료" : "원래 요청 만료",
            details: {},
            trace_id: "tr_late",
          },
        },
        config,
      );
    };

    const { client } = createApiClient({
      adapter,
      auth: {
        getAccessToken: () => accessToken,
        setSession: () => {},
        clear,
      },
    });

    // A의 요청이 가 있는 동안 로그아웃하고, B의 로그인 응답을 기다리는 사이 A의 401이 도착한다.
    const lateResult = client.get("/me/lab").catch((err: unknown) => err);
    await new Promise((resolve) => setTimeout(resolve, 0));
    accessToken = null;
    failLateRequest();
    await vi.waitFor(() => expect(refreshCalls).toBe(1));

    accessToken = "token-b";
    failRefresh();

    expect(await lateResult).toMatchObject({ status: 401, message: "원래 요청 만료" });
    expect(clear).not.toHaveBeenCalled();
    expect(accessToken).toBe("token-b");
  });

  it("does not attempt refresh on 401 AUTH_REQUIRED", async () => {
    let refreshCalls = 0;

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        refreshCalls += 1;
        return makeResponse(200, { data: makeSession("unused"), meta: {} }, {}, config);
      }

      throw makeAxiosError(
        401,
        {
          error: {
            code: "AUTH_REQUIRED",
            message: "로그인이 필요해요.",
            details: {},
            trace_id: "tr_req",
          },
        },
        config,
      );
    };

    const { client } = createApiClient({ adapter });

    await expect(client.get("/me")).rejects.toMatchObject({
      status: 401,
      code: "AUTH_REQUIRED",
    });
    expect(refreshCalls).toBe(0);
  });
});

describe("refreshSession transport", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  // 어댑터를 주입하지 않고 실제 axios 전송 경로를 태운다.
  function setup(fetchImpl: (request: Request) => Promise<Response>, refreshTimeoutMs?: number) {
    const fetchMock = vi.fn((input: RequestInfo | URL) => fetchImpl(input as Request));
    vi.stubGlobal("fetch", fetchMock);
    const setSession = vi.fn();
    const clear = vi.fn();
    const bundle = createApiClient({
      baseURL: "http://localhost/api/v1",
      refreshTimeoutMs,
      auth: { getAccessToken: () => null, setSession, clear },
    });
    return { ...bundle, fetchMock, setSession, clear };
  }

  function errorResponse(status: number, code: string, headers: Record<string, string> = {}) {
    return new Response(JSON.stringify({ error: { code, message: code, details: {} } }), {
      status,
      headers: { "Content-Type": "application/json", ...headers },
    });
  }

  it("sends refresh as a keepalive fetch with cookies so a reload cannot drop the rotated cookie", async () => {
    const { refreshSession, fetchMock, setSession, clear } = setup(async () =>
      Response.json({ data: makeSession("fresh-token"), meta: {} }),
    );

    const [first, second] = await Promise.all([refreshSession(), refreshSession()]);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const request = fetchMock.mock.calls[0]?.[0] as Request;
    expect(request.url).toBe("http://localhost/api/v1/auth/token/refresh");
    expect(request.method).toBe("POST");
    expect(request.keepalive).toBe(true);
    expect(request.credentials).toBe("include");
    expect(first).toEqual(makeSession("fresh-token"));
    expect(second).toBe(first);
    expect(setSession).toHaveBeenCalledTimes(1);
    expect(clear).not.toHaveBeenCalled();
  });

  it.each([
    [401, "AUTH_REQUIRED", {}, undefined],
    [403, "FORBIDDEN", {}, undefined],
    [429, "RATE_LIMITED", { "Retry-After": "7" }, 7],
  ])("normalizes a %i refresh response and clears the session", async (...args) => {
    const [status, code, headers, retryAfter] = args;
    const { refreshSession, setSession, clear } = setup(async () =>
      errorResponse(status, code, headers as Record<string, string>),
    );

    const err: unknown = await refreshSession().catch((e: unknown) => e);

    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status, code });
    expect((err as ApiError).retryAfter).toBe(retryAfter);
    expect(setSession).not.toHaveBeenCalled();
    expect(clear).toHaveBeenCalledTimes(1);
  });

  it("maps a failed fetch to NETWORK_ERROR and allows the next refresh", async () => {
    let calls = 0;
    const { refreshSession, clear } = setup(async () => {
      calls += 1;
      if (calls === 1) throw new TypeError("Failed to fetch");
      return Response.json({ data: makeSession("second-try"), meta: {} });
    });

    await expect(refreshSession()).rejects.toMatchObject({ status: 0, code: "NETWORK_ERROR" });
    expect(clear).toHaveBeenCalledTimes(1);
    await expect(refreshSession()).resolves.toMatchObject({ access_token: "second-try" });
  });

  it("aborts the fetch and rejects with NETWORK_ERROR when the server never answers", async () => {
    let aborted = false;
    const { refreshSession, clear } = setup(
      (request) =>
        new Promise((_resolve, reject) => {
          request.signal.addEventListener("abort", () => {
            aborted = true;
            reject(new DOMException("aborted", "AbortError"));
          });
        }),
      25,
    );

    await expect(refreshSession()).rejects.toMatchObject({ status: 0, code: "NETWORK_ERROR" });
    await vi.waitFor(() => expect(aborted).toBe(true));
    expect(clear).toHaveBeenCalledTimes(1);
  });
});
