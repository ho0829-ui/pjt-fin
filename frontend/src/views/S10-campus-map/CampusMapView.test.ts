import { flushPromises, mount } from "@vue/test-utils";
import { AxiosError, AxiosHeaders, type InternalAxiosRequestConfig } from "axios";
import { createPinia } from "pinia";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { nextTick } from "vue";
import { createMemoryHistory } from "vue-router";

import type { CampusMapBuilding } from "@/api/campus";
import { apiClient } from "@/api/client";
import type { GbEvent } from "@/api/goldenBell";
import App from "@/App.vue";
import { createCampusRouter } from "@/router";

beforeAll(() => {
  window.scrollTo = () => {};
});

const SAMPLE_BUILDINGS: CampusMapBuilding[] = [
  {
    id: 2,
    slug: "network",
    kind: "lab",
    name: "네트워크 연구동",
    status: "open",
    map_slot: "lab-2",
    theme: "harbor_post_office",
    module_key: null,
    color: "#3B8BEB",
    sort_order: 2,
  },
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
  {
    id: 7,
    slug: "hall",
    kind: "facility",
    name: "대강당",
    status: "open",
    map_slot: "facility-2",
    theme: null,
    module_key: "golden_bell",
    color: "#FFC24B",
    sort_order: 7,
  },
  {
    id: 5,
    slug: "arch",
    kind: "lab",
    name: "컴퓨터구조 연구동",
    status: "planned",
    map_slot: "lab-5",
    theme: null,
    module_key: null,
    color: "#788DA4",
    sort_order: 5,
  },
  {
    id: 12,
    slug: "interview-hall",
    kind: "facility",
    name: "모의 면접장",
    status: "construction",
    map_slot: "facility-7",
    theme: null,
    module_key: "interview_hall",
    color: "#A69E92",
    sort_order: 12,
  },
];

const originalAdapter = apiClient.defaults.adapter;

afterEach(() => {
  apiClient.defaults.adapter = originalAdapter;
  vi.restoreAllMocks();
});

function makeHttpError(
  config: InternalAxiosRequestConfig,
  status: number,
  code: string,
  message: string,
  traceId: string,
): AxiosError {
  return new AxiosError(message, AxiosError.ERR_BAD_RESPONSE, config, undefined, {
    data: {
      error: {
        code,
        message,
        details: {},
        trace_id: traceId,
      },
    },
    status,
    statusText: String(status),
    headers: new AxiosHeaders(),
    config,
  });
}

async function mountMap() {
  const router = createCampusRouter(createMemoryHistory());
  await router.push("/campus");
  await router.isReady();
  const wrapper = mount(App, {
    global: {
      plugins: [createPinia(), router],
    },
  });
  await nextTick();
  return { wrapper, router };
}

