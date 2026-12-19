import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { ApiError } from "@/api/errors";
import * as recApi from "@/api/recommendations";

import RecommendationList from "./RecommendationList.vue";

vi.mock("@/api/recommendations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/recommendations")>();
  return {
    ...actual,
    getRecommendations: vi.fn(),
    recordRecommendationClick: vi.fn(),
  };
});

function makeRec(overrides: Partial<recApi.RecommendationItem> = {}): recApi.RecommendationItem {
  return {
    log_id: 101,
    rank: 1,
    reason: "방금 푼 CPU 스케줄링과 이어지는 핵심 개념이에요.",
    experiment: {
      slug: "deadlock-lab",
      title: "교착 상태 실험실",
      building_slug: "os",
      type_key: "panel",
      difficulty: 2,
      is_flagship: true,
    },
    ...overrides,
  };
}

async function mountRec(props: {
  context: recApi.RecommendationContext;
  experiment?: string;
  post?: number;
  limit?: number;
  title?: string;
}) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/", component: { template: "<div />" } },
      { path: "/campus", name: "S10", component: { template: "<div />" } },
      { path: "/experiments/:slug", name: "S13", component: { template: "<div />" } },
    ],
  });
  await router.push("/");
  await router.isReady();

  const wrapper = mount(RecommendationList, {
    props,
    global: { plugins: [router] },
  });
  return { wrapper, router };
}

