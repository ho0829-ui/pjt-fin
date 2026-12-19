import { flushPromises, mount } from "@vue/test-utils";
import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import { apiClient, type AuthSession } from "@/api/client";
import { createCampusRouter } from "@/router";
import { useAuthStore } from "@/stores/auth";
import { AUTH_REDIRECT_STORAGE_KEY } from "@/views/_auth/redirect";

import LoginView from "./LoginView.vue";

beforeAll(() => {
  window.scrollTo = () => {};
});

const sampleSession: AuthSession = {
  access_token: "tok_test",
  token_type: "Bearer",
  expires_in: 900,
  user: {
    id: 10,
    email: "user@example.com",
    nickname: "연구원",
    role: "user",
    email_verified: true,
    auth_provider: "local",
    created_at: "2026-12-01T00:00:00Z",
  },
};

function makeAxiosError(
  status: number,
  data: unknown,
  config: Parameters<AxiosAdapter>[0],
  headers: Record<string, string> = {},
): AxiosError {
  return new AxiosError("Request failed", "ERR_BAD_REQUEST", config, null, {
    status,
    statusText: String(status),
    data,
    headers: new AxiosHeaders(headers),
    config,
  });
}

describe("S02 LoginView", () => {
  const originalAdapter = apiClient.defaults.adapter;

  beforeEach(() => {
    setActivePinia(createPinia());
    window.sessionStorage.clear();
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  async function mountLogin(
    initialPath = "/login",
    options: {
      state?: Record<string, string>;
      redirectExternal?: (url: string) => void;
      loggedIn?: boolean;
    } = {},
  ) {
    const pinia = createPinia();
    setActivePinia(pinia);
    const auth = useAuthStore();
    if (options.loggedIn) {
      auth.setSession(sampleSession);
    } else {
      // Mark auth.ready resolved as logged-out
      apiClient.defaults.adapter = async (config) => {
        throw makeAxiosError(
          401,
          { error: { code: "AUTH_REQUIRED", message: "없음", details: {} } },
          config,
        );
      };
      await auth.restoreSession();
    }

    const router = createCampusRouter(createMemoryHistory());
    if (options.state) {
      await router.push({ path: initialPath, state: options.state });
    } else {
      await router.push(initialPath);
    }
    await router.isReady();

    const wrapper = mount(LoginView, {
      props: options.redirectExternal ? { redirectExternal: options.redirectExternal } : undefined,
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    await flushPromises();
    return { wrapper, router, auth };
  }

  it("logs in, sets session, and redirects to safe redirect path (fallback /campus for unsafe URL)", async () => {
    const { wrapper, router, auth } = await mountLogin("/login?redirect=/my-lab");

    apiClient.defaults.adapter = async (config) => ({
      status: 200,
      statusText: "OK",
      data: { data: sampleSession, meta: {} },
      headers: new AxiosHeaders(),
      config,
    });

    await wrapper.find("#login-email").setValue("user@example.com");
    await wrapper.find("#login-password").setValue("Password1");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(auth.isAuthenticated).toBe(true);
    expect(auth.accessToken).toBe("tok_test");
    await vi.waitFor(() => {
      expect(router.currentRoute.value.path).toBe("/my-lab");
    });
    wrapper.unmount();

    // Unsafe external redirect falls back to /campus
    const unsafe = await mountLogin("/login?redirect=https://evil.example");
    apiClient.defaults.adapter = async (config) => ({
      status: 200,
      statusText: "OK",
      data: { data: sampleSession, meta: {} },
      headers: new AxiosHeaders(),
      config,
    });
    await unsafe.wrapper.find("#login-email").setValue("user@example.com");
    await unsafe.wrapper.find("#login-password").setValue("Password1");
    await unsafe.wrapper.find("form").trigger("submit");
    await flushPromises();

    await vi.waitFor(() => {
      expect(unsafe.router.currentRoute.value.path).toBe("/campus");
    });
    unsafe.wrapper.unmount();
  });

  it("shows invalid credentials message on 401 and lockout minutes on 423 without disabling submit", async () => {
    const { wrapper } = await mountLogin("/login");

    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        401,
        {
          error: {
            code: "AUTH_INVALID_CREDENTIALS",
            message: "틀렸어요.",
            details: {},
            trace_id: "tr_401",
          },
        },
        config,
      );
    };

    await wrapper.find("#login-email").setValue("user@example.com");
    await wrapper.find("#login-password").setValue("WrongPass1");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("[data-testid='login-error']").text()).toContain(
      "이메일 또는 비밀번호가 맞지 않아요.",
    );

    // 423 ACCOUNT_LOCKED with 610s -> ceil(610 / 60) = 11분
    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        423,
        {
          error: {
            code: "ACCOUNT_LOCKED",
            message: "잠김",
            details: { retry_after_sec: 610 },
            trace_id: "tr_423",
          },
        },
        config,
        { "Retry-After": "610" },
      );
    };

    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("[data-testid='login-error']").text()).toContain(
      "로그인 시도가 많아 잠시 잠겼어요. 11분 후 다시 시도해 주세요.",
    );
    expect(
      (wrapper.find("[data-testid='login-submit']").element as HTMLButtonElement).disabled,
    ).toBe(false);
    wrapper.unmount();
  });

  it("shows 400 field errors and moves focus to first errored input", async () => {
    const { wrapper } = await mountLogin("/login");

    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        400,
        {
          error: {
            code: "VALIDATION_FAILED",
            message: "검증 실패",
            details: { password: ["비밀번호 형식이 올바르지 않아요."] },
            trace_id: "tr_400",
          },
        },
        config,
      );
    };

    await wrapper.find("#login-email").setValue("user@example.com");
    await wrapper.find("#login-password").setValue("bad");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("#login-password-error").text()).toContain(
      "비밀번호 형식이 올바르지 않아요.",
    );
    expect(document.activeElement).toBe(wrapper.find("#login-password").element);
    wrapper.unmount();
  });

  it("validates Google authorize_url host, saves auth:redirect on valid URL, and handles 503", async () => {
    const redirectExternal = vi.fn();
    const { wrapper } = await mountLogin("/login?redirect=/labs/os", { redirectExternal });

    // Disallowed host must NOT navigate
    apiClient.defaults.adapter = async (config) => ({
      status: 200,
      statusText: "OK",
      data: { data: { authorize_url: "https://evil.example/oauth" }, meta: {} },
      headers: new AxiosHeaders(),
      config,
    });

    await wrapper.find("[data-testid='google-login-btn']").trigger("click");
    await flushPromises();
    expect(redirectExternal).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='login-error']").text()).toContain("Google 로그인 주소");

    // 503 SERVICE_UNAVAILABLE
    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        503,
        { error: { code: "SERVICE_UNAVAILABLE", message: "미설정", details: {} } },
        config,
      );
    };
    await wrapper.find("[data-testid='google-login-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='login-error']").text()).toContain(
      "Google 로그인을 지금 쓸 수 없어요.",
    );

    // Allowed accounts.google.com URL saves path and navigates
    const validUrl = "https://accounts.google.com/o/oauth2/v2/auth?state=s1";
    apiClient.defaults.adapter = async (config) => ({
      status: 200,
      statusText: "OK",
      data: { data: { authorize_url: validUrl }, meta: {} },
      headers: new AxiosHeaders(),
      config,
    });
    await wrapper.find("[data-testid='google-login-btn']").trigger("click");
    await flushPromises();

    expect(window.sessionStorage.getItem(AUTH_REDIRECT_STORAGE_KEY)).toBe("/labs/os");
    expect(redirectExternal).toHaveBeenCalledWith(validUrl);
    wrapper.unmount();
  });

  it("displays static notice once (clears history state), enforces 44px touch target on forgot-password link, and redirects when logged in", async () => {
    const withNotice = await mountLogin("/login", {
      state: { authNotice: "GOOGLE_EMAIL_TAKEN" },
    });
    expect(withNotice.wrapper.find("[data-testid='login-notice']").text()).toContain(
      "같은 이메일로 가입한 계정이 있어요.",
    );
    expect(withNotice.wrapper.find("[data-testid='forgot-password-link']").classes()).toContain(
      "touch-target",
    );
    expect(withNotice.router.options.history.state.authNotice).toBeUndefined();

    // Remounting after back/reload must not show the consumed notice again
    withNotice.wrapper.unmount();
    const remounted = mount(LoginView, {
      global: { plugins: [createPinia(), withNotice.router] },
    });
    await flushPromises();
    expect(remounted.find("[data-testid='login-notice']").exists()).toBe(false);
    remounted.unmount();

    const loggedIn = await mountLogin("/login?redirect=/my-lab", { loggedIn: true });
    await vi.waitFor(() => {
      expect(loggedIn.router.currentRoute.value.path).toBe("/my-lab");
    });
    loggedIn.wrapper.unmount();
  });
});
