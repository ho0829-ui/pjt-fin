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

describe("S13 퀴즈·힌트·결과 제출", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("②에서 힌트 1→2→3(has_next=false 시 숨김)과 답을 기억만 하고, ④에서 context·hint_level·elapsed_ms로 제출한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      {
        id: 101,
        key: "q1",
        kind: "predict",
        body: "평균 대기 시간이 더 짧은 알고리즘은?",
        choices: ["RR", "SJF", "같다"],
      },
      {
        id: 102,
        key: "q2",
        kind: "ox",
        body: "RR은 항상 SJF보다 빠르다.",
        choices: null,
      },
    ]);
    vi.mocked(experimentsApi.getQuestionHint)
      .mockResolvedValueOnce({
        question_id: 101,
        level: 1,
        hint: "첫 번째 힌트",
        max_level: 3,
        has_next: true,
      })
      .mockResolvedValueOnce({
        question_id: 101,
        level: 2,
        hint: "두 번째 힌트",
        max_level: 3,
        has_next: true,
      })
      .mockResolvedValueOnce({
        question_id: 101,
        level: 3,
        hint: "세 번째 힌트",
        max_level: 3,
        has_next: false,
      });
    vi.mocked(experimentsApi.submitQuestionAttempt)
      .mockResolvedValueOnce({
        attempt_id: 1,
        saved: false,
        question_id: 101,
        is_correct: true,
        answer: "RR",
        explanation: "호위 효과 때문입니다.",
        misconception: null,
        created_at: "2026-12-19T00:00:00Z",
      })
      .mockResolvedValueOnce({
        attempt_id: 2,
        saved: false,
        question_id: 102,
        is_correct: false,
        answer: false,
        explanation: "길이가 같으면 RR이 느릴 수 있습니다.",
        misconception: "rr-always-fast",
        created_at: "2026-12-19T00:00:00Z",
      });

    const { wrapper } = await mountS13();
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='quiz-body']").text()).toContain("평균 대기 시간");

    // 힌트 1→2→3 순차 요청, has_next=false면 버튼 숨김
    await wrapper.find("[data-testid='hint-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='hint-item-1']").text()).toContain("첫 번째 힌트");
    await wrapper.find("[data-testid='hint-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='hint-item-2']").text()).toContain("두 번째 힌트");
    await wrapper.find("[data-testid='hint-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='hint-item-3']").text()).toContain("세 번째 힌트");
    expect(wrapper.find("[data-testid='hint-btn']").exists()).toBe(false);

    // 1번 문항 답 선택 — 아직 제출하지 않는다
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    expect(experimentsApi.submitQuestionAttempt).not.toHaveBeenCalled();

    // 2번 문항(OX) 답 선택
    await wrapper.find("[data-testid='quiz-next-q']").trigger("click");
    await wrapper.find("[data-testid='quiz-ox-o']").trigger("click");
    expect(experimentsApi.submitQuestionAttempt).not.toHaveBeenCalled();

    // ③ 조작 → ④ 결과 진입 시 제출
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(2);
    expect(experimentsApi.submitQuestionAttempt).toHaveBeenNthCalledWith(1, 101, {
      answer: "RR",
      context: "experiment",
      hint_level: 3,
      elapsed_ms: expect.any(Number),
    });
    expect(experimentsApi.submitQuestionAttempt).toHaveBeenNthCalledWith(2, 102, {
      answer: true,
      context: "experiment",
      hint_level: 0,
      elapsed_ms: expect.any(Number),
    });
    expect(wrapper.find("[data-testid='attempt-verdict-101']").text()).toBe("정답");
    expect(wrapper.find("[data-testid='attempt-verdict-102']").text()).toBe("오답");
    expect(wrapper.find("[data-testid='attempt-misconception-102']").text()).toContain(
      "rr-always-fast",
    );
  });

  it("④ 제출 실패 시 문제별 재시도 버튼이 동작하고, 429 RATE_LIMITED면 Retry-After 초를 안내한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      {
        id: 201,
        key: "q1",
        kind: "predict",
        body: "질문 1",
        choices: ["A", "B"],
      },
    ]);
    vi.mocked(experimentsApi.submitQuestionAttempt)
      .mockRejectedValueOnce(
        new ApiError({
          status: 429,
          code: "RATE_LIMITED",
          message: "요청 제한",
          retryAfter: 42,
        }),
      )
      .mockResolvedValueOnce({
        attempt_id: null,
        saved: false,
        question_id: 201,
        is_correct: true,
        answer: "A",
        explanation: "정답 해설",
        misconception: null,
        created_at: "2026-12-19T00:00:00Z",
      });

    const { wrapper } = await mountS13();
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='attempt-error-201']").text()).toContain("42초");
    await wrapper.find("[data-testid='retry-attempt-201']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[data-testid='attempt-verdict-201']").text()).toBe("정답");
  });
});
