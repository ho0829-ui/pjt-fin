import { flushPromises, mount } from "@vue/test-utils";
import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import { apiClient, type AuthSession } from "@/api/client";
import App from "@/App.vue";
import { createCampusRouter } from "@/router";
import { useAuthStore } from "@/stores/auth";

import PasswordResetView from "./PasswordResetView.vue";

beforeAll(() => {
  window.scrollTo = () => {};
});

const loggedInSession: AuthSession = {
  access_token: "tok_test",
  token_type: "Bearer",
  expires_in: 900,
  user: {
    id: 1,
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
): AxiosError {
  return new AxiosError("Request failed", "ERR_BAD_REQUEST", config, null, {
    status,
    statusText: String(status),
    data,
    headers: new AxiosHeaders(),
    config,
  });
}

describe("S05 PasswordResetView", () => {
  const originalAdapter = apiClient.defaults.adapter;

  beforeEach(() => {
    setActivePinia(createPinia());
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  async function mountReset(initialPath = "/auth/password", flush = true) {
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createCampusRouter(createMemoryHistory());
    await router.push(initialPath);
    await router.isReady();

    const wrapper = mount(PasswordResetView, {
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    if (flush) {
      await flushPromises();
    }
    return { wrapper, router };
  }

  it("renders confirm mode on initial render before onMounted completes when ?token= is present", async () => {
    const { wrapper, router } = await mountReset("/auth/password?token=tok_reset", false);

    // First synchronous render is already confirm mode (no flash of request form)
    expect(wrapper.find("[data-testid='reset-confirm-form']").exists()).toBe(true);
    expect(wrapper.find("#reset-email").exists()).toBe(false);

    await flushPromises();
    expect(router.currentRoute.value.fullPath).toBe("/auth/password");
    expect(wrapper.find("[data-testid='reset-confirm-form']").exists()).toBe(true);
    wrapper.unmount();
  });

  it("sends reset request in request mode and shows 202 confirmation copy", async () => {
    const { wrapper } = await mountReset("/auth/password");

    apiClient.defaults.adapter = async (config) => ({
      status: 202,
      statusText: "Accepted",
      data: { data: { accepted: true }, meta: {} },
      headers: new AxiosHeaders(),
      config,
    });

    await wrapper.find("#reset-email").setValue("user@example.com");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("[data-testid='reset-request-sent']").text()).toContain(
      "가입된 주소라면 재설정 메일을 보냈어요. 1시간 안에 링크를 눌러 주세요.",
    );
    wrapper.unmount();
  });

  it("clears existing auth session on confirm 200 so user stays on S02 and sees PASSWORD_RESET notice", async () => {
    const pinia = createPinia();
    setActivePinia(pinia);
    const auth = useAuthStore();
    auth.setSession(loggedInSession);
    expect(auth.isAuthenticated).toBe(true);

    const router = createCampusRouter(createMemoryHistory());
    await router.push("/auth/password?token=tok_reset");
    await router.isReady();

    const wrapper = mount(App, {
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    await flushPromises();

    expect(router.currentRoute.value.fullPath).toBe("/auth/password");
    expect(wrapper.find("[data-testid='reset-confirm-form']").exists()).toBe(true);

    let sentBody: unknown = null;
    apiClient.defaults.adapter = async (config) => {
      sentBody = typeof config.data === "string" ? JSON.parse(config.data) : config.data;
      return {
        status: 200,
        statusText: "OK",
        data: { data: { reset: true }, meta: {} },
        headers: new AxiosHeaders(),
        config,
      };
    };

    await wrapper.find("#reset-new-password").setValue("NewStrong12!");
    await wrapper.find("#reset-confirm-password").setValue("NewStrong12!");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(sentBody).toEqual({ token: "tok_reset", new_password: "NewStrong12!" });
    await vi.waitFor(() => {
      expect(router.currentRoute.value.name).toBe("S02");
      expect(wrapper.find("[data-testid='view-s02']").exists()).toBe(true);
    });
    await flushPromises();

    // Must remain on S02 (not redirected to /campus), logged out, showing the notice
    expect(router.currentRoute.value.path).toBe("/login");
    expect(auth.isAuthenticated).toBe(false);
    expect(wrapper.find("[data-testid='login-notice']").text()).toContain(
      "비밀번호를 바꿨어요. 새 비밀번호로 로그인해 주세요.",
    );
    wrapper.unmount();
  });

  it("connects password input aria-describedby to strength hint id and blocks submit on mismatch", async () => {
    const { wrapper } = await mountReset("/auth/password?token=tok_reset");
    const adapterSpy = vi.fn();
    apiClient.defaults.adapter = adapterSpy;

    await wrapper.find("#reset-new-password").setValue("12345678");
    expect(wrapper.find("#reset-new-password").attributes("aria-describedby")).toContain(
      "reset-new-password-hint",
    );
    expect(wrapper.find("#reset-new-password-hint").exists()).toBe(true);

    await wrapper.find("#reset-new-password").setValue("Password1");
    await wrapper.find("#reset-confirm-password").setValue("Different1");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(adapterSpy).not.toHaveBeenCalled();
    expect(wrapper.find("#reset-confirm-password-error").text()).toContain(
      "비밀번호가 서로 일치하지 않아요.",
    );
    expect(document.activeElement).toBe(wrapper.find("#reset-confirm-password").element);
    wrapper.unmount();
  });

  it("shows new_password field error and switches to expired view with retry-request button on details.token 400", async () => {
    const { wrapper } = await mountReset("/auth/password?token=tok_reset");

    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        400,
        {
          error: {
            code: "VALIDATION_FAILED",
            message: "비밀번호 오류",
            details: { new_password: ["너무 흔한 비밀번호예요."] },
          },
        },
        config,
      );
    };

    await wrapper.find("#reset-new-password").setValue("Password1");
    await wrapper.find("#reset-confirm-password").setValue("Password1");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("#reset-new-password-error").text()).toContain("너무 흔한 비밀번호예요.");
    expect(document.activeElement).toBe(wrapper.find("#reset-new-password").element);

    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        400,
        {
          error: {
            code: "VALIDATION_FAILED",
            message: "만료",
            details: { token: ["토큰이 만료되었어요."] },
          },
        },
        config,
      );
    };

    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("[data-testid='reset-token-expired']").exists()).toBe(true);

    await wrapper.find("[data-testid='reset-retry-request']").trigger("click");
    await flushPromises();
    expect(wrapper.find("#reset-email").exists()).toBe(true);
    wrapper.unmount();
  });
});
