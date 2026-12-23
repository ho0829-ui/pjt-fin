import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import { apiClient } from "@/api/client";
import App from "@/App.vue";
import { createCampusRouter } from "@/router";

beforeAll(() => {
  window.scrollTo = () => {};
});

const ALL_43_SCREEN_IDS = [
  // A. 진입·인증 (6)
  "S01",
  "S02",
  "S03",
  "S04",
  "S05",
  "S06",
  // B. 캠퍼스·실험 (5)
  "S10",
  "S11",
  "S12",
  "S13",
  "S14",
  // C. 연구원 단말기 (7)
  "T1",
  "T2",
  "T3",
  "T4",
  "T5",
  "T6",
  "T7",
  // D. 시설·커뮤니티 (11)
  "S20",
  "S21",
  "S22",
  "S26",
  "S27",
  "S23",
  "S28",
  "S29",
  "S30",
  "S24",
  "S25",
  // E. 골든벨 (7)
  "G1",
  "G2",
  "G3",
  "G4",
  "G5",
  "G6",
  "G7",
  // F. 관리자 (4)
  "A1",
  "A2",
  "A3",
  "A4",
  // G. 공통 (3)
  "E01",
  "E02",
  "E03",
] as const;

const EXPECTED_ROUTE_PATHS: Array<{ path: string; screenIds: string[]; owner: "A" | "B" }> = [
  { path: "/", screenIds: ["S01"], owner: "A" },
  { path: "/login", screenIds: ["S02"], owner: "A" },
  { path: "/signup", screenIds: ["S03"], owner: "A" },
  { path: "/auth/verify-email", screenIds: ["S04"], owner: "A" },
  { path: "/auth/password", screenIds: ["S05"], owner: "A" },
  { path: "/auth/google/done", screenIds: ["S06"], owner: "A" },
  { path: "/campus", screenIds: ["S10"], owner: "B" },
  { path: "/campus/enter/:slug", screenIds: ["S11"], owner: "B" },
  { path: "/labs/:slug", screenIds: ["S12"], owner: "B" },
  { path: "/experiments/:slug", screenIds: ["S13"], owner: "B" },
  { path: "/experiments/:slug/result", screenIds: ["S14"], owner: "B" },
  { path: "/campus/terminal/home", screenIds: ["T1"], owner: "B" },
  { path: "/campus/terminal/ta", screenIds: ["T2"], owner: "A" },
  { path: "/campus/terminal/assignments", screenIds: ["T3"], owner: "A" },
  { path: "/campus/terminal/metro", screenIds: ["T4"], owner: "B" },
  { path: "/campus/terminal/my-lab", screenIds: ["T5"], owner: "B" },
  { path: "/campus/terminal/settings", screenIds: ["T6"], owner: "B" },
  { path: "/campus/terminal/onboarding", screenIds: ["T7"], owner: "B" },
  { path: "/my-lab", screenIds: ["S20"], owner: "B" },
  { path: "/library", screenIds: ["S21"], owner: "A" },
  { path: "/library/docs/:slug", screenIds: ["S21"], owner: "A" },
  { path: "/lounge", screenIds: ["S22"], owner: "A" },
  { path: "/lounge/posts/:id", screenIds: ["S26"], owner: "A" },
  { path: "/lounge/write", screenIds: ["S27"], owner: "A" },
  { path: "/lounge/posts/:id/edit", screenIds: ["S27"], owner: "A" },
  { path: "/conference", screenIds: ["S23"], owner: "B" },
  { path: "/conference/:id", screenIds: ["S28"], owner: "B" },
  { path: "/conference/submit", screenIds: ["S29"], owner: "B" },
  { path: "/researchers/:nickname", screenIds: ["S30"], owner: "B" },
  { path: "/control-room", screenIds: ["S24"], owner: "A" },
  { path: "/campus/sites/:slug", screenIds: ["S25"], owner: "B" },
  { path: "/golden-bell/:eventId", screenIds: ["G1", "G2", "G3", "G4", "G5", "G6"], owner: "A" },
  { path: "/golden-bell/:eventId/host", screenIds: ["G7"], owner: "A" },
  { path: "/admin/golden-bell", screenIds: ["A1"], owner: "A" },
  { path: "/admin/conference", screenIds: ["A2"], owner: "B" },
  { path: "/admin/content", screenIds: ["A3"], owner: "A" },
  { path: "/admin/ai", screenIds: ["A4"], owner: "A" },
  { path: "/:pathMatch(.*)*", screenIds: ["E01"], owner: "B" },
  { path: "/errors/ai-budget", screenIds: ["E02"], owner: "B" },
  { path: "/maintenance", screenIds: ["E03"], owner: "B" },
];

