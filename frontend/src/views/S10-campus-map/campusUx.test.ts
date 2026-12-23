import { flushPromises, mount } from "@vue/test-utils";
import type { AxiosResponse, InternalAxiosRequestConfig } from "axios";
import { createPinia } from "pinia";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { createMemoryHistory } from "vue-router";

import { apiClient } from "@/api/client";
import App from "@/App.vue";
import { createCampusRouter } from "@/router";
import { placeholderView } from "@/router/routes";
import { useAuthStore } from "@/stores/auth";
import InterestOnboardingView from "@/views/T7-onboarding/InterestOnboardingView.vue";

import CampusScene from "./CampusScene.vue";

const building = (id: number, slug: string, kind: string, name: string, slot: string) => ({
  id,
  slug,
  kind,
  name,
  status: "open",
  map_slot: slot,
  theme: null,
  module_key: slug === "hall" ? "golden_bell" : null,
  color: null,
  sort_order: id,
});
const BUILDINGS = [
  building(1, "os", "lab", "운영체제 연구동", "lab-1"),
  {
    ...building(6, "control-room", "facility", "관제실", "facility-1"),
    module_key: "control_room",
  },
  building(7, "hall", "facility", "대강당", "facility-2"),
];
const EXPERIMENTS = [
  { slug: "cpu-scheduling", title: "CPU 스케줄링 실험실" },
  { slug: "file-system", title: "파일 시스템" },
];

const originalAdapter = apiClient.defaults.adapter;

function serve(
  options: {
    buildingFails?: boolean;
    progressFails?: boolean;
    noProgress?: boolean;
    recommendationFails?: boolean;
    /** 관심사를 저장한 뒤 추천이 바뀐다 */
    recommendAfterInterests?: string;
  } = {},
): string[] {
  const calls: string[] = [];
  let interestsSaved = false;
  apiClient.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    const url = config.url ?? "";
    calls.push(url);
    const ok = (data: unknown): AxiosResponse => ({
      data: { data, meta: {} },
      status: 200,
      statusText: "OK",
      headers: {},
      config,
    });
    if (url.includes("/campus/map")) return ok({ buildings: BUILDINGS });
    if (url.includes("/buildings/")) {
      if (options.buildingFails) throw new Error("network");
      return ok({ ...BUILDINGS[0], experiments: EXPERIMENTS });
    }
    if (url.includes("/me/progress")) {
      if (options.progressFails) throw new Error("network");
      if (options.noProgress) return ok({ progress: [] });
      return ok({
        progress: [
          { experiment_slug: "cpu-scheduling", status: "completed", last_visited_at: null },
          { experiment_slug: "file-system", status: "in_progress", last_visited_at: null },
        ],
      });
    }
    if (url.includes("/clicks")) return ok({});
    if (url.includes("/me/interests")) {
      interestsSaved = true;
      return ok({ preferred_buildings: [], goal: "interview", level: "beginner" });
    }
    if (url.includes("/recommendations")) {
      if (options.recommendationFails) throw new Error("network");
      return ok({
        recommendations: [
          {
            log_id: 31,
            rank: 1,
            reason: "",
            experiment: {
              ...EXPERIMENTS[1],
              ...(interestsSaved && options.recommendAfterInterests
                ? { slug: options.recommendAfterInterests }
                : {}),
              building_slug: "os",
            },
          },
        ],
      });
    }
    return ok({ events: [] });
  };
  return calls;
}

async function mountCampus(loggedIn = false, { controlRoomReady = true } = {}) {
  const router = createCampusRouter(createMemoryHistory());
  if (!controlRoomReady) {
    const { path, meta } = router.getRoutes().find((route) => route.name === "S24")!;
    router.addRoute({ path, name: "S24", meta, component: placeholderView });
  }
  await router.push("/campus");
  await router.isReady();
  const pinia = createPinia();
  const auth = useAuthStore(pinia);
  if (loggedIn) {
    auth.$patch({ accessToken: "test-token", me: { id: 1, nickname: "연구원" } });
  }
  auth.initialized = true;
  const wrapper = mount(App, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router, auth };
}

beforeAll(() => {
  window.scrollTo = () => {};
});

afterEach(() => {
  apiClient.defaults.adapter = originalAdapter;
  window.sessionStorage.clear();
  window.localStorage.clear();
});

