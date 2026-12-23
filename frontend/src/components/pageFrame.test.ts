import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import App from "@/App.vue";
import HomeButton from "@/components/HomeButton.vue";
import PageBar from "@/components/PageBar.vue";
import { createCampusRouter } from "@/router";
import { useAuthStore } from "@/stores/auth";

beforeAll(() => {
  window.scrollTo = () => {};
});

let pinia = createPinia();
beforeEach(() => {
  pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().initialized = true;
});

async function openApp(path: string) {
  const router = createCampusRouter(createMemoryHistory());
  await router.push(path);
  await router.isReady();
  return mount(App, {
    shallow: true,
    global: { plugins: [pinia, router], stubs: { AppHeader: false, RouterLink: false } },
  });
}

describe("모든 화면의 상단 줄", () => {
  it("일반 화면에는 하나를 두고, 직접 두는 캠퍼스 지도와 전체 화면·단말기에는 두지 않는다", async () => {
    for (const path of ["/", "/lounge", "/labs/os", "/login"]) {
      expect((await openApp(path)).findAll("[data-testid='app-header']"), path).toHaveLength(1);
    }
    for (const path of ["/campus", "/campus/enter/os", "/campus/terminal/home"]) {
      expect((await openApp(path)).findAll("[data-testid='app-header']"), path).toHaveLength(0);
    }
  });

  it("로그인 링크는 보던 화면으로 돌아오게 하고, 로그인 화면에서는 숨긴다", async () => {
    const lounge = await openApp("/lounge");
    expect(lounge.get("[data-testid='campus-login-link']").attributes("href")).toBe(
      "/login?redirect=/lounge",
    );
    const login = await openApp("/login");
    expect(login.find("[data-testid='campus-login-link']").exists()).toBe(false);
  });

  it("보던 화면의 쿼리까지 로그인 뒤 돌아올 주소에 싣는다", async () => {
    const wrapper = await openApp("/experiments/cpu-scheduling?assignment=3&x=1");
    const href = wrapper.get("[data-testid='campus-login-link']").attributes("href") ?? "";
    expect(new URL(href, "http://localhost").searchParams.get("redirect")).toBe(
      "/experiments/cpu-scheduling?assignment=3&x=1",
    );
  });

  it("어느 화면에서나 로고를 누르면 홈으로 간다", async () => {
    const brand = "[data-testid='app-header-brand']";
    for (const path of ["/lounge", "/labs/os", "/experiments/cpu-scheduling"]) {
      const wrapper = await openApp(path);
      expect(wrapper.get(brand).attributes("href"), path).toBe("/campus");
      await wrapper.get(brand).trigger("click");
      await flushPromises();
      expect(wrapper.vm.$router.currentRoute.value.path, path).toBe("/campus");
    }
  });

  it("나가기 전에 묻는 화면에서는 로고도 홈 버튼과 같은 창을 열고, 그 화면을 떠나면 묻지 않는다", async () => {
    const wrapper = await openApp("/lounge");
    const brand = wrapper.get("[data-testid='app-header-brand']");
    const path = () => wrapper.vm.$router.currentRoute.value.path;
    const original = HTMLDialogElement.prototype.showModal;
    const showModal = vi.fn();
    HTMLDialogElement.prototype.showModal = showModal;
    const button = mount(HomeButton, {
      props: { message: "진행이 저장되지 않아요." },
      global: { plugins: [wrapper.vm.$router] },
    });

    await brand.trigger("click");
    await flushPromises();
    expect(showModal).toHaveBeenCalledOnce();
    expect(path()).toBe("/lounge");

    button.unmount();
    await brand.trigger("click");
    await flushPromises();
    expect(showModal).toHaveBeenCalledOnce();
    expect(path()).toBe("/campus");
    HTMLDialogElement.prototype.showModal = original;
  });
});

describe("관리자 링크", () => {
  it("관리자에게만 보인다", async () => {
    const link = "[data-testid='app-header-admin']";
    expect((await openApp("/lounge")).find(link).exists()).toBe(false);
    for (const role of ["user", "admin"] as const) {
      useAuthStore().setSession({
        access_token: "test-access",
        token_type: "Bearer",
        expires_in: 900,
        user: {
          id: 1,
          email: "header@example.com",
          nickname: "연구원",
          role,
          email_verified: true,
          auth_provider: "local",
          created_at: "2026-12-01T00:00:00Z",
        },
      });
      const wrapper = await openApp("/lounge");
      expect(wrapper.find(link).exists(), role).toBe(role === "admin");
    }
  });
});

describe("PageBar", () => {
  it("물을 문장이 없으면 홈은 바로 가는 링크, 있으면 확인 창을 여는 버튼이다", () => {
    const router = createCampusRouter(createMemoryHistory());
    const open = mount(PageBar, { props: { title: "라운지" }, global: { plugins: [router] } });
    expect(open.get("[data-testid='home-button']").attributes("href")).toBe("/campus");
    expect(open.find("dialog").exists()).toBe(false);

    const asking = mount(PageBar, {
      props: { title: "운영체제 연구동", homeMessage: "캠퍼스 지도로 가요." },
      global: { plugins: [router] },
    });
    expect(asking.get("[data-testid='home-button']").element.tagName).toBe("BUTTON");
    expect(asking.get("dialog").text()).toContain("캠퍼스 지도로 가요.");
  });
});
