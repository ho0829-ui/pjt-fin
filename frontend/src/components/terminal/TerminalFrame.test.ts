import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { createMemoryHistory, createRouter, type RouteRecordRaw } from "vue-router";

import { placeholderView } from "@/router/routes";

import TerminalFrame from "./TerminalFrame.vue";

const READY = { template: "<div data-testid='ready-view' />" };
const TERMINAL_CHILDREN = [
  ["home", "T1"],
  ["ta", "T2"],
  ["assignments", "T3"],
  ["metro", "T4"],
  ["my-lab", "T5"],
  ["settings", "T6"],
] as const;

async function mountFrame(
  readyNames: readonly string[],
  start = "/campus/terminal/home",
  extraRoutes: RouteRecordRaw[] = [],
) {
  const children: RouteRecordRaw[] = TERMINAL_CHILDREN.map(([path, name]) => ({
    path,
    name,
    component: readyNames.includes(name) ? READY : placeholderView,
    meta: { screenIds: [name], title: name, owner: "B", layout: "terminal" },
  }));
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/campus", name: "S10", component: { template: "<div />" } },
      { path: "/campus/terminal", name: "terminal", component: TerminalFrame, children },
      ...extraRoutes,
    ],
  });
  await router.push(start);
  await router.isReady();
  const wrapper = mount(TerminalFrame, {
    global: { plugins: [router], stubs: { RouterView: true } },
    attachTo: document.body,
  });
  await flushPromises();
  return { wrapper, router };
}

describe("TerminalFrame — 준비 안 된 메뉴", () => {
  it("자리표시 화면으로 가는 빠른 링크·하단 탭은 비활성 '준비 중' 항목으로 그린다", async () => {
    const { wrapper } = await mountFrame(["T1", "T3", "T6"]);

    for (const id of ["T3"]) {
      const link = wrapper.get(`[data-testid='terminal-link-${id}']`);
      expect(link.element.tagName).toBe("A");
      expect(link.attributes("aria-disabled")).toBeUndefined();
    }
    for (const id of ["T1", "T6"]) {
      const tab = wrapper.get(`[data-testid='terminal-tab-${id}']`);
      expect(tab.element.tagName).toBe("A");
    }

    const t2 = wrapper.get("[data-testid='terminal-link-T2']");
    expect(t2.element.tagName).toBe("SPAN");
    expect(t2.attributes("aria-disabled")).toBe("true");
    expect(t2.attributes("href")).toBeUndefined();
    expect(t2.attributes("tabindex")).toBeUndefined();
    expect(t2.attributes("aria-label")).toBe("조교 (준비 중)");
    expect(t2.text()).toContain("준비 중");

    for (const id of ["T4", "T5"]) {
      const tab = wrapper.get(`[data-testid='terminal-tab-${id}']`);
      expect(tab.element.tagName).toBe("SPAN");
      expect(tab.attributes("aria-disabled")).toBe("true");
      expect(tab.classes()).toContain("terminal-item--disabled");
      expect(tab.text()).toContain("준비 중");
    }
    wrapper.unmount();
  });

  it("비활성 항목을 눌러도 이동하지 않고, 키보드 포커스 대상(링크·버튼)에서 빠진다", async () => {
    const { wrapper, router } = await mountFrame(["T1"]);

    await wrapper.get("[data-testid='terminal-tab-T4']").trigger("click");
    await wrapper.get("[data-testid='terminal-link-T2']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/campus/terminal/home");

    const focusable = wrapper
      .findAll("a[href], button, [tabindex]:not([tabindex='-1'])")
      .map((el) => el.attributes("data-testid") ?? el.text());
    expect(focusable).not.toContain("terminal-tab-T4");
    expect(focusable).not.toContain("terminal-link-T2");
    expect(focusable).toContain("terminal-tab-T1");
    wrapper.unmount();
  });

  it("모두 준비되면 모든 항목이 링크다", async () => {
    const { wrapper } = await mountFrame(TERMINAL_CHILDREN.map(([, name]) => name));
    expect(wrapper.findAll("[aria-disabled='true']")).toHaveLength(0);
    expect(wrapper.get("[data-testid='terminal-tab-T4']").attributes("href")).toBe(
      "/campus/terminal/metro",
    );
    expect(wrapper.get("[data-testid='terminal-link-T2']").attributes("href")).toBe(
      "/campus/terminal/ta",
    );
    wrapper.unmount();
  });

  it("자리표시 탭(T4 노선도)에서 열어도 그 탭은 비활성이다(지연 로드 후에도)", async () => {
    const { wrapper, router } = await mountFrame(["T1", "T3"], "/campus/terminal/metro");
    expect(router.currentRoute.value.path).toBe("/campus/terminal/metro");

    const metro = wrapper.get("[data-testid='terminal-tab-T4']");
    expect(metro.element.tagName).toBe("SPAN");
    expect(metro.attributes("aria-disabled")).toBe("true");
    expect(metro.attributes("href")).toBeUndefined();
    expect(metro.text()).toContain("준비 중");

    // 다른 자리표시 화면에 들렀다 와도 그대로
    await router.push("/campus/terminal/settings");
    await router.push("/campus/terminal/home");
    await flushPromises();
    expect(wrapper.get("[data-testid='terminal-tab-T6']").attributes("aria-disabled")).toBe("true");
    expect(wrapper.get("[data-testid='terminal-tab-T4']").attributes("aria-disabled")).toBe("true");
    expect(wrapper.get("[data-testid='terminal-tab-T1']").element.tagName).toBe("A");
    wrapper.unmount();
  });

  it("앱을 열면 홈 화면은 뒤에서 멈추고(inert), 아래쪽 막대로 홈에 돌아온다", async () => {
    const { wrapper, router } = await mountFrame(["T1", "T2"], "/campus/terminal/ta");
    const home = () => wrapper.get("[data-testid='terminal-tabs']").element.parentElement!;
    expect(home().hasAttribute("inert")).toBe(true);

    await wrapper.get("[data-testid='terminal-tab-T1']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/campus/terminal/home");
    expect(home().hasAttribute("inert")).toBe(false);
    wrapper.unmount();
  });
});