describe("S10 처음 온 사용자와 돌아온 사용자 안내", () => {
  it("로그인 전에는 첫 실험을 권하고 진행도를 요청하지 않는다", async () => {
    const calls = serve();
    const { wrapper } = await mountCampus();

    const guide = wrapper.find("[data-testid='campus-start-guide']");
    expect(guide.attributes("data-kind")).toBe("first");
    expect(guide.text()).toContain("CPU 스케줄링 실험실");
    // 실험 화면의 순서(실험 → 문제)와 같다
    expect(guide.findAll("li").map((step) => step.text())).toEqual([
      "1 연구동 고르기",
      "2 직접 실험하기",
      "3 문제 풀기",
    ]);
    expect(wrapper.find("[data-testid='campus-guide-action']").attributes("href")).toBe(
      "/experiments/cpu-scheduling",
    );
    expect(wrapper.find("[data-testid='building-item']").text()).toContain("실험 2개");
    expect(calls.some((url) => url.includes("/me/"))).toBe(false);
    wrapper.unmount();
  });

  it("로그인하면 하던 실험과 연구동 진행도를 보여 준다", async () => {
    serve();
    const { wrapper, auth } = await mountCampus(true);
    expect(auth.isAuthenticated).toBe(true);

    const guide = wrapper.find("[data-testid='campus-start-guide']");
    expect(guide.attributes("data-kind")).toBe("continue");
    expect(guide.text()).toContain("전체 2개 중 1개 완료");
    expect(wrapper.find("[data-testid='campus-guide-action']").attributes("href")).toBe(
      "/experiments/file-system",
    );
    expect(wrapper.find("[data-testid='building-item']").text()).toContain("1 / 2 완료");
    wrapper.unmount();
  });

  it("로그인했고 하던 실험이 없으면 추천 API의 첫 실험을 권하고 클릭을 기록한다", async () => {
    const calls = serve({ noProgress: true });
    const { wrapper } = await mountCampus(true);
    const action = wrapper.find("[data-testid='campus-guide-action']");
    expect(action.attributes("href")).toBe("/experiments/file-system");
    // 실험 화면까지 띄우지 않고 클릭 기록만 확인한다
    await action.trigger("click", { ctrlKey: true });
    await flushPromises();
    expect(calls).toContain("/recommendations/31/clicks");
    wrapper.unmount();
  });

  it("추천을 못 받으면 아직 안 끝낸 첫 실험을 권하고, 하던 실험이 있으면 추천을 요청하지 않는다", async () => {
    serve({ noProgress: true, recommendationFails: true });
    const failed = await mountCampus(true);
    expect(failed.wrapper.find("[data-testid='campus-guide-action']").attributes("href")).toBe(
      "/experiments/cpu-scheduling",
    );
    failed.wrapper.unmount();

    const calls = serve();
    const running = await mountCampus(true);
    expect(calls.some((url) => url.includes("/recommendations"))).toBe(false);
    running.wrapper.unmount();
  });

  /** 단말기의 관심사 문답(T7)을 끝까지 답하고 저장한다. 캠퍼스는 뒤에 떠 있는 채다. */
  async function saveInterests({ wrapper, router }: Awaited<ReturnType<typeof mountCampus>>) {
    await router.push("/campus/terminal/onboarding");
    await vi.waitFor(() =>
      expect(wrapper.findComponent(InterestOnboardingView).exists()).toBe(true),
    );
    await flushPromises();
    const t7 = wrapper.findComponent(InterestOnboardingView);
    await t7.get("[data-testid='t7-next']").trigger("click");
    await t7.get("[data-testid='t7-goal-interview'] input").setValue(true);
    await t7.get("[data-testid='t7-next']").trigger("click");
    await t7.get("[data-testid='t7-level-beginner'] input").setValue(true);
    await t7.get("[data-testid='t7-save']").trigger("click");
    await flushPromises();
  }

  it("관심사를 저장하면 새로고침 없이 추천만 한 번 다시 읽어 안내를 바꾼다", async () => {
    const calls = serve({ noProgress: true, recommendAfterInterests: "cpu-scheduling" });
    const campus = await mountCampus(true);
    const href = () =>
      campus.wrapper.find("[data-testid='campus-guide-action']").attributes("href");
    expect(href()).toBe("/experiments/file-system");

    const before = calls.length;
    await saveInterests(campus);
    expect(href()).toBe("/experiments/cpu-scheduling");
    const after = calls.slice(before);
    expect(after.filter((url) => url.includes("/recommendations"))).toHaveLength(1);
    expect(after.some((url) => url.includes("/me/progress"))).toBe(false);
    campus.wrapper.unmount();
  });

  it("하던 실험이 있으면 관심사를 저장해도 추천을 요청하지 않는다", async () => {
    const calls = serve();
    const campus = await mountCampus(true);
    await saveInterests(campus);
    expect(calls).toContain("/me/interests");
    expect(calls.some((url) => url.includes("/recommendations"))).toBe(false);
    campus.wrapper.unmount();
  });

  it("부가 정보를 못 받아도 지도와 목록은 그대로 쓴다", async () => {
    serve({ buildingFails: true });
    const { wrapper } = await mountCampus();
    expect(wrapper.find("[data-testid='campus-start-guide']").exists()).toBe(false);
    expect(wrapper.findAll("[data-testid='building-pin']")).toHaveLength(BUILDINGS.length);
    expect(wrapper.findAll("[data-testid='building-item']")).toHaveLength(BUILDINGS.length);
    wrapper.unmount();
  });
});

