import { flushPromises, mount } from "@vue/test-utils";
import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { createMemoryHistory } from "vue-router";

import { apiClient, type AuthSession } from "@/api/client";
import { createCampusRouter } from "@/router";
import { useAuthStore } from "@/stores/auth";

import VerifyEmailView from "./VerifyEmailView.vue";

beforeAll(() => {
  window.scrollTo = () => {};
});

const unverifiedSession: AuthSession = {
  access_token: "tok_test",
  token_type: "Bearer",
  expires_in: 900,
  user: {
    id: 5,
    email: "member@example.com",
    nickname: "미인증연구원",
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

describe("S04 VerifyEmailView", () => {
  const originalAdapter = apiClient.defaults.adapter;

  beforeEach(() => {
    setActivePinia(createPinia());
  });

  afterEach(() => {
    apiClient.defaults.adapter = originalAdapter;
  });

  async function mountVerify(initialPath: string, loggedIn = false) {
    const pinia = createPinia();
    setActivePinia(pinia);
    const auth = useAuthStore();
    if (loggedIn) {
      auth.setSession({
        ...unverifiedSession,
        user: { ...unverifiedSession.user },
      });
    }

    const router = createCampusRouter(createMemoryHistory());
    await router.push(initialPath);
    await router.isReady();

    const wrapper = mount(VerifyEmailView, {
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    await flushPromises();
    return { wrapper, router, auth };
  }

  it("verifies token once, strips query string, and updates auth.me.email_verified to true", async () => {
    let verifyCalls = 0;
    apiClient.defaults.adapter = async (config) => {
      if (config.url === "/auth/verify-email") {
        verifyCalls += 1;
        return {
          status: 200,
          statusText: "OK",
          data: {
            data: { user: { ...unverifiedSession.user, email_verified: true } },
            meta: {},
          },
          headers: new AxiosHeaders(),
          config,
        };
      }
      throw new Error(`unexpected call ${config.url}`);
    };

    const { wrapper, router, auth } = await mountVerify(
      "/auth/verify-email?token=tok_verify",
      true,
    );

    expect(verifyCalls).toBe(1);
    expect(router.currentRoute.value.fullPath).toBe("/auth/verify-email");
    expect(wrapper.find("[data-testid='verify-ok']").exists()).toBe(true);
    expect(wrapper.text()).toContain("이메일 인증이 끝났어요.");
    expect(auth.me?.email_verified).toBe(true);
    wrapper.unmount();
  });

  it("does not overwrite auth.me when verified user id differs from logged-in user id", async () => {
    apiClient.defaults.adapter = async (config) => ({
      status: 200,
      statusText: "OK",
      data: {
        data: {
          user: {
            ...unverifiedSession.user,
            id: 99,
            email: "other@example.com",
            email_verified: true,
          },
        },
        meta: {},
      },
      headers: new AxiosHeaders(),
      config,
    });

    const { wrapper, auth } = await mountVerify("/auth/verify-email?token=tok_other", true);

    expect(wrapper.find("[data-testid='verify-ok']").exists()).toBe(true);
    expect(auth.me?.id).toBe(5);
    expect(auth.me?.email_verified).toBe(false);
    wrapper.unmount();
  });

  it("shows expired notice on 400 token error, prefills email when logged in, and resends with 202", async () => {
    let verifyCalls = 0;
    let resendCalls = 0;

    apiClient.defaults.adapter = async (config) => {
      if (config.url === "/auth/verify-email") {
        verifyCalls += 1;
        throw makeAxiosError(
          400,
          {
            error: {
              code: "VALIDATION_FAILED",
              message: "만료된 토큰",
              details: { token: ["유효하지 않은 토큰이에요."] },
            },
          },
          config,
        );
      }
      if (config.url === "/auth/verify-email/resend") {
        resendCalls += 1;
        return {
          status: 202,
          statusText: "Accepted",
          data: { data: { accepted: true }, meta: {} },
          headers: new AxiosHeaders(),
          config,
        };
      }
      throw new Error(`unexpected call ${config.url}`);
    };

    const { wrapper, router } = await mountVerify("/auth/verify-email?token=tok_expired", true);

    expect(verifyCalls).toBe(1);
    expect(router.currentRoute.value.fullPath).toBe("/auth/verify-email");
    expect(wrapper.find("[data-testid='verify-failed']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='verify-failure-msg']").text()).toContain(
      "링크가 만료되었거나 이미 사용되었어요.",
    );
    expect((wrapper.find("#verify-resend-email").element as HTMLInputElement).value).toBe(
      "member@example.com",
    );

    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(resendCalls).toBe(1);
    expect(wrapper.find("[data-testid='resend-success']").text()).toContain(
      "가입된 주소라면 새 인증 메일을 보냈어요.",
    );
    wrapper.unmount();
  });

  it("waits for auth.ready when token is missing, prefills restored email, and skips verify API", async () => {
    let verifyCalls = 0;
    const pinia = createPinia();
    setActivePinia(pinia);
    const auth = useAuthStore();

    apiClient.defaults.adapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        await new Promise((resolve) => setTimeout(resolve, 15));
        return {
          status: 200,
          statusText: "OK",
          data: { data: unverifiedSession, meta: {} },
          headers: new AxiosHeaders(),
          config,
        };
      }
      verifyCalls += 1;
      return {
        status: 200,
        statusText: "OK",
        data: { data: {}, meta: {} },
        headers: new AxiosHeaders(),
        config,
      };
    };

    const restorePromise = auth.restoreSession();

    const router = createCampusRouter(createMemoryHistory());
    await router.push("/auth/verify-email");
    await router.isReady();

    const wrapper = mount(VerifyEmailView, {
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    await restorePromise;
    await flushPromises();

    expect(verifyCalls).toBe(0);
    expect(wrapper.find("[data-testid='verify-failed']").exists()).toBe(true);
    expect((wrapper.find("#verify-resend-email").element as HTMLInputElement).value).toBe(
      "member@example.com",
    );
    wrapper.unmount();
  });
});
