import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { apiClient, unwrap, type AuthSession } from "@/api/client";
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

  it("exposes ready Promise that stays pending until restoreSession settles (on both success and failure) and blocks racing GET", async () => {
    let shouldSucceed = true;
    const seenAuthHeaders: Array<string | undefined> = [];

    const adapter: AxiosAdapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        await new Promise((resolve) => setTimeout(resolve, 20));
        if (shouldSucceed) {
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
      }

      const authHeader = AxiosHeaders.from(config.headers).get("Authorization");
      seenAuthHeaders.push(typeof authHeader === "string" ? authHeader : undefined);
      return {
        status: 200,
        statusText: "OK",
        data: { data: { ok: true }, meta: {} },
        headers: new AxiosHeaders(),
        config,
      };
    };

    apiClient.defaults.adapter = adapter;

    const store = useAuthStore();
    expect(store.ready).toBeInstanceOf(Promise);

    let readyResolved = false;
    void store.ready.then(() => {
      readyResolved = true;
    });

    // 복구 시작 전에는 pending 유지
    await Promise.resolve();
    expect(readyResolved).toBe(false);

    const restorePromise = store.restoreSession();
    const racingGet = apiClient.get("/me/lab");

    // 복구 진행 중에도 아직 pending
    await Promise.resolve();
    expect(readyResolved).toBe(false);

    const [ok, res] = await Promise.all([restorePromise, racingGet]);
    await store.ready;

    expect(readyResolved).toBe(true);
    expect(ok).toBe(true);
    expect(store.isAuthenticated).toBe(true);
    expect(store.initialized).toBe(true);
    expect(unwrap<{ ok: boolean }>(res).data).toEqual({ ok: true });
    expect(seenAuthHeaders).toEqual(["Bearer memory-only-token"]);

    // 실패하는 새 스토어에서도 ready는 pending -> resolve(reject 안 함)
    setActivePinia(createPinia());
    shouldSucceed = false;
    const failedStore = useAuthStore();
    expect(failedStore.ready).toBeInstanceOf(Promise);

    let failedReadyResolved = false;
    void failedStore.ready.then(() => {
      failedReadyResolved = true;
    });
    await Promise.resolve();
    expect(failedReadyResolved).toBe(false);

    const failed = await failedStore.restoreSession();
    await failedStore.ready;
    expect(failedReadyResolved).toBe(true);
    expect(failed).toBe(false);
    expect(failedStore.isAuthenticated).toBe(false);
    expect(failedStore.accessToken).toBeNull();
    expect(failedStore.initialized).toBe(true);
  });
});