describe("RecommendationList", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("context·experiment·limit(11→10 제한) 쿼리로 요청하고 reason·대표 실험·난이도를 표시한다", async () => {
    vi.mocked(recApi.getRecommendations).mockResolvedValue([makeRec()]);

    const { wrapper } = await mountRec({
      context: "result",
      experiment: "cpu-scheduling",
      limit: 11,
    });
    await flushPromises();

    expect(recApi.getRecommendations).toHaveBeenCalledTimes(1);
    expect(recApi.getRecommendations).toHaveBeenCalledWith({
      context: "result",
      experiment: "cpu-scheduling",
      post: undefined,
      limit: 10,
    });
    expect(wrapper.find("[data-testid='rec-title']").text()).toBe("교착 상태 실험실");
    expect(wrapper.find("[data-testid='rec-reason']").text()).toContain("CPU 스케줄링과 이어지는");
    expect(wrapper.find("[data-testid='rec-flagship']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='rec-difficulty']").text()).toContain("2");
  });

  it("카드 클릭과 Enter 키로 clicks POST를 보내고 실패해도 대상 실험으로 이동한다", async () => {
    vi.mocked(recApi.getRecommendations).mockResolvedValue([
      makeRec({
        log_id: 201,
        experiment: {
          slug: "url-journey",
          title: "URL 여행",
          building_slug: "network",
          type_key: "url_journey",
          difficulty: 1,
          is_flagship: false,
        },
      }),
      makeRec({
        log_id: 202,
        rank: 2,
        experiment: {
          slug: "b-tree-index",
          title: "B-Tree 인덱스",
          building_slug: "db",
          type_key: "db_index",
          difficulty: 3,
          is_flagship: true,
        },
      }),
    ]);
    vi.mocked(recApi.recordRecommendationClick).mockRejectedValue(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "클릭 기록 실패" }),
    );

    const { wrapper, router } = await mountRec({ context: "result", experiment: "cpu-scheduling" });
    await flushPromises();

    await wrapper.find("[data-testid='rec-card-url-journey']").trigger("click");
    await flushPromises();
    expect(recApi.recordRecommendationClick).toHaveBeenCalledWith(201);
    expect(router.currentRoute.value.path).toBe("/experiments/url-journey");

    await wrapper.find("[data-testid='rec-card-b-tree-index']").trigger("keydown", {
      key: "Enter",
    });
    await flushPromises();
    expect(recApi.recordRecommendationClick).toHaveBeenCalledWith(202);
    expect(router.currentRoute.value.path).toBe("/experiments/b-tree-index");
  });

  it("빈 목록이면 EmptyState와 캠퍼스 지도 링크를 표시한다", async () => {
    vi.mocked(recApi.getRecommendations).mockResolvedValue([]);

    const { wrapper } = await mountRec({ context: "home" });
    await flushPromises();

    expect(wrapper.find("[data-testid='rec-empty']").exists()).toBe(true);
    expect(wrapper.text()).toContain("추천할 실험이 아직 없어요");
    expect(wrapper.find("[data-testid='rec-campus-btn']").attributes("href")).toBe("/campus");
  });

  it("404·500 오류를 에러 상태로 표시하고 다시 시도로 복구한다", async () => {
    vi.mocked(recApi.getRecommendations)
      .mockRejectedValueOnce(
        new ApiError({ status: 404, code: "NOT_FOUND", message: "아직 준비 중" }),
      )
      .mockResolvedValueOnce([makeRec()]);

    const { wrapper } = await mountRec({ context: "post", post: 7 });
    await flushPromises();

    expect(wrapper.find("[data-testid='rec-error']").exists()).toBe(true);
    await wrapper.find("[data-testid='error-retry']").trigger("click");
    await flushPromises();

    expect(recApi.getRecommendations).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[data-testid='rec-grid']").exists()).toBe(true);
  });

  it("같은 props로 다시 렌더링해도 중복 호출하지 않고, props가 바뀌면 재요청한다", async () => {
    vi.mocked(recApi.getRecommendations).mockResolvedValue([makeRec()]);

    const { wrapper } = await mountRec({
      context: "result",
      experiment: "cpu-scheduling",
      limit: 6,
    });
    await flushPromises();
    expect(recApi.getRecommendations).toHaveBeenCalledTimes(1);

    await wrapper.setProps({
      context: "result",
      experiment: "cpu-scheduling",
      limit: 6,
      title: "바뀐 제목만",
    });
    await flushPromises();
    expect(recApi.getRecommendations).toHaveBeenCalledTimes(1);

    await wrapper.setProps({ experiment: "hash-table" });
    await flushPromises();
    expect(recApi.getRecommendations).toHaveBeenCalledTimes(2);
  });

  it("클릭 POST가 끝나지 않아도 대상 실험으로 즉시 이동한다 (R2)", async () => {
    vi.mocked(recApi.getRecommendations).mockResolvedValue([
      makeRec({
        log_id: 301,
        experiment: {
          slug: "page-replacement",
          title: "페이지 교체",
          building_slug: "os",
          type_key: "panel",
          difficulty: 2,
          is_flagship: false,
        },
      }),
    ]);
    vi.mocked(recApi.recordRecommendationClick).mockImplementation(() => new Promise(() => {}));

    const { wrapper, router } = await mountRec({ context: "result", experiment: "cpu-scheduling" });
    await flushPromises();

    const card = wrapper.find("[data-testid='rec-card-page-replacement']");
    expect(card.find("div, h3, p").exists()).toBe(false);

    await card.trigger("click");
    await flushPromises();

    expect(recApi.recordRecommendationClick).toHaveBeenCalledWith(301);
    expect(router.currentRoute.value.path).toBe("/experiments/page-replacement");
  });

  it("props가 A에서 B로 바뀐 뒤 늦게 도착한 A 응답은 B 목록을 덮지 않는다 (R4)", async () => {
    let resolveA!: (items: recApi.RecommendationItem[]) => void;
    vi.mocked(recApi.getRecommendations).mockImplementation((params) => {
      if (params.experiment === "exp-a") {
        return new Promise((resolve) => {
          resolveA = resolve;
        });
      }
      return Promise.resolve([
        makeRec({
          log_id: 402,
          experiment: {
            slug: "from-b",
            title: "B에서 온 추천",
            building_slug: "db",
            type_key: "db_index",
            difficulty: 1,
            is_flagship: false,
          },
        }),
      ]);
    });

    const { wrapper } = await mountRec({ context: "result", experiment: "exp-a" });
    await wrapper.setProps({ experiment: "exp-b" });
    await flushPromises();
    expect(wrapper.find("[data-testid='rec-title']").text()).toBe("B에서 온 추천");

    resolveA([
      makeRec({
        log_id: 401,
        experiment: {
          slug: "from-a",
          title: "늦게 온 A 추천",
          building_slug: "os",
          type_key: "panel",
          difficulty: 2,
          is_flagship: false,
        },
      }),
    ]);
    await flushPromises();

    expect(wrapper.find("[data-testid='rec-title']").text()).toBe("B에서 온 추천");
    expect(wrapper.text()).not.toContain("늦게 온 A 추천");
  });

  it("limit가 0이면 최솟값 1로 보정해 요청한다 (R6)", async () => {
    vi.mocked(recApi.getRecommendations).mockResolvedValue([makeRec()]);

    await mountRec({ context: "result", experiment: "cpu-scheduling", limit: 0 });
    await flushPromises();

    expect(recApi.getRecommendations).toHaveBeenCalledWith({
      context: "result",
      experiment: "cpu-scheduling",
      post: undefined,
      limit: 1,
    });
  });
});
