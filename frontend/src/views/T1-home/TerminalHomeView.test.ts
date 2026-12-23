import { flushPromises, mount } from "@vue/test-utils";
import { createPinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as advisorApi from "@/api/advisor";
import { ApiError } from "@/api/errors";
import * as goldenBellApi from "@/api/goldenBell";
import * as recApi from "@/api/recommendations";
import { useAuthStore } from "@/stores/auth";

import TerminalHomeView from "./TerminalHomeView.vue";

vi.mock("@/api/advisor");
vi.mock("@/api/goldenBell");
vi.mock("@/api/recommendations");

const RECOMMENDATION = {
  log_id: 11,
  rank: 1,
  reason: "처음 시작하기 좋은 입문 실험이에요",
  experiment: {
    slug: "array-list",
    title: "배열과 연결 리스트",
    building_slug: "ds",
    type_key: "panel",
    difficulty: 1,
    is_flagship: false,
  },
} as unknown as recApi.RecommendationItem;

const serverError = () => new ApiError({ code: "INTERNAL_ERROR", message: "오류", status: 500 });

async function mountHome(authenticated: boolean) {
  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/campus/terminal/home", component: TerminalHomeView },
      { path: "/campus/terminal/assignments", component: stub },
      { path: "/campus/terminal/onboarding", component: stub },
      { path: "/experiments/:slug", component: stub },
      { path: "/login", component: stub },
    ],
  });
  await router.push("/campus/terminal/home");
  const pinia = createPinia();
  const auth = useAuthStore(pinia);
  auth.initialized = true;
  if (authenticated) {
    auth.accessToken = "test";
    auth.me = { nickname: "연구원" } as typeof auth.me;
  }
  const wrapper = mount(TerminalHomeView, { global: { plugins: [pinia, router] } });
  await flushPromises();
  return { wrapper, router };
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(recApi.getRecommendations).mockResolvedValue([RECOMMENDATION]);
  vi.mocked(recApi.recordRecommendationClick).mockResolvedValue({} as never);
  vi.mocked(goldenBellApi.getGoldenBellEvents).mockResolvedValue([]);
  vi.mocked(advisorApi.getTodayReviews).mockResolvedValue({
    service_date: "2026-12-22",
    total: 3,
    reviews: [{ concept_name: "교착 상태" }],
  } as unknown as advisorApi.TodayReviewsResponse);
  vi.mocked(advisorApi.listAdvisorAssignments).mockResolvedValue({
    assignments: [{ experiment_title: "CPU 스케줄링 실험실" }, { experiment_title: "해시" }],
    nextCursor: null,
  } as unknown as advisorApi.AdvisorAssignmentsPage);
});