describe("TerminalFrame — 바깥을 눌러 닫기", () => {
  it("지도 빈 곳을 누르면 닫히고, 단말기 안이나 바깥 버튼을 누르면 그대로 있다", async () => {
    const { wrapper, router } = await mountFrame(["T1"]);
    const outside = document.createElement("div");
    outside.innerHTML = "<button type='button'>밤 풍경</button><p>지도</p>";
    document.body.append(outside);

    await wrapper.get("[data-testid='terminal-tabs']").trigger("click");
    outside.querySelector("button")!.click();
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/campus/terminal/home");

    outside.querySelector("p")!.click();
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/campus");

    outside.remove();
    wrapper.unmount();
  });
});

describe("TerminalFrame — 내 연구실 탭", () => {
  const myLab = (component: RouteRecordRaw["component"]): RouteRecordRaw[] => [
    { path: "/my-lab", name: "S20", component } as RouteRecordRaw,
  ];
  const TAB = "[data-testid='terminal-tab-T5']";

  it("T5가 자리표시인 동안 S20 `/my-lab`으로 보낸다", async () => {
    const { wrapper, router } = await mountFrame(["T1"], undefined, myLab(READY));
    const tab = wrapper.get(TAB);
    expect(tab.element.tagName).toBe("A");
    expect(tab.attributes("href")).toBe("/my-lab");
    expect(tab.text()).toBe("내 연구실");

    await tab.trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("S20");
    wrapper.unmount();
  });

  it("T5가 실제 화면이 되면 T5로 간다", async () => {
    const { wrapper } = await mountFrame(["T1", "T5"], undefined, myLab(READY));
    expect(wrapper.get(TAB).attributes("href")).toBe("/campus/terminal/my-lab");
    wrapper.unmount();
  });

  it("T5와 S20이 모두 자리표시면 비활성 '준비 중'이다", async () => {
    const { wrapper } = await mountFrame(["T1"], undefined, myLab(placeholderView));
    const tab = wrapper.get(TAB);
    expect(tab.element.tagName).toBe("SPAN");
    expect(tab.attributes("aria-disabled")).toBe("true");
    expect(tab.text()).toContain("준비 중");
    wrapper.unmount();
  });
});
