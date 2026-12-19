import { flushPromises, mount } from "@vue/test-utils";
import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import { apiClient, type AuthSession } from "@/api/client";
import { createCampusRouter } from "@/router";
import { useAuthStore } from "@/stores/auth";
import { AUTH_REDIRECT_STORAGE_KEY } from "@/views/_auth/redirect";

import GoogleDoneView from "./GoogleDoneView.vue";

beforeAll(() => {
  window.scrollTo = () => {};
});

const googleSession: AuthSession = {
  access_token: "tok_test",
  token_type: "Bearer",
  expires_in: 900,
  user: {
    id: 33,
    email: "google@example.com",
    nickname: "구글연구원",
    role: "user",
    email_verified: true,
    auth_provider: "google",
    created_at: "2026-12-01T00:00:00Z",
  },
};

function makeAxiosError(
  status: number,
  data: unknown,
  config: Parameters<AxiosAdapter>[0],
): AxiosError {
  return new AxiosError("Request failed", "ERR_BAD_REQUEST", config, null, {
    status,
    statusText: String(status),
    data,
    headers: new AxiosHeaders(),
    config,
  });
}

describe("S06 GoogleDoneView", () => {
  const originalAdapter = apiClient.defaults.adapter;

  beforeEach(() => {
    setActivePinia(createPinia());
    window.sessionStorage.clear();
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  async function runCallback(
    initialPath: string,
    setupAdapter: (router: ReturnType<typeof createCampusRouter>) => AxiosAdapter,
  ) {
    const pinia = createPinia();
    setActivePinia(pinia);
    const auth = useAuthStore();
    const router = createCampusRouter(createMemoryHistory());
    await router.push(initialPath);
    await router.isReady();

    const visited: string[] = [];
    router.afterEach((to) => {
      visited.push(to.fullPath);
    });

    apiClient.defaults.adapter = setupAdapter(router);

    const wrapper = mount(GoogleDoneView, {
      global: { plugins: [pinia, router] },
    });
    await flushPromises();
    return { wrapper, router, auth, visited };
  }

  it("strips query before requesting exchange on 200, consumes safe auth:redirect, and sets session", async () => {
    window.sessionStorage.setItem(AUTH_REDIRECT_STORAGE_KEY, "/my-lab");
    let calls = 0;
    let fullPathAtRequest: string | null = null;

    const { wrapper, router, auth, visited } = await runCallback(
      "/auth/google/done?code=c1&state=s1",
      (r) => async (config) => {
        calls += 1;
        fullPathAtRequest = r.currentRoute.value.fullPath;
        return {
          status: 200,
          statusText: "OK",
          data: { data: googleSession, meta: {} },
          headers: new AxiosHeaders(),
          config,
        };
      },
    );

    await vi.waitFor(() => {
      expect(router.currentRoute.value.path).toBe("/my-lab");
    });
    expect(calls).toBe(1);
    expect(fullPathAtRequest).toBe("/auth/google/done");
    expect(visited[0]).toBe("/auth/google/done");
    expect(auth.isAuthenticated).toBe(true);
    expect(window.sessionStorage.getItem(AUTH_REDIRECT_STORAGE_KEY)).toBeNull();
    wrapper.unmount();
  });

  it("strips query before exchange and redirects to T7 onboarding on 201 (new account)", async () => {
    window.sessionStorage.setItem(AUTH_REDIRECT_STORAGE_KEY, "/my-lab");
    let fullPathAtRequest: string | null = null;

    const { wrapper, router, auth, visited } = await runCallback(
      "/auth/google/done?code=c2&state=s2",
      (r) => async (config) => {
        fullPathAtRequest = r.currentRoute.value.fullPath;
        return {
          status: 201,
          statusText: "Created",
          data: { data: googleSession, meta: {} },
          headers: new AxiosHeaders(),
          config,
        };
      },
    );

    await vi.waitFor(() => {
      expect(router.currentRoute.value.path).toBe("/campus/terminal/onboarding");
    });
    expect(fullPathAtRequest).toBe("/auth/google/done");
    expect(visited[0]).toBe("/auth/google/done");
    expect(auth.isAuthenticated).toBe(true);
    expect(window.sessionStorage.getItem(AUTH_REDIRECT_STORAGE_KEY)).toBeNull();
    wrapper.unmount();
  });

  it.each([
    {
      label: "409 EMAIL_TAKEN",
      status: 409,
      code: "EMAIL_TAKEN",
      message: "중복 이메일",
      expectedNotice: "GOOGLE_EMAIL_TAKEN",
      expectServerMessage: false,
    },
    {
      label: "403 FORBIDDEN",
      status: 403,
      code: "FORBIDDEN",
      message: "이메일이 인증되지 않은 Google 계정이에요.",
      expectedNotice: "GOOGLE_FORBIDDEN",
      expectServerMessage: true,
    },
    {
      label: "400 VALIDATION_FAILED",
      status: 400,
      code: "VALIDATION_FAILED",
      message: "state 불일치",
      expectedNotice: "GOOGLE_STATE",
      expectServerMessage: false,
    },
    {
      label: "503 SERVICE_UNAVAILABLE",
      status: 503,
      code: "SERVICE_UNAVAILABLE",
      message: "미설정",
      expectedNotice: "GOOGLE_UNAVAILABLE",
      expectServerMessage: false,
    },
    {
      label: "500 INTERNAL_ERROR",
      status: 500,
      code: "INTERNAL_ERROR",
      message: "서버 오류",
      expectedNotice: "GOOGLE_FAILED",
      expectServerMessage: false,
    },
  ])(
    "strips query before request and redirects to S02 with $expectedNotice (preserving redirect) on $label",
    async ({ status, code, message, expectedNotice, expectServerMessage }) => {
      window.sessionStorage.setItem(AUTH_REDIRECT_STORAGE_KEY, "/labs/os");
      let fullPathAtRequest: string | null = null;

      const { wrapper, router, visited } = await runCallback(
        "/auth/google/done?code=c3&state=s3",
        (r) => async (config) => {
          fullPathAtRequest = r.currentRoute.value.fullPath;
          throw makeAxiosError(status, { error: { code, message, details: {} } }, config);
        },
      );

      await vi.waitFor(() => {
        expect(router.currentRoute.value.name).toBe("S02");
      });
      expect(fullPathAtRequest).toBe("/auth/google/done");
      expect(visited[0]).toBe("/auth/google/done");
      expect(router.currentRoute.value.query.redirect).toBe("/labs/os");
      expect(window.sessionStorage.getItem(AUTH_REDIRECT_STORAGE_KEY)).toBeNull();
      expect(router.options.history.state).toMatchObject({ authNotice: expectedNotice });
      if (expectServerMessage) {
        expect(router.options.history.state).toMatchObject({ authNoticeMessage: message });
      }
      wrapper.unmount();
    },
  );

  it("strips query and redirects to S02 with GOOGLE_CANCELED (preserving redirect) without API call on ?error= or missing code/state", async () => {
    const adapterSpy = vi.fn();
    window.sessionStorage.setItem(AUTH_REDIRECT_STORAGE_KEY, "/my-lab");

    const withError = await runCallback("/auth/google/done?error=access_denied", () => adapterSpy);
    await vi.waitFor(() => {
      expect(withError.router.currentRoute.value.name).toBe("S02");
    });
    expect(withError.visited[0]).toBe("/auth/google/done");
    expect(withError.router.currentRoute.value.query.redirect).toBe("/my-lab");
    expect(withError.router.options.history.state).toMatchObject({ authNotice: "GOOGLE_CANCELED" });
    expect(adapterSpy).not.toHaveBeenCalled();
    withError.wrapper.unmount();

    const missingParams = await runCallback("/auth/google/done?code=only_code", () => adapterSpy);
    await vi.waitFor(() => {
      expect(missingParams.router.currentRoute.value.name).toBe("S02");
    });
    expect(missingParams.visited[0]).toBe("/auth/google/done");
    expect(missingParams.router.currentRoute.value.query.redirect).toBeUndefined();
    expect(missingParams.router.options.history.state).toMatchObject({
      authNotice: "GOOGLE_CANCELED",
    });
    expect(adapterSpy).not.toHaveBeenCalled();
    missingParams.wrapper.unmount();
  });
});