describe("T1 단말기 홈", () => {
  it("로그인하면 복습·과제 수를 보이고, 과제 수를 앱 아이콘 숫자로 알린다", async () => {
    const { wrapper } = await mountHome(true);
    expect(wrapper.get("[data-testid='t1-reviews']").text()).toContain("3");
    expect(wrapper.get("[data-testid='t1-reviews']").text()).toContain("교착 상태");
    expect(wrapper.get("[data-testid='t1-assignments']").text()).toContain("CPU 스케줄링 실험실");
    expect(wrapper.emitted("assignments")).toEqual([[2]]);
  });

  it("비로그인이면 추천은 보이고, 복습·과제는 부르지 않고 로그인으로 안내한다", async () => {
    const { wrapper } = await mountHome(false);
    expect(wrapper.find("[data-testid='t1-rec-array-list']").exists()).toBe(true);
    expect(advisorApi.getTodayReviews).not.toHaveBeenCalled();
    expect(advisorApi.listAdvisorAssignments).not.toHaveBeenCalled();
    expect(wrapper.get("[data-testid='t1-assignments-login']").attributes("href")).toBe(
      "/login?redirect=/campus/terminal/home",
    );
  });

  it("추천을 누르면 클릭을 기록하고 실험으로 간다. 기록이 실패해도 이동한다", async () => {
    vi.mocked(recApi.recordRecommendationClick).mockRejectedValue(serverError());
    const { wrapper, router } = await mountHome(false);
    await wrapper.get("[data-testid='t1-rec-array-list']").trigger("click");
    await flushPromises();
    expect(recApi.recordRecommendationClick).toHaveBeenCalledWith(11);
    expect(router.currentRoute.value.path).toBe("/experiments/array-list");
  });

  it("추천이 여럿이면 버튼과 점으로 넘기고, 하나면 넘기는 버튼이 없다", async () => {
    const one = await mountHome(false);
    expect(one.wrapper.find("[data-testid='t1-rec-next']").exists()).toBe(false);
    expect(one.wrapper.find("[data-testid='t1-rec-dot']").exists()).toBe(false);

    vi.mocked(recApi.getRecommendations).mockResolvedValue(
      ["a", "b", "c"].map((slug, i) => ({
        ...RECOMMENDATION,
        log_id: i,
        experiment: { ...RECOMMENDATION.experiment, slug, title: `실험 ${slug}` },
      })),
    );
    const { wrapper } = await mountHome(false);
    const strip = wrapper.get<HTMLElement>("[data-testid='t1-recommendations']");
    [...strip.element.children].forEach((card, i) =>
      Object.defineProperty(card, "offsetLeft", { value: 20 + i * 300 }),
    );
    const scrollTo = vi.fn(({ left }: ScrollToOptions) => {
      strip.element.scrollLeft = left!;
      strip.element.dispatchEvent(new Event("scroll"));
    });
    strip.element.scrollTo = scrollTo as typeof strip.element.scrollTo;
    const current = () =>
      wrapper
        .findAll("[data-testid='t1-rec-dot']")
        .findIndex((dot) => dot.attributes("aria-current") === "true");
    expect(current()).toBe(0);

    await wrapper.get("[data-testid='t1-rec-next']").trigger("click");
    expect(current()).toBe(1);
    await wrapper.findAll("[data-testid='t1-rec-dot']")[2]!.trigger("click");
    expect(current()).toBe(2);
    // 끝에서 더 넘기면 처음으로 돈다
    await wrapper.get("[data-testid='t1-rec-next']").trigger("click");
    expect(current()).toBe(0);
    await wrapper.get("[data-testid='t1-rec-prev']").trigger("click");
    expect(current()).toBe(2);
    // 밀어서 넘겨도 점이 따라온다
    strip.element.scrollLeft = 310;
    await strip.trigger("scroll");
    expect(current()).toBe(1);
  });

  it("추천이 실패하면 다시 시도할 수 있고, 비어 있으면 관심사 문답으로 안내한다", async () => {
    vi.mocked(recApi.getRecommendations).mockRejectedValueOnce(serverError());
    const { wrapper } = await mountHome(false);
    vi.mocked(recApi.getRecommendations).mockResolvedValue([]);
    await wrapper.get("[data-testid='t1-rec-error'] button").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='t1-rec-empty']").attributes("href")).toBe(
      "/campus/terminal/onboarding",
    );
  });

  it("과제만 실패하면 그 위젯만 오류를 보이고 다시 불러온다", async () => {
    vi.mocked(advisorApi.listAdvisorAssignments).mockRejectedValueOnce(serverError());
    const { wrapper } = await mountHome(true);
    expect(wrapper.find("[data-testid='t1-reviews']").exists()).toBe(true);
    await wrapper.get("[data-testid='t1-assignments-error'] button").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='t1-assignments']").text()).toContain("2");
  });

  it("진행 중인 골든벨이 있으면 알림을 띄운다", async () => {
    vi.mocked(goldenBellApi.getGoldenBellEvents).mockResolvedValue([
      { id: 1, title: "1회 골든벨", status: "live", scheduled_at: new Date().toISOString() },
    ] as unknown as goldenBellApi.GbEvent[]);
    const { wrapper } = await mountHome(false);
    expect(wrapper.get("[data-testid='t1-golden-bell']").text()).toContain("1회 골든벨");
  });
});
