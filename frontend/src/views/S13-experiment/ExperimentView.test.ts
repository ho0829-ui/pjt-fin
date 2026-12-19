import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import { ApiError } from "@/api/errors";
import * as experimentsApi from "@/api/experiments";

import ExperimentView from "./ExperimentView.vue";

vi.mock("@/api/experiments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/experiments")>();
  return {
    ...actual,
    getExperimentDetail: vi.fn(),
    getExperimentQuestions: vi.fn(),
    getExperimentProgress: vi.fn(),
    putExperimentProgress: vi.fn(),
    getQuestionHint: vi.fn(),
    submitQuestionAttempt: vi.fn(),
  };
});

function makeExperiment(
  overrides: Partial<experimentsApi.ExperimentDetail> = {},
): experimentsApi.ExperimentDetail {
  return {
    id: 1,
    slug: "cpu-scheduling",
    building_slug: "os",
    building_name: "운영체제 연구동",
    type_key: "cpu_scheduler",
    title: "CPU 스케줄링 실험실",
    is_flagship: true,
    difficulty: 2,
    sort_order: 1,
    config: { algorithm: "FCFS", quantum: 2, context_switch: 0 },
    content: "## 개념 소개\nCPU 스케줄링은 준비 큐의 프로세스에 CPU를 배정합니다.",
    sources: [
      {
        title: "Scheduling - Wikipedia",
        url: "https://en.wikipedia.org/wiki/Scheduling_(computing)",
        license: "CC BY-SA 4.0",
      },
    ],
    misconceptions: [],
    concepts: [{ id: 10, slug: "cpu-scheduling", name: "CPU 스케줄링" }],
    ...overrides,
  };
}

async function mountS13(path = "/experiments/cpu-scheduling") {
  const pinia = createPinia();
  setActivePinia(pinia);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/experiments/:slug", name: "S13", component: ExperimentView },
      { path: "/experiments/:slug/result", name: "S14", component: { template: "<div />" } },
      { path: "/labs/:slug", name: "S12", component: { template: "<div />" } },
      { path: "/campus", name: "S10", component: { template: "<div />" } },
      { path: "/login", name: "S02", component: { template: "<div />" } },
    ],
  });
  await router.push(path);
  await router.isReady();

  const wrapper = mount(ExperimentView, {
    global: { plugins: [pinia, router] },
  });
  return { wrapper, router, pinia };
}

describe("S13 ExperimentView — 틀·데이터·단계 흐름", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("로딩 후 정상 표시하며 비로그인 안내와 /login?redirect= 링크를 노출한다", async () => {
    let resolveDetail!: (v: experimentsApi.ExperimentDetail) => void;
    vi.mocked(experimentsApi.getExperimentDetail).mockReturnValue(
      new Promise((resolve) => {
        resolveDetail = resolve;
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper, router } = await mountS13("/experiments/cpu-scheduling?assignment=7");
    expect(wrapper.find("[data-testid='s13-loading']").exists()).toBe(true);

    resolveDetail(makeExperiment());
    await flushPromises();

    expect(wrapper.find("[data-testid='s13-loading']").exists()).toBe(false);
    expect(wrapper.text()).toContain("운영체제 연구동 · CPU 스케줄링 실험실");
    expect(wrapper.find("[data-testid='back-to-lab']").attributes("href")).toBe("/labs/os");
    expect(wrapper.find("[data-testid='concept-chip']").text()).toBe("CPU 스케줄링");
    expect(wrapper.find("[data-testid='experiment-sources']").text()).toContain(
      "Scheduling - Wikipedia",
    );
    expect(wrapper.find("[data-testid='anon-notice']").text()).toContain(
      "로그인하지 않으면 진행이 저장되지 않아요",
    );
    const loginHref = wrapper.find("[data-testid='anon-login-link']").attributes("href");
    expect(loginHref).toBeDefined();
    const resolvedLogin = router.resolve(loginHref!);
    expect(resolvedLogin.path).toBe("/login");
    expect(resolvedLogin.query.redirect).toBe("/experiments/cpu-scheduling?assignment=7");
  });

  it("404 응답이면 없는 실험 안내와 연구실로 돌아가기 링크를 보여 준다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockRejectedValue(
      new ApiError({ status: 404, code: "NOT_FOUND", message: "실험을 찾을 수 없어요." }),
    );

    const { wrapper } = await mountS13("/experiments/missing-exp");
    await flushPromises();

    expect(wrapper.find("[data-testid='s13-not-found']").exists()).toBe(true);
    expect(wrapper.text()).toContain("없는 실험이에요");
    expect(wrapper.find("[data-testid='s13-back-campus']").exists()).toBe(true);
  });

  it("500 오류면 ErrorState를 표시하고 다시 시도 버튼으로 재호출한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail)
      .mockRejectedValueOnce(
        new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "서버 오류" }),
      )
      .mockResolvedValueOnce(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS13();
    await flushPromises();

    expect(wrapper.find("[data-testid='s13-error']").exists()).toBe(true);
    await wrapper.find("[data-testid='error-retry']").trigger("click");
    await flushPromises();

    expect(experimentsApi.getExperimentDetail).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[data-testid='s13-header']").exists()).toBe(true);
  });

  it("앞 단계 건너뛰기는 막고, 지난 단계는 클릭해 돌아갈 수 있으며, 퀴즈 0개면 ②를 건너뛸 수 있다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS13();
    await flushPromises();

    // ①에서 ③·④ 버튼은 잠겨 있다
    expect(wrapper.find("[data-testid='step-btn-3']").attributes("disabled")).toBeDefined();
    expect(wrapper.find("[data-testid='step-btn-4']").attributes("disabled")).toBeDefined();
    await wrapper.find("[data-testid='step-btn-3']").trigger("click");
    expect(wrapper.find("[data-testid='step-intro']").exists()).toBe(true);

    // ① → ② (퀴즈 0개 안내 후 ③으로 건너뛰기)
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='step-predict']").text()).toContain(
      "이 실험은 예측 퀴즈가 없어요",
    );
    await wrapper.find("[data-testid='skip-empty-quiz-btn']").trigger("click");
    expect(wrapper.find("[data-testid='step-operate']").exists()).toBe(true);

    // ③에서 지난 단계 ①로 돌아가기 가능
    await wrapper.find("[data-testid='step-btn-1']").trigger("click");
    expect(wrapper.find("[data-testid='step-intro']").exists()).toBe(true);
  });

  it("지원하지 않는 시뮬레이터 타입(db_index)이면 ③에서 준비 중 안내를 표시한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        slug: "db-index-lab",
        building_slug: "db",
        building_name: "데이터베이스 연구동",
        type_key: "db_index",
        title: "인덱스 실험실",
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS13("/experiments/db-index-lab");
    await flushPromises();

    await wrapper.find("[data-testid='intro-skip-to-operate']").trigger("click");
    expect(wrapper.find("[data-testid='unsupported-simulator']").text()).toContain(
      "이 시뮬레이터는 준비 중이에요",
    );
  });
});
