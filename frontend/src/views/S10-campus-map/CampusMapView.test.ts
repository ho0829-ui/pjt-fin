import { flushPromises, mount } from "@vue/test-utils";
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
          return {
            data: {
              error: {
                code: "INTERNAL_ERROR",
                message: "일시적 오류",
                details: {},
                trace_id: "tr_map_err",
              },
            },
            status: 500,
            statusText: "Internal Server Error",
            headers: {},
            config,
          };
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
});
