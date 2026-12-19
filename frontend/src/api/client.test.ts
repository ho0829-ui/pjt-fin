import { AxiosError, AxiosHeaders, type AxiosAdapter, type AxiosResponse } from "axios";
import { describe, expect, it, vi } from "vitest";

import {
  ApiError,
  createApiClient,
  fieldErrors,
  unwrap,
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

  it("refreshes once on 401 AUTH_TOKEN_EXPIRED and retries original request with new token", async () => {
    let accessToken: string | null = "expired-token";
    const setSession = vi.fn((session: AuthSession) => {
      accessToken = session.access_token;
    });
    const clear = vi.fn(() => {
      accessToken = null;
    });

    let refreshCount = 0;
    let meCalls = 0;

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        refreshCount += 1;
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
    expect(meCalls).toBe(2);
    expect(setSession).toHaveBeenCalledTimes(1);
    expect(clear).not.toHaveBeenCalled();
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
