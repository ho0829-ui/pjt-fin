import { AxiosHeaders, type AxiosAdapter, type InternalAxiosRequestConfig } from "axios";
import { afterEach, describe, expect, it } from "vitest";

import {
  confirmPasswordReset,
  googleExchange,
  googleStart,
  login,
  requestPasswordReset,
  resendVerification,
  signup,
  verifyEmail,
} from "@/api/auth";
import { apiClient, type AuthSession } from "@/api/client";

const sampleSession: AuthSession = {
  access_token: "tok_test",
  token_type: "Bearer",
  expires_in: 900,
  user: {
    id: 1,
    email: "researcher@example.com",
    nickname: "연구원",
    role: "user",
    email_verified: false,
    auth_provider: "local",
    created_at: "2026-12-01T00:00:00Z",
  },
};

interface RecordedCall {
  method: string | undefined;
  url: string | undefined;
  body: unknown;
}

function parseBody(data: unknown): unknown {
  if (typeof data === "string") {
    try {
      return JSON.parse(data);
    } catch {
      return data;
    }
  }
  return data;
}

describe("auth API module", () => {
  const originalAdapter = apiClient.defaults.adapter;

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  function mockAdapter(
    handler: (
      call: RecordedCall,
      config: InternalAxiosRequestConfig,
    ) => { status: number; data: unknown },
  ): RecordedCall[] {
    const calls: RecordedCall[] = [];
    const adapter: AxiosAdapter = async (config) => {
      const call: RecordedCall = {
        method: config.method?.toUpperCase(),
        url: config.url,
        body: parseBody(config.data),
      };
      calls.push(call);
      const { status, data } = handler(call, config);
      return {
        status,
        statusText: String(status),
        data,
        headers: new AxiosHeaders(),
        config,
      };
    };
    apiClient.defaults.adapter = adapter;
    return calls;
  }

  it("calls POST /auth/login and returns unwrapped AuthSession", async () => {
    const calls = mockAdapter(() => ({ status: 200, data: { data: sampleSession, meta: {} } }));

    const session = await login({ email: "a@example.com", password: "Password1" });
    expect(session.access_token).toBe("tok_test");
    expect(calls).toEqual([
      {
        method: "POST",
        url: "/auth/login",
        body: { email: "a@example.com", password: "Password1" },
      },
    ]);
  });

  it("calls POST /auth/signup and returns unwrapped AuthSession", async () => {
    const calls = mockAdapter(() => ({ status: 201, data: { data: sampleSession, meta: {} } }));

    const session = await signup({
      email: "a@example.com",
      password: "Password1",
      nickname: "연구원",
    });
    expect(session.user.nickname).toBe("연구원");
    expect(calls).toEqual([
      {
        method: "POST",
        url: "/auth/signup",
        body: { email: "a@example.com", password: "Password1", nickname: "연구원" },
      },
    ]);
  });

  it("calls POST /auth/verify-email and POST /auth/verify-email/resend", async () => {
    const calls = mockAdapter((call) => {
      if (call.url === "/auth/verify-email") {
        return {
          status: 200,
          data: { data: { user: { ...sampleSession.user, email_verified: true } }, meta: {} },
        };
      }
      return { status: 202, data: { data: { accepted: true }, meta: {} } };
    });

    const verified = await verifyEmail("tok_verify");
    expect(verified.user.email_verified).toBe(true);

    const resent = await resendVerification("a@example.com");
    expect(resent.accepted).toBe(true);

    expect(calls).toEqual([
      { method: "POST", url: "/auth/verify-email", body: { token: "tok_verify" } },
      { method: "POST", url: "/auth/verify-email/resend", body: { email: "a@example.com" } },
    ]);
  });

  it("calls POST /auth/password/reset and POST /auth/password/reset/confirm", async () => {
    const calls = mockAdapter((call) => {
      if (call.url === "/auth/password/reset") {
        return { status: 202, data: { data: { accepted: true }, meta: {} } };
      }
      return { status: 200, data: { data: { reset: true }, meta: {} } };
    });

    const req = await requestPasswordReset("a@example.com");
    expect(req.accepted).toBe(true);

    const confirmed = await confirmPasswordReset("tok_reset", "NewPass123");
    expect(confirmed.reset).toBe(true);

    expect(calls).toEqual([
      { method: "POST", url: "/auth/password/reset", body: { email: "a@example.com" } },
      {
        method: "POST",
        url: "/auth/password/reset/confirm",
        body: { token: "tok_reset", new_password: "NewPass123" },
      },
    ]);
  });

  it("calls GET /auth/google/start and distinguishes 200 vs 201 on POST /auth/google", async () => {
    let googleStatus = 200;
    const calls = mockAdapter((call) => {
      if (call.url === "/auth/google/start") {
        return {
          status: 200,
          data: {
            data: { authorize_url: "https://accounts.google.com/o/oauth2/v2/auth?state=s1" },
            meta: {},
          },
        };
      }
      return { status: googleStatus, data: { data: sampleSession, meta: {} } };
    });

    const started = await googleStart();
    expect(started.authorize_url).toContain("https://accounts.google.com/");

    const existing = await googleExchange("code_1", "state_1");
    expect(existing).toEqual({ session: sampleSession, created: false });

    googleStatus = 201;
    const created = await googleExchange("code_2", "state_2");
    expect(created).toEqual({ session: sampleSession, created: true });

    expect(calls).toEqual([
      { method: "GET", url: "/auth/google/start", body: undefined },
      { method: "POST", url: "/auth/google", body: { code: "code_1", state: "state_1" } },
      { method: "POST", url: "/auth/google", body: { code: "code_2", state: "state_2" } },
    ]);
  });
});
