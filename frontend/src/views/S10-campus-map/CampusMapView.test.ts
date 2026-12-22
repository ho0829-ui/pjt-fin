import { flushPromises, mount } from "@vue/test-utils";
import {
  AxiosError,
  AxiosHeaders,
  type AxiosResponse,
  CanceledError,
  type InternalAxiosRequestConfig,
} from "axios";
import { createPinia } from "pinia";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { nextTick } from "vue";
import {
  createMemoryHistory,
  type RouteComponent,
  type RouteRecordRaw,
  type Router,
} from "vue-router";

import type { CampusMapBuilding } from "@/api/campus";
import { apiClient } from "@/api/client";
import type { GbEvent } from "@/api/goldenBell";
import App from "@/App.vue";
import { createCampusRouter } from "@/router";
import { placeholderView } from "@/router/routes";
import { useAuthStore } from "@/stores/auth";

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

function okResponse<T>(config: InternalAxiosRequestConfig, data: T): AxiosResponse {
  return { data: { data, meta: {} }, status: 200, statusText: "OK", headers: {}, config };
}

function makeGbEvent(overrides: Partial<GbEvent>): GbEvent {
  return {
    id: 1,
    title: "CS 골든벨",
    scheduled_at: "2026-12-20T12:00:00Z",
    status: "scheduled",
    question_count: 10,
    time_limit_sec: 15,
    participant_count: 0,
    join_url: "https://external.example.com/gb/1",
    ...overrides,
  };
}

function setDocumentHidden(hidden: boolean): void {
  Object.defineProperty(document, "hidden", { configurable: true, value: hidden });
  document.dispatchEvent(new Event("visibilitychange"));
}

const READY_STUB = { template: "<div data-testid='ready-stub' />" };

/**
 * 지정한 이름의 라우트 컴포넌트를 바꾼다(같은 이름으로 addRoute하면 교체된다).
 * 자리표시 여부에 따라 링크가 바뀌므로, 링크·안내를 확인하는 테스트는 main의 현재 상태에 기대지 않고
 * 대상 화면을 "준비됨"(READY_STUB) 또는 "자리표시"(placeholderView)로 정해 두고 확인한다.
 */
function replaceRouteComponents(
  router: Router,
  names: readonly string[],
  component: RouteComponent | (() => Promise<unknown>),
): void {
  for (const name of names) {
    const record = router.getRoutes().find((r) => r.name === name);
    if (!record) throw new Error(`route ${name} not found`);
    const replaced = { path: record.path, name, meta: record.meta, component } as RouteRecordRaw;
    // 단말기 화면(T1~T7)은 `terminal` 자식 라우트라 부모 아래로 다시 넣는다.
    if (record.path.startsWith("/campus/terminal/")) {
      router.addRoute("terminal", replaced);
    } else {
      router.addRoute(replaced);
    }
  }
}

/**
 * 지도의 핀·목록·배너·단말기 버튼이 가리키는 화면. 링크 규칙을 확인하는 기존 테스트는
 * 이 화면들이 "준비됨"이라고 두고 본다(main에서 아직 자리표시여도 같은 기대가 유지된다).
 * 자리표시일 때의 막다른 길 처리는 아래 "자리표시 화면으로 가는 막다른 길" 묶음에서 따로 확인한다.
 */
const LINK_TARGET_ROUTES = [
  "S12",
  "S20",
  "S21",
  "S22",
  "S23",
  "S24",
  "S25",
  "G1-G6",
  "T1",
] as const;

