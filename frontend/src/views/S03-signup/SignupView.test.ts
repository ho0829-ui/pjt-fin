import { flushPromises, mount } from "@vue/test-utils";
import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import { apiClient, type AuthSession } from "@/api/client";
import { createCampusRouter } from "@/router";
import { useAuthStore } from "@/stores/auth";

import SignupView from "./SignupView.vue";

beforeAll(() => {
  window.scrollTo = () => {};
});

const sampleSession: AuthSession = {
  access_token: "tok_test",
  token_type: "Bearer",
  expires_in: 900,
  user: {
    id: 21,
    email: "new@example.com",
    nickname: "새연구원",
    role: "user",
    email_verified: false,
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

describe("S03 SignupView", () => {
  const originalAdapter = apiClient.defaults.adapter;

  beforeEach(() => {
    setActivePinia(createPinia());
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  async function mountSignup(initialPath = "/signup", loggedIn = false) {
    const pinia = createPinia();
    setActivePinia(pinia);
    const auth = useAuthStore();

    if (loggedIn) {
      auth.setSession(sampleSession);
    } else {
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
    await router.push(initialPath);
    await router.isReady();

    const wrapper = mount(SignupView, {
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    await flushPromises();
    return { wrapper, router, auth };
  }

  it("sets session and displays completion screen with T7 onboarding link and safe browse redirect on 201", async () => {
    const { wrapper, auth } = await mountSignup("/signup?redirect=/my-lab");

    apiClient.defaults.adapter = async (config) => ({
      status: 201,
      statusText: "Created",
      data: { data: sampleSession, meta: {} },
      headers: new AxiosHeaders(),
      config,
    });

    await wrapper.find("#signup-email").setValue("new@example.com");
    await wrapper.find("#signup-password").setValue("StrongPass12!");
    await wrapper.find("#signup-nickname").setValue("새연구원");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(auth.isAuthenticated).toBe(true);
    expect(auth.accessToken).toBe("tok_test");
    expect(wrapper.find("[data-testid='signup-complete']").exists()).toBe(true);
    expect(wrapper.text()).toContain("인증 메일을 new@example.com로 보냈어요.");
    expect(wrapper.find("[data-testid='signup-onboarding-link']").attributes("href")).toBe(
      "/campus/terminal/onboarding",
    );
    expect(wrapper.find("[data-testid='signup-browse-link']").attributes("href")).toBe("/my-lab");
    wrapper.unmount();
  });

  it("handles 409 EMAIL_TAKEN (with login link), 409 NICKNAME_TAKEN, and 400 field errors", async () => {
    const { wrapper } = await mountSignup("/signup?redirect=/my-lab");

    // 409 EMAIL_TAKEN
    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        409,
        { error: { code: "EMAIL_TAKEN", message: "이미 가입된 이메일이에요.", details: {} } },
        config,
      );
    };

    await wrapper.find("#signup-email").setValue("taken@example.com");
    await wrapper.find("#signup-password").setValue("Password1");
    await wrapper.find("#signup-nickname").setValue("유효닉");
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("#signup-email-error").text()).toContain("이미 가입된 이메일이에요.");
    const loginLink = wrapper.find("[data-testid='email-taken-login-link']");
    expect(loginLink.exists()).toBe(true);
    expect(loginLink.classes()).toContain("touch-target");
    expect(
      wrapper.find("#signup-email-error [data-testid='email-taken-login-link']").exists(),
    ).toBe(false);
    expect(document.activeElement).toBe(wrapper.find("#signup-email").element);

    // 409 NICKNAME_TAKEN
    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        409,
        { error: { code: "NICKNAME_TAKEN", message: "이미 사용 중인 닉네임이에요.", details: {} } },
        config,
      );
    };

    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("#signup-nickname-error").text()).toContain("이미 사용 중인 닉네임이에요.");
    expect(document.activeElement).toBe(wrapper.find("#signup-nickname").element);

    // 400 VALIDATION_FAILED
    apiClient.defaults.adapter = async (config) => {
      throw makeAxiosError(
        400,
        {
          error: {
            code: "VALIDATION_FAILED",
            message: "입력 오류",
            details: { password: ["더 안전한 비밀번호를 사용해 주세요."] },
          },
        },
        config,
      );
    };

    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find("#signup-password-error").text()).toContain(
      "더 안전한 비밀번호를 사용해 주세요.",
    );
    expect(document.activeElement).toBe(wrapper.find("#signup-password").element);
    wrapper.unmount();
  });

  it("blocks submit without sending API request on client validation failure and updates strength meter", async () => {
    const { wrapper } = await mountSignup();
    const adapterSpy = vi.fn();
    apiClient.defaults.adapter = adapterSpy;

    await wrapper.find("#signup-email").setValue("한글@example.com");
    await wrapper.find("#signup-password").setValue("12345678");
    await wrapper.find("#signup-nickname").setValue("a");

    expect(wrapper.find("[data-testid='strength-label']").text()).toBe("약함");
    expect(wrapper.find("[data-testid='strength-hint']").text()).toContain("영문과 숫자");
    expect(wrapper.find("#signup-password").attributes("aria-describedby")).toContain(
      "signup-password-hint",
    );

    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(adapterSpy).not.toHaveBeenCalled();
    expect(wrapper.find("#signup-email-error").exists()).toBe(true);
    expect(wrapper.find("#signup-password-error").exists()).toBe(true);
    expect(wrapper.find("#signup-nickname-error").exists()).toBe(true);
    expect(document.activeElement).toBe(wrapper.find("#signup-email").element);

    // Strength increases to 강함
    await wrapper.find("#signup-password").setValue("Abcd1234!@#$");
    expect(wrapper.find("[data-testid='strength-label']").text()).toBe("강함");
    wrapper.unmount();
  });

  it("redirects immediately when already authenticated", async () => {
    const { wrapper, router } = await mountSignup("/signup?redirect=/my-lab", true);
    await vi.waitFor(() => {
      expect(router.currentRoute.value.path).toBe("/my-lab");
    });
    wrapper.unmount();
  });
});