describe("CampusMapView (S10)", () => {
  it("shows skeleton pins while loading, then renders sorted pins with coordinates, tokens, and aria-labels", async () => {
    let resolveMap: ((items: CampusMapBuilding[]) => void) | null = null;
    apiClient.defaults.adapter = (config) => {
      if (config.url?.includes("/campus/map")) {
        return new Promise((resolve) => {
          resolveMap = (buildings) =>
            resolve({
              data: { data: { buildings }, meta: {} },
              status: 200,
              statusText: "OK",
              headers: {},
              config,
            });
        });
      }
      return Promise.resolve({
        data: { data: { events: [] as GbEvent[] }, meta: {} },
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      });
    };

    const { wrapper } = await mountMap();
    await flushPromises();
    expect(wrapper.find("[data-testid='campus-map-loading']").exists()).toBe(true);
    expect(wrapper.findAll("[data-testid='map-skeleton-pin']").length).toBeGreaterThan(0);

    resolveMap!(SAMPLE_BUILDINGS);
    await flushPromises();

    expect(wrapper.find("[data-testid='campus-map-loading']").exists()).toBe(false);
    const pins = wrapper.findAll("[data-testid='building-pin']");
    expect(pins).toHaveLength(5);

    // Tab order matches sort_order (1, 2, 5, 7, 12)
    expect(pins.map((p) => p.attributes("data-slug"))).toEqual([
      "os",
      "network",
      "arch",
      "hall",
      "interview-hall",
    ]);

    // Position matches mapSlots.ts and color uses CSS variable token (not HEX)
    const osPin = pins[0]!;
    const osStyle = osPin.attributes("style") ?? "";
    expect(osStyle).toContain("left: 26.5%");
    expect(osStyle).toContain("top: 21%");
    expect(osStyle).toContain("--pin-accent: var(--color-building-os)");
    expect(osStyle.toLowerCase()).not.toContain("#f28c38");
    expect(osPin.find("a").attributes("href")).toBe("/labs/os");
    expect(osPin.find("a").attributes("aria-label")).toBe("운영체제 연구동, 운영 중");

    // Construction & planned pins have dashed/inactive class and status text
    const archPin = pins[2]!;
    expect(archPin.find("a").classes()).toContain("campus-pin--inactive");
    expect(archPin.text()).toContain("예정");
    expect(archPin.find("a").attributes("href")).toBe("/campus/sites/arch");
    expect(archPin.find("a").attributes("aria-label")).toBe("컴퓨터구조 연구동, 예정");

    const interviewPin = pins[4]!;
    expect(interviewPin.find("a").classes()).toContain("campus-pin--inactive");
    expect(interviewPin.text()).toContain("공사 중");
    expect(interviewPin.find("a").attributes("href")).toBe("/campus/sites/interview-hall");
    expect(interviewPin.find("a").attributes("aria-label")).toBe("모의 면접장, 공사 중");

    // Clicking hall when no live golden bell shows notice toast
    const hallButton = pins[3]!.find("button");
    expect(hallButton.exists()).toBe(true);
    await hallButton.trigger("click");
    expect(wrapper.find("[data-testid='campus-notice']").text()).toContain(
      "지금 열린 골든벨이 없어요",
    );

    // Unauthenticated header shows login link pointing to /login?redirect=/campus
    expect(wrapper.find("[data-testid='campus-login-link']").attributes("href")).toBe(
      "/login?redirect=/campus",
    );

    wrapper.unmount();
  });

  it("omits pins with unknown map_slot and logs console.warn", async () => {
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    apiClient.defaults.adapter = async (config) => {
      if (config.url?.includes("/campus/map")) {
        return {
          data: {
            data: {
              buildings: [
                SAMPLE_BUILDINGS[1]!,
                {
                  ...SAMPLE_BUILDINGS[0]!,
                  id: 99,
                  slug: "mystery",
                  name: "알 수 없는 건물",
                  map_slot: "slot-does-not-exist",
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
        data: { data: { events: [] }, meta: {} },
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      };
    };

    const { wrapper } = await mountMap();
    await flushPromises();

    const pins = wrapper.findAll("[data-testid='building-pin']");
    expect(pins).toHaveLength(1);
    expect(pins[0]!.attributes("data-slug")).toBe("os");
    expect(warnSpy).toHaveBeenCalledWith(expect.stringContaining("slot-does-not-exist"));

    wrapper.unmount();
  });

  it("renders ErrorState on map load failure and reloads on retry", async () => {
    let attempts = 0;
    apiClient.defaults.adapter = async (config) => {
      if (config.url?.includes("/campus/map")) {
        attempts += 1;
        if (attempts === 1) {
          throw makeHttpError(config, 500, "INTERNAL_ERROR", "일시적 오류", "tr_map_err");
        }
        return {
          data: { data: { buildings: [SAMPLE_BUILDINGS[1]!] }, meta: {} },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      }
      return {
        data: { data: { events: [] }, meta: {} },
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      };
    };

    const { wrapper } = await mountMap();
    await flushPromises();

    expect(wrapper.find("[data-testid='error-state']").exists()).toBe(true);
    await wrapper.find("[data-testid='error-retry']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='error-state']").exists()).toBe(false);
    expect(wrapper.findAll("[data-testid='building-pin']")).toHaveLength(1);
    expect(attempts).toBe(2);

    wrapper.unmount();
  });

  it("renders EmptyState when building list is empty", async () => {
    apiClient.defaults.adapter = async (config) => ({
      data: {
        data: config.url?.includes("/campus/map") ? { buildings: [] } : { events: [] },
        meta: {},
      },
      status: 200,
      statusText: "OK",
      headers: {},
      config,
    });

    const { wrapper } = await mountMap();
    await flushPromises();

    const empty = wrapper.find("[data-testid='empty-state']");
    expect(empty.exists()).toBe(true);
    expect(empty.text()).toContain("캠퍼스 준비 중");

    wrapper.unmount();
  });

  it("renders live Golden Bell banner with enter link and supports session dismiss", async () => {
    const liveEvent: GbEvent = {
      id: 77,
      title: "겨울 CS 골든벨",
      scheduled_at: new Date(Date.now() - 60_000).toISOString(),
      status: "live",
      question_count: 10,
      time_limit_sec: 15,
      participant_count: 18,
      join_url: "https://external.example.com/do-not-use",
    };

    apiClient.defaults.adapter = async (config) => ({
      data: {
        data: config.url?.includes("/campus/map")
          ? { buildings: SAMPLE_BUILDINGS }
          : { events: [liveEvent] },
        meta: {},
      },
      status: 200,
      statusText: "OK",
      headers: {},
      config,
    });

    const { wrapper } = await mountMap();
    await flushPromises();

    const banner = wrapper.find("[data-testid='golden-bell-banner']");
    expect(banner.exists()).toBe(true);
    expect(banner.attributes("data-kind")).toBe("live");
    expect(banner.text()).toContain("골든벨 진행 중 · 겨울 CS 골든벨 · 참가 18명");
    expect(wrapper.find("[data-testid='golden-bell-enter']").attributes("href")).toBe(
      "/golden-bell/77",
    );

    // Hall pin now links directly to live event
    const hallPin = wrapper.find("[data-testid='building-pin'][data-slug='hall']");
    expect(hallPin.find("a").attributes("href")).toBe("/golden-bell/77");

    // Dismiss hides banner
    await wrapper.find("[data-testid='golden-bell-banner-close']").trigger("click");
    expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);

    wrapper.unmount();
  });

  it("shows scheduled banner only within 24 hours, hides banner on API error while keeping map, and pauses polling when tab is hidden", async () => {
    vi.useFakeTimers();
    const fixedNow = Date.parse("2026-12-20T09:00:00Z");
    vi.setSystemTime(fixedNow);

    let gbCalls = 0;
    let mode: "within24h" | "over24h" | "error" = "within24h";

    apiClient.defaults.adapter = async (config) => {
      if (config.url?.includes("/campus/map")) {
        return {
          data: { data: { buildings: SAMPLE_BUILDINGS }, meta: {} },
          status: 200,
          statusText: "OK",
          headers: {},
          config,
        };
      }
      gbCalls += 1;
      if (mode === "error") {
        throw makeHttpError(config, 503, "SERVICE_UNAVAILABLE", "일시 오류", "tr_gb");
      }
      const events: GbEvent[] =
        mode === "within24h"
          ? [
              {
                id: 11,
                title: "저녁 골든벨",
                scheduled_at: "2026-12-20T11:30:00Z", // 2.5h later -> 20:30 KST
                status: "scheduled",
                question_count: 10,
                time_limit_sec: 15,
                participant_count: 0,
                join_url: "https://example.com/gb/11",
              },
            ]
          : [
              {
                id: 12,
                title: "내일 모레 골든벨",
                scheduled_at: "2026-12-21T10:00:00Z", // 25h later -> hidden
                status: "scheduled",
                question_count: 10,
                time_limit_sec: 15,
                participant_count: 0,
                join_url: "https://example.com/gb/12",
              },
            ];
      return {
        data: { data: { events }, meta: {} },
        status: 200,
        statusText: "OK",
        headers: {},
        config,
      };
    };

    try {
      const { wrapper } = await mountMap();
      await flushPromises();

      expect(gbCalls).toBe(1);
      const banner = wrapper.find("[data-testid='golden-bell-banner']");
      expect(banner.exists()).toBe(true);
      expect(banner.text()).toContain("골든벨 20:30 시작 예정 · 저녁 골든벨");

      // After 60s, polls again -> over24h hides banner
      mode = "over24h";
      await vi.advanceTimersByTimeAsync(60_000);
      await flushPromises();
      expect(gbCalls).toBe(2);
      expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);

      // Hide tab -> polling stops even after 180s
      Object.defineProperty(document, "hidden", { configurable: true, value: true });
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(180_000);
      await flushPromises();
      expect(gbCalls).toBe(2);

      // Show tab again with API error -> banner stays hidden, map pins remain healthy
      mode = "error";
      Object.defineProperty(document, "hidden", { configurable: true, value: false });
      document.dispatchEvent(new Event("visibilitychange"));
      await flushPromises();
      expect(gbCalls).toBe(3);
      expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);
      expect(wrapper.findAll("[data-testid='building-pin']")).toHaveLength(5);

      wrapper.unmount();
    } finally {
      Object.defineProperty(document, "hidden", { configurable: true, value: false });
      vi.useRealTimers();
    }
  });

  it("opens terminal at /campus/terminal/home via FAB while keeping map mounted, and renders mobile building list", async () => {
    apiClient.defaults.adapter = async (config) => ({
      data: {
        data: config.url?.includes("/campus/map")
          ? { buildings: SAMPLE_BUILDINGS }
          : { events: [] },
        meta: {},
      },
      status: 200,
      statusText: "OK",
      headers: {},
      config,
    });

    const { wrapper, router } = await mountMap();
    await flushPromises();

    // Mobile building list (d-md-none) renders all 5 buildings in sort_order with same target rules
    const mobileList = wrapper.find("[data-testid='mobile-building-list']");
    expect(mobileList.exists()).toBe(true);
    expect(mobileList.classes()).toContain("d-md-none");
    const mobileItems = mobileList.findAll("[data-testid='mobile-building-item']");
    expect(mobileItems).toHaveLength(5);
    expect(mobileItems[0]!.find("a").attributes("href")).toBe("/labs/os");
    expect(mobileItems[2]!.find("a").attributes("href")).toBe("/campus/sites/arch");
    expect(mobileItems[4]!.find("a").attributes("href")).toBe("/campus/sites/interview-hall");

    // Clicking hall row in mobile list emits the same notice toast
    await mobileItems[3]!.find("button").trigger("click");
    expect(wrapper.find("[data-testid='campus-notice']").text()).toContain(
      "지금 열린 골든벨이 없어요",
    );

    // Terminal FAB links to /campus/terminal/home and keeps map shell mounted behind TerminalFrame
    const terminalLink = wrapper.find("[data-testid='open-terminal-btn']");
    expect(terminalLink.attributes("href")).toBe("/campus/terminal/home");
    const mapElement = wrapper.find("[data-testid='campus-map']").element;

    await router.push("/campus/terminal/home");
    await flushPromises();
    expect(wrapper.find("[data-testid='terminal-frame']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='campus-map']").element).toBe(mapElement);

    wrapper.unmount();
  });
});