async function mountMap({
  authInitialized = true,
  readyRoutes = LINK_TARGET_ROUTES,
  placeholderRoutes = [],
}: {
  authInitialized?: boolean;
  /** 실제 화면이 있는 것으로 바꿀 라우트 이름(기본: LINK_TARGET_ROUTES) */
  readyRoutes?: readonly string[];
  /** 자리표시로 되돌릴 라우트 이름 */
  placeholderRoutes?: readonly string[];
} = {}) {
  const router = createCampusRouter(createMemoryHistory());
  replaceRouteComponents(router, readyRoutes, READY_STUB);
  replaceRouteComponents(router, placeholderRoutes, placeholderView);
  await router.push("/campus");
  await router.isReady();
  const pinia = createPinia();
  const auth = useAuthStore(pinia);
  // 앱 시작 시 main.ts의 restoreSession()이 끝난 상태(비로그인)를 기본으로 둔다
  auth.initialized = authInitialized;
  const wrapper = mount(App, {
    global: {
      plugins: [pinia, router],
    },
  });
  await nextTick();
  return { wrapper, router, auth };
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
    expect(osStyle).toContain("left: 31.5%");
    expect(osStyle).toContain("top: 34%");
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
      if (config.url?.includes("/buildings/")) {
        return okResponse(config, { experiments: [] });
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

  it("opens terminal at /campus/terminal/home via FAB while keeping map mounted, and renders building directory", async () => {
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

    // Building directory renders all 5 buildings (labs first, then facilities) with same target rules
    const directory = wrapper.find("[data-testid='building-directory']");
    expect(directory.exists()).toBe(true);
    const directoryItems = directory.findAll("[data-testid='building-item']");
    expect(directoryItems).toHaveLength(5);
    expect(directoryItems[0]!.find("a").attributes("href")).toBe("/labs/os");
    expect(directoryItems[2]!.find("a").attributes("href")).toBe("/campus/sites/arch");
    expect(directoryItems[4]!.find("a").attributes("href")).toBe("/campus/sites/interview-hall");

    // Clicking hall row in the directory emits the same notice toast
    await directoryItems[3]!.find("button").trigger("click");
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

  it("shows 곧 시작 banner and hall notice for an overdue scheduled event, then switches to live (Minor 3)", async () => {
    vi.useFakeTimers();
    const fixedNow = Date.parse("2026-12-20T09:00:00Z");
    vi.setSystemTime(fixedNow);
    let events: GbEvent[] = [
      makeGbEvent({
        id: 31,
        title: "데모 골든벨",
        scheduled_at: new Date(fixedNow - 5 * 60_000).toISOString(),
      }),
    ];
    apiClient.defaults.adapter = async (config) =>
      config.url?.includes("/campus/map")
        ? okResponse(config, { buildings: SAMPLE_BUILDINGS })
        : okResponse(config, { events });

    try {
      const { wrapper } = await mountMap();
      await flushPromises();

      const banner = wrapper.find("[data-testid='golden-bell-banner']");
      expect(banner.attributes("data-kind")).toBe("starting");
      expect(banner.text()).toContain("골든벨 곧 시작 · 데모 골든벨");
      expect(wrapper.find("[data-testid='golden-bell-enter']").exists()).toBe(false);

      const hallPin = wrapper.find("[data-testid='building-pin'][data-slug='hall']");
      await hallPin.find("button").trigger("click");
      expect(wrapper.find("[data-testid='campus-notice']").text()).toContain(
        "골든벨이 곧 시작해요",
      );

      events = [{ ...events[0]!, status: "live", participant_count: 4 }];
      await vi.advanceTimersByTimeAsync(60_000);
      await flushPromises();
      expect(wrapper.find("[data-testid='golden-bell-banner']").attributes("data-kind")).toBe(
        "live",
      );
      expect(
        wrapper.find("[data-testid='building-pin'][data-slug='hall'] a").attributes("href"),
      ).toBe("/golden-bell/31");

      wrapper.unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps the banner when an overlapping golden bell request is canceled (Minor 4)", async () => {
    const liveEvent = makeGbEvent({ id: 41, title: "진행 회차", status: "live" });
    const pending: Array<{
      config: InternalAxiosRequestConfig;
      resolve: (res: AxiosResponse) => void;
    }> = [];
    let gbCalls = 0;
    apiClient.defaults.adapter = (config) => {
      if (config.url?.includes("/campus/map")) {
        return Promise.resolve(okResponse(config, { buildings: SAMPLE_BUILDINGS }));
      }
      if (config.url?.includes("/buildings/")) {
        return Promise.resolve(okResponse(config, { experiments: [] }));
      }
      gbCalls += 1;
      if (gbCalls === 1) {
        return Promise.resolve(okResponse(config, { events: [liveEvent] }));
      }
      // 이후 요청은 붙잡아 두고, 취소되면 CanceledError로 거절한다
      return new Promise((resolve, reject) => {
        const signal = config.signal as AbortSignal | undefined;
        signal?.addEventListener("abort", () => {
          reject(new CanceledError(undefined, undefined, config));
        });
        pending.push({ config, resolve });
      });
    };

    try {
      const { wrapper } = await mountMap();
      await flushPromises();
      expect(wrapper.find("[data-testid='golden-bell-banner']").attributes("data-kind")).toBe(
        "live",
      );

      // 탭 숨김→복귀를 두 번 빠르게: 두 번째 복귀가 첫 요청을 취소한다
      setDocumentHidden(true);
      setDocumentHidden(false);
      await flushPromises();
      setDocumentHidden(true);
      setDocumentHidden(false);
      await flushPromises();

      expect(pending).toHaveLength(2);
      expect((pending[0]!.config.signal as AbortSignal).aborted).toBe(true);
      expect((pending[1]!.config.signal as AbortSignal).aborted).toBe(false);
      // 취소된 요청이 배너를 지우지 않는다
      expect(wrapper.find("[data-testid='golden-bell-banner']").attributes("data-kind")).toBe(
        "live",
      );
      expect(
        wrapper.find("[data-testid='building-pin'][data-slug='hall'] a").attributes("href"),
      ).toBe("/golden-bell/41");

      pending[1]!.resolve(okResponse(pending[1]!.config, { events: [liveEvent] }));
      await flushPromises();
      expect(wrapper.find("[data-testid='golden-bell-banner']").attributes("data-kind")).toBe(
        "live",
      );

      wrapper.unmount();
    } finally {
      Object.defineProperty(document, "hidden", { configurable: true, value: false });
    }
  });

  it("remembers dismissal per kind:event.id so a dismissed scheduled banner reappears as live (Nit 1)", async () => {
    vi.useFakeTimers();
    const fixedNow = Date.parse("2026-12-20T09:00:00Z");
    vi.setSystemTime(fixedNow);
    const scheduled = makeGbEvent({
      id: 61,
      title: "저녁 골든벨",
      scheduled_at: "2026-12-20T11:30:00Z",
    });
    let events: GbEvent[] = [scheduled];
    apiClient.defaults.adapter = async (config) =>
      config.url?.includes("/campus/map")
        ? okResponse(config, { buildings: SAMPLE_BUILDINGS })
        : okResponse(config, { events });

    try {
      const { wrapper } = await mountMap();
      await flushPromises();
      expect(wrapper.find("[data-testid='golden-bell-banner']").attributes("data-kind")).toBe(
        "scheduled",
      );

      await wrapper.find("[data-testid='golden-bell-banner-close']").trigger("click");
      expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);

      // 같은 예정 회차가 다시 와도 닫힌 상태를 유지한다
      await vi.advanceTimersByTimeAsync(60_000);
      await flushPromises();
      expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);

      // 같은 회차가 진행 중이 되면 다시 보인다
      events = [{ ...scheduled, status: "live", participant_count: 9 }];
      await vi.advanceTimersByTimeAsync(60_000);
      await flushPromises();
      const banner = wrapper.find("[data-testid='golden-bell-banner']");
      expect(banner.attributes("data-kind")).toBe("live");
      expect(banner.text()).toContain("골든벨 진행 중 · 저녁 골든벨 · 참가 9명");

      // live 배너를 닫으면 live:61이 숨겨진다
      await wrapper.find("[data-testid='golden-bell-banner-close']").trigger("click");
      await vi.advanceTimersByTimeAsync(60_000);
      await flushPromises();
      expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);

      wrapper.unmount();
    } finally {
      vi.useRealTimers();
    }
  });

  it("hides both login and nickname until auth is initialized, keeping a same-size placeholder (Nit 3)", async () => {
    apiClient.defaults.adapter = async (config) =>
      config.url?.includes("/campus/map")
        ? okResponse(config, { buildings: SAMPLE_BUILDINGS })
        : okResponse(config, { events: [] });

    const { wrapper, auth } = await mountMap({ authInitialized: false });
    await flushPromises();

    const placeholder = wrapper.find("[data-testid='campus-auth-placeholder']");
    expect(placeholder.exists()).toBe(true);
    expect(placeholder.attributes("aria-hidden")).toBe("true");
    expect(placeholder.classes()).toEqual(
      expect.arrayContaining(["btn", "btn-sm", "px-3", "campus-auth-placeholder"]),
    );
    expect(wrapper.find("[data-testid='campus-login-link']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='campus-mylab-link']").exists()).toBe(false);

    // 세션 복구 완료(로그인) → 닉네임 링크만 보인다
    auth.setSession({
      access_token: "placeholder",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "nit3@example.com",
        nickname: "연구원",
        role: "user",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-01T00:00:00Z",
      },
    });
    await nextTick();
    expect(wrapper.find("[data-testid='campus-auth-placeholder']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='campus-login-link']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='campus-mylab-link']").text()).toBe("연구원");

    wrapper.unmount();
  });

  describe("survived mutation guards", () => {
    it("restarts 60s polling after the tab becomes visible again and stops after unmount (M17, M20)", async () => {
      vi.useFakeTimers();
      vi.setSystemTime(Date.parse("2026-12-20T09:00:00Z"));
      let gbCalls = 0;
      apiClient.defaults.adapter = async (config) => {
        if (config.url?.includes("/campus/map")) {
          return okResponse(config, { buildings: SAMPLE_BUILDINGS });
        }
        if (config.url?.includes("/buildings/")) {
          return okResponse(config, { experiments: [] });
        }
        gbCalls += 1;
        return okResponse(config, { events: [] });
      };

      try {
        const { wrapper } = await mountMap();
        await flushPromises();
        expect(gbCalls).toBe(1);

        await vi.advanceTimersByTimeAsync(60_000);
        expect(gbCalls).toBe(2);

        setDocumentHidden(true);
        await vi.advanceTimersByTimeAsync(120_000);
        expect(gbCalls).toBe(2);

        // 복귀 즉시 1회, 이후 60초마다 다시 호출한다
        setDocumentHidden(false);
        await flushPromises();
        expect(gbCalls).toBe(3);
        await vi.advanceTimersByTimeAsync(60_000);
        expect(gbCalls).toBe(4);
        await vi.advanceTimersByTimeAsync(60_000);
        expect(gbCalls).toBe(5);

        // 언마운트 뒤에는 타이머도 리스너도 남지 않는다
        wrapper.unmount();
        await vi.advanceTimersByTimeAsync(180_000);
        expect(gbCalls).toBe(5);
        setDocumentHidden(true);
        setDocumentHidden(false);
        await vi.advanceTimersByTimeAsync(60_000);
        expect(gbCalls).toBe(5);
      } finally {
        Object.defineProperty(document, "hidden", { configurable: true, value: false });
        vi.useRealTimers();
      }
    });

    it("hides a live banner when the next golden bell request fails (M23)", async () => {
      vi.useFakeTimers();
      vi.setSystemTime(Date.parse("2026-12-20T09:00:00Z"));
      let fail = false;
      apiClient.defaults.adapter = async (config) => {
        if (config.url?.includes("/campus/map")) {
          return okResponse(config, { buildings: SAMPLE_BUILDINGS });
        }
        if (fail) {
          throw makeHttpError(config, 503, "SERVICE_UNAVAILABLE", "일시 오류", "tr_gb_fail");
        }
        return okResponse(config, {
          events: [makeGbEvent({ id: 71, title: "진행 회차", status: "live" })],
        });
      };

      try {
        const { wrapper } = await mountMap();
        await flushPromises();
        expect(wrapper.find("[data-testid='golden-bell-banner']").attributes("data-kind")).toBe(
          "live",
        );
        expect(
          wrapper.find("[data-testid='building-pin'][data-slug='hall'] a").attributes("href"),
        ).toBe("/golden-bell/71");

        fail = true;
        await vi.advanceTimersByTimeAsync(60_000);
        await flushPromises();
        expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);
        expect(wrapper.find("[data-testid='building-pin'][data-slug='hall'] button").exists()).toBe(
          true,
        );
        expect(wrapper.findAll("[data-testid='building-pin']")).toHaveLength(5);

        wrapper.unmount();
      } finally {
        vi.useRealTimers();
      }
    });

    it("does not refetch the map while opening, switching, and closing the terminal (M26)", async () => {
      let mapCalls = 0;
      apiClient.defaults.adapter = async (config) => {
        if (config.url?.includes("/campus/map")) {
          mapCalls += 1;
          return okResponse(config, { buildings: SAMPLE_BUILDINGS });
        }
        return okResponse(config, { events: [], concepts: [] });
      };

      const { wrapper, router } = await mountMap();
      await flushPromises();
      expect(mapCalls).toBe(1);

      await router.push("/campus/terminal/home");
      await flushPromises();
      expect(wrapper.find("[data-testid='terminal-frame']").exists()).toBe(true);
      await router.push("/campus/terminal/metro");
      await flushPromises();

      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
      await flushPromises();
      expect(router.currentRoute.value.path).toBe("/campus");
      expect(wrapper.find("[data-testid='terminal-frame']").exists()).toBe(false);
      expect(mapCalls).toBe(1);

      wrapper.unmount();
    });

    it("breaks sort_order ties by slug regardless of API order (M30)", async () => {
      const tieA: CampusMapBuilding = {
        ...SAMPLE_BUILDINGS[1]!,
        id: 20,
        slug: "network",
        map_slot: "lab-2",
        sort_order: 3,
      };
      const tieB: CampusMapBuilding = {
        ...SAMPLE_BUILDINGS[1]!,
        id: 10,
        slug: "os",
        map_slot: "lab-1",
        sort_order: 3,
      };
      const tieC: CampusMapBuilding = {
        ...SAMPLE_BUILDINGS[1]!,
        id: 30,
        slug: "db",
        name: "데이터베이스 연구동",
        map_slot: "lab-3",
        sort_order: 3,
      };
      apiClient.defaults.adapter = async (config) =>
        config.url?.includes("/campus/map")
          ? okResponse(config, { buildings: [tieB, tieA, tieC] })
          : okResponse(config, { events: [] });

      const { wrapper } = await mountMap();
      await flushPromises();

      expect(
        wrapper.findAll("[data-testid='building-pin']").map((p) => p.attributes("data-slug")),
      ).toEqual(["db", "network", "os"]);
      expect(
        wrapper
          .findAll("[data-testid='building-item']")
          .map((item) => item.find("a").attributes("href")),
      ).toEqual(["/labs/db", "/labs/network", "/labs/os"]);

      wrapper.unmount();
    });
  });

  describe("자리표시 화면으로 가는 막다른 길", () => {
    function mapAdapter(events: GbEvent[] = []) {
      apiClient.defaults.adapter = async (config) =>
        config.url?.includes("/campus/map")
          ? okResponse(config, { buildings: SAMPLE_BUILDINGS })
          : okResponse(config, { events });
    }

    function signIn(auth: ReturnType<typeof useAuthStore>): void {
      auth.setSession({
        access_token: "placeholder",
        token_type: "Bearer",
        expires_in: 900,
        user: {
          id: 1,
          email: "deadend@example.com",
          nickname: "막다른길",
          role: "user",
          email_verified: true,
          auth_provider: "local",
          created_at: "2026-12-01T00:00:00Z",
        },
      });
    }

    it("단말기 버튼은 준비된 첫 단말기 화면(홈 → 조교 → 과제)으로, 모두 자리표시면 홈으로 연다", async () => {
      const TERMINAL = ["T1", "T2", "T3"];
      const cases: Array<{ ready: string[]; expected: string }> = [
        { ready: [], expected: "/campus/terminal/home" },
        { ready: ["T3"], expected: "/campus/terminal/assignments" },
        { ready: ["T2", "T3"], expected: "/campus/terminal/ta" },
        { ready: ["T1", "T2"], expected: "/campus/terminal/home" },
      ];
      for (const { ready, expected } of cases) {
        mapAdapter();
        const { wrapper } = await mountMap({
          readyRoutes: ready,
          placeholderRoutes: TERMINAL.filter((name) => !ready.includes(name)),
        });
        await flushPromises();
        expect(
          wrapper.get("[data-testid='open-terminal-btn']").attributes("href"),
          ready.join(",") || "none",
        ).toBe(expected);
        wrapper.unmount();
      }
    });

    it("내 연구실(S20)이 자리표시면 닉네임은 링크가 아닌 글자로, 준비되면 링크로 보인다", async () => {
      mapAdapter();
      const { wrapper, auth } = await mountMap({ placeholderRoutes: ["S20"] });
      signIn(auth);
      await flushPromises();
      expect(wrapper.find("[data-testid='campus-mylab-link']").exists()).toBe(false);
      const nickname = wrapper.get("[data-testid='campus-nickname']");
      expect(nickname.element.tagName).toBe("SPAN");
      expect(nickname.text()).toBe("막다른길");
      wrapper.unmount();

      mapAdapter();
      const ready = await mountMap({ readyRoutes: ["S20"] });
      signIn(ready.auth);
      await flushPromises();
      expect(ready.wrapper.get("[data-testid='campus-mylab-link']").attributes("href")).toBe(
        "/my-lab",
      );
      expect(ready.wrapper.find("[data-testid='campus-nickname']").exists()).toBe(false);
      ready.wrapper.unmount();
    });

    it("진행 중 골든벨의 입장 화면(G1)이 자리표시면 배너에 입장 버튼 대신 안내만 보인다", async () => {
      const live = makeGbEvent({
        id: 31,
        status: "live",
        title: "막다른 길 골든벨",
        scheduled_at: new Date(Date.now() - 60_000).toISOString(),
      });
      mapAdapter([live]);
      const { wrapper } = await mountMap({ placeholderRoutes: ["G1-G6"] });
      await flushPromises();

      const banner = wrapper.get("[data-testid='golden-bell-banner']");
      expect(banner.attributes("data-kind")).toBe("live");
      expect(banner.text()).toContain("골든벨 진행 중 · 막다른 길 골든벨");
      expect(wrapper.find("[data-testid='golden-bell-enter']").exists()).toBe(false);
      expect(wrapper.get("[data-testid='golden-bell-not-ready']").text()).toBe(
        "골든벨 화면은 준비 중이에요.",
      );
      // 닫기는 그대로 동작
      await wrapper.get("[data-testid='golden-bell-banner-close']").trigger("click");
      expect(wrapper.find("[data-testid='golden-bell-banner']").exists()).toBe(false);
      wrapper.unmount();
    });

    it("자리표시로 가는 핀·모바일 목록 항목은 링크 대신 안내를 띄우고 이동하지 않는다", async () => {
      const live = makeGbEvent({
        id: 44,
        status: "live",
        scheduled_at: new Date(Date.now() - 60_000).toISOString(),
      });
      const buildings: CampusMapBuilding[] = [
        ...SAMPLE_BUILDINGS,
        {
          id: 9,
          slug: "library",
          kind: "facility",
          name: "도서관",
          status: "open",
          map_slot: "facility-4",
          theme: null,
          module_key: "library",
          color: "#D8BC8E",
          sort_order: 9,
        },
      ];
      apiClient.defaults.adapter = async (config) =>
        config.url?.includes("/campus/map")
          ? okResponse(config, { buildings })
          : okResponse(config, { events: [live] });

      const { wrapper, router } = await mountMap({
        placeholderRoutes: ["S25", "S21", "G1-G6"],
      });
      await flushPromises();
      const pin = (slug: string) =>
        wrapper.get(`[data-testid='building-pin'][data-slug='${slug}']`);

      // 운영 연구동은 그대로 S12 링크
      expect(pin("os").get("a").attributes("href")).toBe("/labs/os");

      const cases: Array<[string, string]> = [
        ["arch", "공사 중인 연구동이에요. 곧 문을 열어요."],
        // 모의 면접장은 시설(kind: facility)이라 시설 문구
        ["interview-hall", "공사 중인 시설이에요. 곧 문을 열어요."],
        ["library", "준비 중인 시설이에요."],
        ["hall", "골든벨 화면은 준비 중이에요."],
      ];
      for (const [slug, message] of cases) {
        expect(pin(slug).find("a").exists(), slug).toBe(false);
        await pin(slug).get("button").trigger("click");
        await flushPromises();
        expect(wrapper.get("[data-testid='campus-notice']").text(), slug).toContain(message);
        expect(router.currentRoute.value.path).toBe("/campus");
      }

      // 모바일 목록도 같은 규칙
      const rows = wrapper
        .get("[data-testid='building-directory']")
        .findAll("[data-testid='building-item']");
      const row = (name: string) => rows.find((r) => r.text().includes(name))!;
      expect(row("운영체제 연구동").get("a").attributes("href")).toBe("/labs/os");
      expect(row("컴퓨터구조 연구동").find("a").exists()).toBe(false);
      await row("컴퓨터구조 연구동").get("button").trigger("click");
      expect(wrapper.get("[data-testid='campus-notice']").text()).toContain(
        "공사 중인 연구동이에요",
      );
      expect(row("도서관").find("a").exists()).toBe(false);
      expect(router.currentRoute.value.path).toBe("/campus");

      wrapper.unmount();
    });

    it("자리표시 화면(도서관·내 연구실)에 한 번 들렀다 돌아와도 핀은 안내, 닉네임은 글자다", async () => {
      const buildings: CampusMapBuilding[] = [
        ...SAMPLE_BUILDINGS,
        {
          id: 9,
          slug: "library",
          kind: "facility",
          name: "도서관",
          status: "open",
          map_slot: "facility-4",
          theme: null,
          module_key: "library",
          color: "#D8BC8E",
          sort_order: 9,
        },
      ];
      apiClient.defaults.adapter = async (config) =>
        config.url?.includes("/campus/map")
          ? okResponse(config, { buildings })
          : okResponse(config, { events: [] });

      const { wrapper, router, auth } = await mountMap({ placeholderRoutes: ["S21", "S20"] });
      signIn(auth);
      await flushPromises();
      const libraryPin = () => wrapper.get("[data-testid='building-pin'][data-slug='library']");
      expect(libraryPin().find("a").exists()).toBe(false);

      // 주소창 직접 입력처럼 자리표시 화면에 들어갔다가 캠퍼스로 돌아온다(지연 로드가 일어남)
      await router.push("/library");
      await flushPromises();
      expect(wrapper.find("[data-testid='screen-placeholder']").exists()).toBe(true);
      await router.push("/my-lab");
      await flushPromises();
      await router.push("/campus");
      await flushPromises();

      expect(libraryPin().find("a").exists()).toBe(false);
      await libraryPin().get("button").trigger("click");
      await flushPromises();
      expect(wrapper.get("[data-testid='campus-notice']").text()).toContain(
        "준비 중인 시설이에요.",
      );
      expect(router.currentRoute.value.path).toBe("/campus");
      expect(wrapper.find("[data-testid='campus-mylab-link']").exists()).toBe(false);
      expect(wrapper.get("[data-testid='campus-nickname']").text()).toBe("막다른길");

      wrapper.unmount();
    });
  });

  describe("로그아웃 버튼", () => {
    const BUTTON = "[data-testid='campus-logout']";

    async function mountSignedIn(
      logout: (config: InternalAxiosRequestConfig) => Promise<AxiosResponse>,
    ) {
      const logoutCalls: string[] = [];
      apiClient.defaults.adapter = async (config) => {
        if (config.url === "/auth/logout") {
          logoutCalls.push(config.method ?? "");
          return logout(config);
        }
        return config.url?.includes("/campus/map")
          ? okResponse(config, { buildings: SAMPLE_BUILDINGS })
          : okResponse(config, { events: [] });
      };
      const mounted = await mountMap({ readyRoutes: [...LINK_TARGET_ROUTES, "S01"] });
      expect(mounted.wrapper.find(BUTTON).exists()).toBe(false);
      mounted.auth.setSession({
        access_token: "placeholder",
        token_type: "Bearer",
        expires_in: 900,
        user: {
          id: 1,
          email: "logout@example.com",
          nickname: "나가는사람",
          role: "user",
          email_verified: true,
          auth_provider: "local",
          created_at: "2026-12-01T00:00:00Z",
        },
      });
      await flushPromises();
      return { ...mounted, logoutCalls };
    }

    it("두 번 눌러도 한 번만 보내고, 끝나면 로그아웃된 채 `/`로 간다", async () => {
      let finish!: () => void;
      const { wrapper, router, auth, logoutCalls } = await mountSignedIn(
        (config) =>
          new Promise((resolve) => {
            finish = () => resolve({ data: "", status: 204, statusText: "", headers: {}, config });
          }),
      );
      const button = wrapper.get(BUTTON);
      expect(button.text()).toBe("로그아웃");
      await button.trigger("click");
      await button.trigger("click");
      await flushPromises();
      expect(logoutCalls).toEqual(["post"]);
      expect(button.attributes("aria-disabled")).toBe("true");
      expect(router.currentRoute.value.path).toBe("/campus");

      finish();
      await vi.waitFor(() => expect(router.currentRoute.value.path).toBe("/"));
      expect(auth.isAuthenticated).toBe(false);
      expect(logoutCalls).toHaveLength(1);
      wrapper.unmount();
    });

    it("실패하면 로그인 상태로 남아 닫을 때까지 알리고, 다시 누르면 로그아웃된다", async () => {
      vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
      try {
        let fail = true;
        const { wrapper, router, auth } = await mountSignedIn(async (config) => {
          if (fail) throw makeHttpError(config, 503, "SERVICE_UNAVAILABLE", "x", "tr_x");
          return { data: "", status: 204, statusText: "", headers: {}, config };
        });
        await wrapper.get(BUTTON).trigger("click");
        await flushPromises();
        const notice = "[data-testid='campus-notice']";
        expect(wrapper.get(notice).text()).toContain("로그아웃하지 못했어요");
        expect(auth.isAuthenticated).toBe(true);
        expect(router.currentRoute.value.path).toBe("/campus");

        vi.advanceTimersByTime(60_000);
        await nextTick();
        expect(wrapper.find(notice).exists()).toBe(true);
        expect(wrapper.get(BUTTON).attributes("aria-disabled")).toBeUndefined();

        vi.useRealTimers();
        fail = false;
        await wrapper.get(BUTTON).trigger("click");
        await vi.waitFor(() => expect(router.currentRoute.value.path).toBe("/"));
        expect(auth.isAuthenticated).toBe(false);
        wrapper.unmount();
      } finally {
        vi.useRealTimers();
      }
    });
  });
});
