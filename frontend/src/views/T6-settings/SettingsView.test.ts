import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { createPinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as authApi from "@/api/auth";
import { apiClient } from "@/api/client";
import { ApiError } from "@/api/errors";
import { useAuthStore } from "@/stores/auth";

import SettingsView from "./SettingsView.vue";

vi.mock("@/api/auth");

const ME: authApi.Me = {
  id: 1,
  email: "a@example.test",
  nickname: "연구원",
  role: "user",
  email_verified: true,
  auth_provider: "local",
  created_at: "2026-12-01T00:00:00Z",
};

async function mountView(authenticated = true) {
  const pinia = createPinia();
  const auth = useAuthStore(pinia);
  auth.initialized = true;
  if (authenticated) {
    auth.accessToken = "test";
    auth.me = { ...ME };
  }
  const wrapper = mount(SettingsView, {
    global: { plugins: [pinia], stubs: { RouterLink: RouterLinkStub } },
    attachTo: document.body,
  });
  await flushPromises();
  return { wrapper, auth };
}

beforeEach(() => {
  vi.resetAllMocks();
  document.body.innerHTML = "";
  localStorage.clear();
});

describe("T6 설정", () => {
  it("닉네임을 정리해 저장하고 로그인 정보에 반영한다", async () => {
    vi.mocked(authApi.updateNickname).mockResolvedValue({ ...ME, nickname: "새이름" });
    const { wrapper, auth } = await mountView();
    expect(wrapper.find("[data-testid='t6-save']").exists()).toBe(false);
    await wrapper.get("[data-testid='t6-nickname']").setValue(" 새이름 ");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(authApi.updateNickname).toHaveBeenCalledWith("새이름");
    expect(auth.me?.nickname).toBe("새이름");
    expect(wrapper.find("[data-testid='t6-save']").exists()).toBe(false);
  });

  it("규칙에 안 맞으면 보내지 않고, 이미 쓰는 닉네임이면 알려 준다", async () => {
    const { wrapper, auth } = await mountView();
    await wrapper.get("[data-testid='t6-nickname']").setValue("a");
    await wrapper.get("form").trigger("submit");
    expect(authApi.updateNickname).not.toHaveBeenCalled();
    expect(wrapper.get("[data-testid='t6-nickname-error']").text()).toContain("2~12자");

    vi.mocked(authApi.updateNickname).mockRejectedValue(
      new ApiError({ code: "NICKNAME_TAKEN", message: "중복", status: 409 }),
    );
    await wrapper.get("[data-testid='t6-nickname']").setValue("다른이름");
    await wrapper.get("form").trigger("submit");
    await flushPromises();
    expect(wrapper.get("[data-testid='t6-nickname-error']").text()).toContain("이미 사용 중");
    expect(auth.me?.nickname).toBe("연구원");
  });

  it("로그아웃은 한 번 묻고, 취소하면 아무 일도 하지 않는다", async () => {
    const post = vi.spyOn(apiClient, "post").mockResolvedValue({ status: 204 });
    const { wrapper, auth } = await mountView();
    await wrapper.get("[data-testid='t6-logout']").trigger("click");
    await flushPromises();
    expect(document.activeElement).toBe(wrapper.get("[data-testid='t6-cancel']").element);
    await wrapper.get("[data-testid='t6-cancel']").trigger("click");
    expect(post).not.toHaveBeenCalled();

    await wrapper.get("[data-testid='t6-logout']").trigger("click");
    await wrapper.get("[data-testid='t6-confirm']").trigger("click");
    await flushPromises();
    expect(post.mock.calls.map(([url]) => url)).toEqual(["/auth/logout"]);
    expect(auth.isAuthenticated).toBe(false);
    expect(wrapper.find("[data-testid='t6-login']").exists()).toBe(true);
  });

  it("서버가 실패하면 로그인 상태를 유지하고 이유를 보인다", async () => {
    vi.spyOn(apiClient, "post").mockRejectedValue(
      new ApiError({ code: "SERVICE_UNAVAILABLE", message: "점검", status: 503 }),
    );
    const { wrapper, auth } = await mountView();
    await wrapper.get("[data-testid='t6-logout']").trigger("click");
    await wrapper.get("[data-testid='t6-confirm']").trigger("click");
    await flushPromises();
    expect(auth.isAuthenticated).toBe(true);
    expect(wrapper.find("[data-testid='t6-alert-error']").exists()).toBe(true);
  });

  it("탈퇴는 확인한 뒤에만 보내고, Esc는 단말기가 아니라 확인 창을 닫는다", async () => {
    vi.mocked(authApi.deleteAccount).mockResolvedValue();
    const { wrapper, auth } = await mountView();
    await wrapper.get("[data-testid='t6-delete']").trigger("click");
    expect(wrapper.get("[data-testid='t6-alert']").text()).toContain("되돌릴 수 없어요");
    const esc = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    wrapper.get("[data-testid='t6-cancel']").element.dispatchEvent(esc);
    await flushPromises();
    expect(esc.defaultPrevented).toBe(true);
    expect(authApi.deleteAccount).not.toHaveBeenCalled();

    await wrapper.get("[data-testid='t6-delete']").trigger("click");
    await wrapper.get("[data-testid='t6-confirm']").trigger("click");
    await flushPromises();
    expect(authApi.deleteAccount).toHaveBeenCalledOnce();
    expect(auth.me).toBeNull();
  });

  it("비로그인이어도 다크 모드는 바꿀 수 있다", async () => {
    const { wrapper } = await mountView(false);
    const toggle = wrapper.get("[data-testid='t6-dark']");
    const before = toggle.attributes("aria-checked");
    await toggle.trigger("click");
    expect(toggle.attributes("aria-checked")).not.toBe(before);
    expect(wrapper.find("[data-testid='t6-logout']").exists()).toBe(false);
  });
});
