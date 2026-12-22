import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { apiClient, unwrap, type AuthSession } from "@/api/client";
import { useAuthStore } from "@/stores/auth";
import { S27_HANDOFF_STORAGE_KEY, useExperimentHandoffStore } from "@/stores/experimentHandoff";
import { useTaConversationStore } from "@/stores/taConversation";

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

describe("useAuthStore — 로그아웃", () => {
  const originalAdapter = apiClient.defaults.adapter;

  const otherSession: AuthSession = {
    ...sampleSession,
    access_token: "other-token",
    user: { ...sampleSession.user, id: 8, nickname: "다른 사람" },
  };
  const refreshedSession: AuthSession = { ...sampleSession, access_token: "refreshed-token" };

  type Config = Parameters<AxiosAdapter>[0];

  function reply(config: Config, status: number, data: unknown = "") {
    return { status, statusText: "", data, headers: new AxiosHeaders(), config };
  }

  function httpError(config: Config, status: number, code: string) {
    return new AxiosError(code, "ERR_BAD_RESPONSE", config, null, {
      ...reply(config, status, {
        error: { code, message: code, details: {}, trace_id: "tr_test" },
      }),
    });
  }

  function deferred<T>() {
    let resolve!: (value: T) => void;
    let reject!: (reason: unknown) => void;
    const promise = new Promise<T>((res, rej) => {
      resolve = res;
      reject = rej;
    });
    return { promise, resolve, reject };
  }

  const tick = () => new Promise((resolve) => setTimeout(resolve, 0));

  beforeEach(() => {
    setActivePinia(createPinia());
    window.sessionStorage.clear();
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
    window.sessionStorage.clear();
  });

  it("서버 세션을 폐기하고 메모리의 토큰·사용자를 지운다. 겹쳐 불러도 요청은 한 번이다", async () => {
    const calls: string[] = [];
    apiClient.defaults.adapter = async (config) => {
      calls.push(`${config.method} ${config.url}`);
      return reply(config, 204);
    };
    const store = useAuthStore();
    store.setSession(sampleSession);

    await Promise.all([store.logout(), store.logout()]);

    expect(calls).toEqual(["post /auth/logout"]);
    expect(store.accessToken).toBeNull();
    expect(store.me).toBeNull();
    expect(store.isAuthenticated).toBe(false);
  });

  it("응답 없는 서버를 끝없이 기다리지 않게 로그아웃 요청에 10초 제한을 건다", async () => {
    let timeout: number | undefined;
    apiClient.defaults.adapter = async (config) => {
      timeout = config.timeout;
      return reply(config, 204);
    };
    const store = useAuthStore();
    store.setSession(sampleSession);

    await store.logout();

    expect(timeout).toBe(10_000);
  });

  it("진행 중인 refresh가 끝난 뒤에 로그아웃을 보내고, 그 응답이 세션을 되살리지 않는다", async () => {
    const calls: string[] = [];
    const refresh = deferred<void>();
    apiClient.defaults.adapter = async (config) => {
      calls.push(config.url ?? "");
      if (config.url === "/auth/token/refresh") {
        await refresh.promise;
        return reply(config, 200, { data: refreshedSession, meta: {} });
      }
      return reply(config, 204);
    };
    const store = useAuthStore();
    store.setSession(sampleSession);

    const refreshing = store.refresh();
    const loggingOut = store.logout();
    await tick();
    expect(calls).toEqual(["/auth/token/refresh"]);

    refresh.resolve();
    await Promise.all([refreshing, loggingOut]);
    expect(calls).toEqual(["/auth/token/refresh", "/auth/logout"]);
    expect(store.isAuthenticated).toBe(false);
    expect(store.accessToken).toBeNull();
  });

  it("로그아웃 요청 뒤에 시작해 늦게 끝난 refresh도 무시하고, 새로 로그인하면 다시 받아들인다", async () => {
    const refresh = deferred<void>();
    const logout = deferred<void>();
    apiClient.defaults.adapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        await refresh.promise;
        return reply(config, 200, { data: refreshedSession, meta: {} });
      }
      await logout.promise;
      return reply(config, 204);
    };
    const store = useAuthStore();
    store.setSession(sampleSession);

    const loggingOut = store.logout();
    await tick();
    const refreshing = store.refresh();
    await tick();
    logout.resolve();
    await loggingOut;
    expect(store.isAuthenticated).toBe(false);

    refresh.resolve();
    await refreshing;
    expect(store.accessToken).toBeNull();
    expect(store.me).toBeNull();

    store.setSession(otherSession);
    expect(store.me?.id).toBe(8);
    await store.refresh();
    expect(store.accessToken).toBe("refreshed-token");
  });

  it("서버 요청이 실패하면 로그인 상태를 그대로 두고 오류를 던지며, 다시 시도할 수 있다", async () => {
    let fail = true;
    apiClient.defaults.adapter = async (config) => {
      if (fail) throw httpError(config, 503, "SERVICE_UNAVAILABLE");
      return reply(config, 204);
    };
    const store = useAuthStore();
    store.setSession(sampleSession);

    await expect(store.logout()).rejects.toMatchObject({
      status: 503,
      code: "SERVICE_UNAVAILABLE",
    });
    expect(store.isAuthenticated).toBe(true);
    expect(store.accessToken).toBe("memory-only-token");

    fail = false;
    await store.logout();
    expect(store.isAuthenticated).toBe(false);
  });

  it("기다리던 refresh와 로그아웃이 모두 네트워크 오류면 로그아웃된 것처럼 보이지 않는다", async () => {
    apiClient.defaults.adapter = async (config) => {
      await tick();
      throw new AxiosError("offline", "ERR_NETWORK", config);
    };
    const store = useAuthStore();
    store.setSession(sampleSession);

    const refreshing = store.refresh();
    const loggingOut = store.logout();
    await expect(refreshing).rejects.toMatchObject({ code: "NETWORK_ERROR" });
    await expect(loggingOut).rejects.toMatchObject({ code: "NETWORK_ERROR" });
    expect(store.isAuthenticated).toBe(true);
    expect(store.me?.id).toBe(7);
  });

  it("앞 사용자의 풀이 결과·질문 첨부·조교 대화를 남기지 않는다", async () => {
    apiClient.defaults.adapter = async (config) =>
      config.url === "/auth/logout"
        ? reply(config, 204)
        : reply(config, 200, { data: {}, meta: {} });
    const store = useAuthStore();
    store.setSession(sampleSession);

    const handoff = useExperimentHandoffStore();
    handoff.setResult({ experimentSlug: "cpu-scheduling", attempts: [], metrics: null });
    handoff.setQuestionAttachment({ experimentSlug: "cpu-scheduling", simulatorState: null });
    expect(window.sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).not.toBeNull();

    const conversations = useTaConversationStore();
    const chat = conversations.acquire("cpu-scheduling");
    chat.draft.value = "앞 사용자의 질문";
    chat.hintLevel.value = 3;
    chat.conversationId.value = "11111111-1111-1111-1111-111111111111";

    await store.logout();
    store.setSession(otherSession);
    await tick();

    expect(handoff.result).toBeNull();
    expect(handoff.take()).toBeNull();
    expect(window.sessionStorage.getItem(S27_HANDOFF_STORAGE_KEY)).toBeNull();
    const next = conversations.acquire("cpu-scheduling");
    expect(next.messages.value).toEqual([]);
    expect(next.draft.value).toBe("");
    expect(next.hintLevel.value).toBe(1);
    expect(next.conversationId.value).toBeNull();
    conversations.discard();
  });
});
