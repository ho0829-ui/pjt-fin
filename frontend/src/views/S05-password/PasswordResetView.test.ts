import { flushPromises, mount } from "@vue/test-utils";
import { AxiosError, AxiosHeaders, type AxiosAdapter } from "axios";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import { apiClient } from "@/api/client";
import { createCampusRouter } from "@/router";

import PasswordResetView from "./PasswordResetView.vue";

beforeAll(() => {
  window.scrollTo = () => {};
});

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

  async function mountReset(initialPath = "/auth/password") {
    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createCampusRouter(createMemoryHistory());
    await router.push(initialPath);
    await router.isReady();

    const wrapper = mount(PasswordResetView, {
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    await flushPromises();
    return { wrapper, router };
  }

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

  it("stays in confirm mode after stripping ?token= query and redirects to S02 with PASSWORD_RESET state on 200", async () => {
    const { wrapper, router } = await mountReset("/auth/password?token=tok_reset");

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
    });
    expect(router.options.history.state).toMatchObject({ authNotice: "PASSWORD_RESET" });
    wrapper.unmount();
  });

  it("blocks submit on password mismatch without API call", async () => {
    const { wrapper } = await mountReset("/auth/password?token=tok_reset");
    const adapterSpy = vi.fn();
    apiClient.defaults.adapter = adapterSpy;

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

    // 400 details.new_password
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

    // 400 details.token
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

    // Clicking retry switches back to request mode
    await wrapper.find("[data-testid='reset-retry-request']").trigger("click");
    await flushPromises();
    expect(wrapper.find("#reset-email").exists()).toBe(true);
    wrapper.unmount();
  });
});