describe("route table (43 screens)", () => {
  it("registers all 43 screen IDs with exact paths from 05-screens.md and no unexpected duplicates", () => {
    expect(ALL_43_SCREEN_IDS).toHaveLength(43);

    const router = createCampusRouter(createMemoryHistory());
    const registered = router.getRoutes().filter((r) => (r.meta.screenIds?.length ?? 0) > 0);

    const counts = new Map<string, number>();
    for (const route of registered) {
      for (const id of route.meta.screenIds) {
        counts.set(id, (counts.get(id) ?? 0) + 1);
      }
    }

    for (const id of ALL_43_SCREEN_IDS) {
      const expectedCount = id === "S21" || id === "S27" ? 2 : 1;
      expect(counts.get(id), `screenId ${id} registration count`).toBe(expectedCount);
    }

    expect(counts.size).toBe(43);

    for (const expected of EXPECTED_ROUTE_PATHS) {
      const found = registered.find((r) => r.path === expected.path);
      expect(found, `route for ${expected.path} should exist`).toBeDefined();
      expect(found?.meta.screenIds).toEqual(expected.screenIds);
      expect(found?.meta.owner).toBe(expected.owner);
    }
  });

  it("nests T1-T7 under /campus while keeping S11 and S25 as top-level routes", () => {
    const router = createCampusRouter(createMemoryHistory());

    const t1Resolved = router.resolve("/campus/terminal/home");
    expect(t1Resolved.matched.map((m) => m.name)).toEqual(["S10", "terminal", "T1"]);

    const s11Resolved = router.resolve("/campus/enter/os");
    expect(s11Resolved.matched.map((m) => m.name)).toEqual(["S11"]);

    const s25Resolved = router.resolve("/campus/sites/arch");
    expect(s25Resolved.matched.map((m) => m.name)).toEqual(["S25"]);

    const s29Resolved = router.resolve("/conference/submit");
    expect(s29Resolved.matched.map((m) => m.name)).toEqual(["S29"]);

    const s28Resolved = router.resolve("/conference/42");
    expect(s28Resolved.matched.map((m) => m.name)).toEqual(["S28"]);
  });
});