describe("S10 지도 조작", () => {
  it("핀을 가리키면 설명 카드를 띄우고, 떠나면 닫는다", async () => {
    serve();
    const { wrapper } = await mountCampus();
    const pin = wrapper.find("[data-testid='building-pin'][data-slug='os']");
    expect(wrapper.find("[data-testid='building-preview']").exists()).toBe(false);

    await pin.trigger("pointerenter");
    const preview = wrapper.find("[data-testid='building-preview']");
    expect(preview.text()).toContain("운영체제 연구동");
    expect(preview.text()).toContain("실험 2개");

    await pin.trigger("pointerleave");
    expect(wrapper.find("[data-testid='building-preview']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("목록을 가리키면 지도의 같은 건물만 강조한다", async () => {
    serve();
    const { wrapper } = await mountCampus();
    await wrapper.find("[data-testid='building-item'] a").trigger("pointerenter");
    expect(wrapper.findAll(".campus-pin--highlighted")).toHaveLength(1);
    expect(wrapper.find("[data-slug='os'] .campus-pin").classes("campus-pin--highlighted")).toBe(
      true,
    );
    expect(wrapper.find("[data-testid='building-preview']").exists()).toBe(false);
    wrapper.unmount();
  });

  it("3D 건물을 누르면 핀과 같은 규칙으로 이동하거나 안내한다", async () => {
    serve();
    const { wrapper, router } = await mountCampus();
    const scene = wrapper.findComponent(CampusScene);

    scene.vm.$emit("select", "facility-2");
    await flushPromises();
    expect(wrapper.find("[data-testid='campus-notice']").exists()).toBe(true);
    expect(router.currentRoute.value.path).toBe("/campus");

    scene.vm.$emit("select", "lab-1");
    await flushPromises();
    await router.isReady();
    await expect.poll(() => router.currentRoute.value.path).toBe("/labs/os");
    wrapper.unmount();
  });

  it("아직 화면이 없는 시설은 3D 건물과 목록 모두 이동하지 않고 안내한다", async () => {
    serve();
    const { wrapper, router } = await mountCampus(false, { controlRoomReady: false });
    wrapper.findComponent(CampusScene).vm.$emit("select", "facility-1");
    await flushPromises();
    expect(wrapper.find("[data-testid='campus-notice']").text()).toContain("준비 중인 시설이에요");
    expect(router.currentRoute.value.path).toBe("/campus");
    const row = wrapper
      .findAll("[data-testid='building-item']")
      .find((item) => item.text().includes("관제실"));
    expect(row?.find("a").exists()).toBe(false);
    wrapper.unmount();
  });

  it("낮·밤을 바꾸면 버튼 이름과 풍경이 함께 바뀐다", async () => {
    window.localStorage.setItem("s10-campus-time", "day");
    serve();
    const { wrapper } = await mountCampus();
    const toggle = wrapper.find("[data-testid='campus-time-toggle']");
    expect(toggle.attributes("aria-label")).toBe("밤 풍경으로 바꾸기");
    expect(wrapper.findAll("[data-testid='campus-scene'] img")).toHaveLength(1);

    await toggle.trigger("click");
    expect(toggle.attributes("aria-label")).toBe("낮 풍경으로 바꾸기");
    expect(wrapper.find("[data-testid='campus-scene']").classes()).toContain("campus-scene--night");
    expect(wrapper.findAll("[data-testid='campus-scene'] img")).toHaveLength(2);
    expect(window.localStorage.getItem("s10-campus-time")).toBe("night");
    wrapper.unmount();
  });
});
