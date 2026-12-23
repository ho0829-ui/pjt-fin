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

  async function mountVerify(initialPath: string, loggedIn = false, restoreAnonymous = false) {
    const pinia = createPinia();
    setActivePinia(pinia);
    const auth = useAuthStore();
    if (loggedIn) {
      auth.setSession({
        ...unverifiedSession,
        user: { ...unverifiedSession.user },
      });
    } else if (restoreAnonymous) {
      // 비로그인 세션 복구(refresh 401)까지 끝난 상태로 시작한다.
      await auth.restoreSession();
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
    expect(wrapper.get("h1").text()).toBe("이메일 인증");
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
    // 토큰 없이 들어오면 "링크 만료" 경고 대신 중립적인 재발송 화면을 보여 준다.
    expect(wrapper.find("[data-testid='verify-resend']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='verify-failed']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='verify-failure-msg']").exists()).toBe(false);
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(wrapper.get("h1").text()).toBe("인증 메일 다시 받기");
    expect(wrapper.text()).not.toContain("만료");
    expect((wrapper.find("#verify-resend-email").element as HTMLInputElement).value).toBe(
      "member@example.com",
    );
    wrapper.unmount();
  });

  it("without a token, an already verified account sees a done message instead of the resend form", async () => {
    const calls: string[] = [];
    apiClient.defaults.adapter = async (config) => {
      calls.push(config.url ?? "");
      if (config.url === "/auth/token/refresh") {
        await new Promise((resolve) => setTimeout(resolve, 15));
        return {
          status: 200,
          statusText: "OK",
          data: {
            data: {
              ...unverifiedSession,
              user: { ...unverifiedSession.user, email_verified: true },
            },
            meta: {},
          },
          headers: new AxiosHeaders(),
          config,
        };
      }
      throw new Error(`unexpected call ${config.url}`);
    };

    // 인증 성공 뒤 새로고침: 주소에 토큰이 없고 세션은 아직 복구 중이다.
    const pinia = createPinia();
    setActivePinia(pinia);
    const restorePromise = useAuthStore().restoreSession();
    const router = createCampusRouter(createMemoryHistory());
    await router.push("/auth/verify-email");
    await router.isReady();
    const wrapper = mount(VerifyEmailView, {
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    expect(wrapper.find("[data-testid='verify-resend']").exists()).toBe(false);
    await restorePromise;
    await flushPromises();

    const done = wrapper.get("[data-testid='verify-already']");
    expect(done.get("[role='status']").text()).toBe("이미 인증된 계정이에요.");
    expect(wrapper.get("[data-testid='verify-already-campus']").attributes("href")).toBe("/campus");
    expect(wrapper.get("h1").text()).toBe("이메일 인증");
    expect(wrapper.find("form").exists()).toBe(false);
    // 이미 로그인한 사용자이므로 아래 "로그인" 링크는 숨긴다.
    expect(wrapper.find("a[href='/login']").exists()).toBe(false);
    expect(wrapper.get("footer").text()).toBe("캠퍼스 지도");
    expect(wrapper.find("[role='alert']").exists()).toBe(false);
    expect(calls).toEqual(["/auth/token/refresh"]);
    wrapper.unmount();
  });

  it("without a token, resending still works from the neutral screen (no login)", async () => {
    let resendCalls = 0;
    apiClient.defaults.adapter = async (config) => {
      if (config.url === "/auth/verify-email/resend") {
        resendCalls += 1;
        expect(JSON.parse(String(config.data))).toEqual({ email: "someone@example.com" });
        return {
          status: 202,
          statusText: "Accepted",
          data: { data: { accepted: true }, meta: {} },
          headers: new AxiosHeaders(),
          config,
        };
      }
      if (config.url === "/auth/token/refresh") {
        throw makeAxiosError(401, { error: { code: "AUTH_REQUIRED", message: "x" } }, config);
      }
      throw new Error(`unexpected call ${config.url}`);
    };

    const { wrapper } = await mountVerify("/auth/verify-email", false, true);

    expect(wrapper.get("h1").text()).toBe("인증 메일 다시 받기");
    expect(wrapper.get("footer a[href='/login']").text()).toBe("로그인");
    expect(wrapper.get("[data-testid='verify-resend-intro']").text()).toContain(
      "인증 메일을 다시 보내 드려요",
    );
    await wrapper.get("#verify-resend-email").setValue("someone@example.com");
    await wrapper.get("form").trigger("submit");
    await flushPromises();

    expect(resendCalls).toBe(1);
    expect(wrapper.get("[data-testid='resend-success']").text()).toContain(
      "가입된 주소라면 새 인증 메일을 보냈어요.",
    );
    wrapper.unmount();
  });

  it("an empty ?token= is a broken link and keeps the expired warning", async () => {
    let verifyCalls = 0;
    apiClient.defaults.adapter = async (config) => {
      if (config.url === "/auth/token/refresh") {
        throw makeAxiosError(401, { error: { code: "AUTH_REQUIRED", message: "x" } }, config);
      }
      verifyCalls += 1;
      throw new Error(`unexpected call ${config.url}`);
    };

    const { wrapper, router } = await mountVerify("/auth/verify-email?token=", false, true);

    expect(verifyCalls).toBe(0);
    expect(router.currentRoute.value.fullPath).toBe("/auth/verify-email");
    expect(wrapper.get("h1").text()).toBe("이메일 인증");
    expect(wrapper.get("[data-testid='verify-failure-msg']").attributes("role")).toBe("alert");
    expect(wrapper.get("[data-testid='verify-failure-msg']").text()).toContain(
      "링크가 만료되었거나 이미 사용되었어요.",
    );
    wrapper.unmount();
  });
});