describe("routing & terminal frame behavior", () => {
  it("routes unknown paths to E01 view and updates document.title", async () => {
    const router = createCampusRouter(createMemoryHistory());
    await router.push("/does-not-exist-path");
    await router.isReady();

    const wrapper = mount(App, {
      global: { plugins: [createPinia(), router] },
    });
    await flushPromises();

    expect(router.currentRoute.value.name).toBe("E01");
    expect(document.title).toContain("페이지를 찾을 수 없어요");
    expect(wrapper.find("[data-testid='view-e01']").exists()).toBe(true);
    expect(wrapper.find("a[href='/campus']").exists()).toBe(true);
    expect(wrapper.find("a[href='/']").exists()).toBe(true);
  });

  it("preserves S10 shell DOM node across terminal open/tab-switch/close and handles ESC/focus accessibility", async () => {
    const originalAdapter = apiClient.defaults.adapter;
    apiClient.defaults.adapter = async (config) => {
      if (config.url?.includes("/campus/map")) {
        return {
          data: {
            data: {
              buildings: [
                {
                  id: 1,
                  slug: "os",
                  kind: "lab",
                  name: "운영체제 연구동",
                  status: "open",
                  map_slot: "lab-1",
                  theme: "engine_room",
                  module_key: null,
                  color: "#F28C38",
                  sort_order: 1,
                },
              ],
            },
            meta: {},
          },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      }
      return {
        data: { data: { events: [], concepts: [] }, meta: {} },
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      };
    };

    try {
      const router = createCampusRouter(createMemoryHistory());
      await router.push("/campus");
      await router.isReady();

      const wrapper = mount(App, {
        global: {
          plugins: [createPinia(), router],
        },
        attachTo: document.body,
      });
      await flushPromises();

      const shellBeforeOpen = wrapper.find("[data-testid='campus-shell']").element;
      // 단말기 버튼의 대상은 준비된 첫 단말기 화면이라 바뀔 수 있으므로 href가 아닌 testid로 찾는다.
      const openLink = wrapper.find("[data-testid='open-terminal-btn']").element as HTMLElement;
      openLink.focus();
      expect(document.activeElement).toBe(openLink);

      await router.push("/campus/terminal/home");
      await flushPromises();

      const frame = wrapper.find("[data-testid='terminal-frame']");
      expect(wrapper.find("[data-testid='campus-shell']").element).toBe(shellBeforeOpen);
      expect(frame.exists()).toBe(true);
      expect(frame.attributes("aria-modal")).toBe("true");
      expect(document.activeElement).toBe(frame.element);
      expect(wrapper.find("[data-testid='campus-map']").exists()).toBe(true);
      expect(wrapper.find("[data-testid='building-pin']").exists()).toBe(true);
      expect(wrapper.find("[data-testid='view-t1']").exists()).toBe(true);
      expect(wrapper.text()).toContain("단말기 홈");

      // Tab switch keeps the same S10 shell node
      await router.push("/campus/terminal/metro");
      await flushPromises();
      expect(wrapper.find("[data-testid='campus-shell']").element).toBe(shellBeforeOpen);
      expect(wrapper.find("[data-testid='view-t4']").exists()).toBe(true);

      // IME composing ESC must not close terminal
      const imeEsc = new KeyboardEvent("keydown", { key: "Escape", isComposing: true });
      window.dispatchEvent(imeEsc);
      await flushPromises();
      expect(router.currentRoute.value.path).toBe("/campus/terminal/metro");

      // Already defaultPrevented ESC must not close terminal
      const preventedEsc = new KeyboardEvent("keydown", { key: "Escape", cancelable: true });
      preventedEsc.preventDefault();
      window.dispatchEvent(preventedEsc);
      await flushPromises();
      expect(router.currentRoute.value.path).toBe("/campus/terminal/metro");

      // Normal ESC closes terminal back to /campus, keeps S10 shell node, and restores focus
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
      await flushPromises();

      expect(router.currentRoute.value.path).toBe("/campus");
      expect(wrapper.find("[data-testid='terminal-frame']").exists()).toBe(false);
      expect(wrapper.find("[data-testid='campus-shell']").element).toBe(shellBeforeOpen);
      expect(document.activeElement).toBe(openLink);

      wrapper.unmount();
    } finally {
      apiClient.defaults.adapter = originalAdapter;
    }
  });

  it("routes /errors/ai-budget to E02 (ignoring ?hint= query, allowing history.state.hint, safe back fallback) and /maintenance to E03", async () => {
    const router = createCampusRouter(createMemoryHistory());
    await router.push("/errors/ai-budget?hint=spoofed-text");
    await router.isReady();

    const wrapper = mount(App, {
      global: { plugins: [createPinia(), router] },
    });
    await flushPromises();

    expect(router.currentRoute.value.name).toBe("E02");
    expect(wrapper.find("[data-testid='view-e02']").exists()).toBe(true);
    expect(wrapper.find("h1").text()).toContain("오늘 AI 사용 한도에 도달했어요");
    expect(wrapper.text()).not.toContain("spoofed-text");
    expect(wrapper.find("[data-testid='ai-fallback-hint']").exists()).toBe(false);

    // Without in-app back history, 돌아가기 goes to /campus
    await wrapper.find("[data-testid='e02-back']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/campus");

    // Passing hint via history.state renders static hint
    await router.push({
      name: "E02",
      state: { hint: "준비 큐 순서를 먼저 살펴보세요.", back: "/campus" },
    });
    await flushPromises();
    expect(wrapper.find("[data-testid='ai-fallback-hint']").text()).toContain(
      "준비 큐 순서를 먼저 살펴보세요.",
    );
    expect(wrapper.find("[data-testid='ai-fallback-hint']").text()).toContain("기본 힌트");

    // With in-app back history (/campus -> E02), 돌아가기 calls router.back() to return to /campus
    const backSpy = vi.spyOn(router, "back");
    await wrapper.find("[data-testid='e02-back']").trigger("click");
    await flushPromises();
    expect(backSpy).toHaveBeenCalledTimes(1);
    expect(router.currentRoute.value.path).toBe("/campus");

    await router.push("/maintenance");
    await flushPromises();
    expect(router.currentRoute.value.name).toBe("E03");
    expect(wrapper.find("[data-testid='view-e03']").exists()).toBe(true);
  });

  it("renders actual auth views (not ScreenPlaceholder) on S02-S06 routes", async () => {
    const originalAdapter = apiClient.defaults.adapter;
    apiClient.defaults.adapter = () => new Promise(() => {});

    try {
      const checks: Array<{ path: string; testId: string }> = [
        { path: "/login", testId: "view-s02" },
        { path: "/signup", testId: "view-s03" },
        { path: "/auth/verify-email", testId: "view-s04" },
        { path: "/auth/password", testId: "view-s05" },
        { path: "/auth/google/done?code=c&state=s", testId: "view-s06" },
      ];

      for (const { path, testId } of checks) {
        const router = createCampusRouter(createMemoryHistory());
        await router.push(path);
        await router.isReady();

        const wrapper = mount(App, {
          global: { plugins: [createPinia(), router] },
        });
        await flushPromises();

        expect(wrapper.find(`[data-testid='${testId}']`).exists(), path).toBe(true);
        expect(wrapper.find("[data-testid='screen-placeholder']").exists(), path).toBe(false);
        wrapper.unmount();
      }
    } finally {
      apiClient.defaults.adapter = originalAdapter;
    }
  });
});
