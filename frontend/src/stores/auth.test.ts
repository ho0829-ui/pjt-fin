import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { apiClient, type AuthSession } from "@/api/client";
import { useAuthStore } from "@/stores/auth";

const sampleSession: AuthSession = {
  access_token: "memory-only-token",
  token_type: "Bearer",
  expires_in: 900,
  user: {
    id: 7,
    email: "user@example.com",
    nickname: "테스터",
    role: "user",
    email_verified: true,
    auth_provider: "local",
    created_at: "2026-12-01T00:00:00Z",
  },
};

describe("useAuthStore", () => {
  const originalAdapter = apiClient.defaults.adapter;

  beforeEach(() => {
    setActivePinia(createPinia());
    window.localStorage.clear();
    window.sessionStorage.clear();
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  it("keeps access token in memory only (never localStorage or sessionStorage)", () => {
    const store = useAuthStore();
    store.setSession(sampleSession);

    expect(store.accessToken).toBe("memory-only-token");
    expect(store.me?.nickname).toBe("테스터");
    expect(store.isAuthenticated).toBe(true);
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);

    store.clear();
    expect(store.accessToken).toBeNull();
    expect(store.me).toBeNull();
    expect(store.isAuthenticated).toBe(false);
  });

  it("restores session via refresh() and falls back to logged-out quietly when refresh fails", async () => {
    let shouldSucceed = true;
    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh" && shouldSucceed) {
        return {
          status: 200,
          statusText: "OK",
          data: { data: sampleSession, meta: {} },
          headers: new AxiosHeaders(),
          config,
        };
      }
      throw new AxiosError("Unauthorized", "ERR_BAD_REQUEST", config, null, {
        status: 401,
        statusText: "Unauthorized",
        data: {
          error: {
            code: "AUTH_REQUIRED",
            message: "세션이 없어요.",
            details: {},
            trace_id: "tr_none",
          },
        },
        headers: new AxiosHeaders(),
        config,
      });
    };

    apiClient.defaults.adapter = adapter;

    const store = useAuthStore();
    const ok = await store.restoreSession();
    expect(ok).toBe(true);
    expect(store.isAuthenticated).toBe(true);
    expect(store.initialized).toBe(true);

    shouldSucceed = false;
    const failed = await store.restoreSession();
    expect(failed).toBe(false);
    expect(store.isAuthenticated).toBe(false);
    expect(store.accessToken).toBeNull();
  });
});
