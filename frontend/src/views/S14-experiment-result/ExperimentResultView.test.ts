import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as conceptsApi from "@/api/concepts";
import { ApiError } from "@/api/errors";
import * as experimentsApi from "@/api/experiments";
import * as recApi from "@/api/recommendations";
import { useAuthStore } from "@/stores/auth";
import {
  useExperimentHandoffStore,
  type ExperimentResultHandoff,
} from "@/stores/experimentHandoff";

import ExperimentResultView from "./ExperimentResultView.vue";
import { formatAttemptAnswer } from "./resultFormatters";

vi.mock("@/api/experiments", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/experiments")>();
  return {
    ...actual,
    getExperimentDetail: vi.fn(),
    getExperimentQuestions: vi.fn(),
    getMyAttempts: vi.fn(),
  };
});

vi.mock("@/api/recommendations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/recommendations")>();
  return {
    ...actual,
    getRecommendations: vi.fn(),
    recordRecommendationClick: vi.fn(),
  };
});

vi.mock("@/api/concepts", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/concepts")>();
  return {
    ...actual,
    getConceptVideos: vi.fn(),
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
    config: { algorithm: "FCFS" },
    content: "소개",
    sources: [],
    misconceptions: [],
    concepts: [{ id: 10, slug: "cpu-scheduling", name: "CPU 스케줄링" }],
    ...overrides,
  };
}

async function mountS14(
  path = "/experiments/cpu-scheduling/result",
  options: {
    authenticated?: boolean;
    emailVerified?: boolean;
    handoff?: ExperimentResultHandoff | null;
  } = {},
) {
  const pinia = createPinia();
  setActivePinia(pinia);

  if (options.authenticated) {
    const authStore = useAuthStore();
    authStore.setSession({
      access_token: "test-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "s14@example.com",
        nickname: "결과테스터",
        role: "user",
        email_verified: options.emailVerified ?? true,
        auth_provider: "local",
        created_at: "2026-12-19T00:00:00Z",
      },
    });
  }

  const handoffStore = useExperimentHandoffStore();
  if (options.handoff) {
    handoffStore.setResult(options.handoff);
  }

  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/experiments/:slug/result", name: "S14", component: ExperimentResultView },
      { path: "/experiments/:slug", name: "S13", component: { template: "<div />" } },
      { path: "/labs/:slug", name: "S12", component: { template: "<div />" } },
      { path: "/campus", name: "S10", component: { template: "<div />" } },
      { path: "/campus/terminal/assignments", name: "T3", component: { template: "<div />" } },
      { path: "/auth/verify-email", name: "S04", component: { template: "<div />" } },
      { path: "/login", name: "S02", component: { template: "<div />" } },
    ],
  });
  await router.push(path);
  await router.isReady();

  const wrapper = mount(ExperimentResultView, {
    global: { plugins: [pinia, router] },
  });
  return { wrapper, router, handoffStore };
}

describe("S14 ExperimentResultView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(recApi.getRecommendations).mockResolvedValue([
      {
        log_id: 501,
        rank: 1,
        reason: "다음에 해 보면 좋은 운영체제 실험이에요.",
        experiment: {
          slug: "deadlock-lab",
          title: "교착 상태 실험실",
          building_slug: "os",
          type_key: "panel",
          difficulty: 2,
          is_flagship: false,
        },
      },
    ]);
    vi.mocked(conceptsApi.getConceptVideos).mockResolvedValue([
      { youtube_id: "abcDEF_1234", title: "스케줄링 핵심 정리", channel: "CS 강의" },
    ]);
  });

  it("전달 저장소 결과가 있으면 문제 본문·정답·해설·지표·점수를 표시하고 전달 저장소를 지우지 않는다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        misconceptions: [
          { id: "rr-always-fast", text: "RR은 항상 빠르다" },
          { id: "fcfs-is-preemptive", text: "선점과 비선점 혼동" },
        ],
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      {
        id: 101,
        key: "q1",
        kind: "choice",
        body: "평균 대기 시간이 짧은 알고리즘은?",
        choices: ["FCFS", "RR"],
      },
      { id: 102, key: "q2", kind: "ox", body: "FCFS는 선점형이다.", choices: null },
    ]);

    const { wrapper, handoffStore } = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: {
        experimentSlug: "cpu-scheduling",
        attempts: [
          {
            questionId: 101,
            is_correct: true,
            answer: "RR",
            explanation: "**RR**은 긴 작업의 호위 효과를 완화합니다.",
            misconception: null,
          },
          {
            questionId: 102,
            is_correct: false,
            answer: false,
            explanation: "FCFS는 비선점형입니다.",
            misconception: "fcfs-is-preemptive",
          },
        ],
        metrics: { avg_wait: 4, avg_turnaround: 8.75, context_switches: 6 },
      },
    });
    await flushPromises();

    expect(document.title).toBe("결과 · CPU 스케줄링 실험실");
    const scoreSummary = wrapper.find("[data-testid='result-score-summary']");
    expect(scoreSummary.text()).toContain("1 / 2");
    expect(scoreSummary.find(".visually-hidden").text().trim()).toBe("총 2문제 중 1문제 맞음");
    expect(scoreSummary.find("strong").attributes("aria-hidden")).toBe("true");

    // 색만으로 구분하지 않고 맞음/틀림 텍스트 존재
    expect(wrapper.find("[data-testid='s14-verdict-101']").text()).toContain("맞음");
    expect(wrapper.find("[data-testid='s14-verdict-102']").text()).toContain("틀림");

    // handoff 경로는 정답만 표시(내 답 미표시), 해설은 MarkdownView로 렌더링
    expect(wrapper.find("[data-testid='s14-answer-101']").text()).toContain("정답: RR");
    expect(wrapper.find("[data-testid='s14-answer-101']").text()).not.toContain("내 답");
    expect(wrapper.find("[data-testid='s14-answer-102']").text()).toContain("정답: X");
    expect(wrapper.find("[data-testid='s14-explanation-101']").text()).toContain(
      "RR은 긴 작업의 호위 효과를 완화합니다.",
    );
    expect(wrapper.find("[data-testid='s14-misconception-102']").text()).toBe(
      "확인해 볼 오개념: 선점과 비선점 혼동",
    );
    expect(wrapper.text()).not.toContain("fcfs-is-preemptive");

    // 시뮬레이터 요약
    expect(wrapper.find("[data-testid='s14-metrics']").text()).toContain("4.00");
    expect(wrapper.find("[data-testid='s14-metrics']").text()).toContain("8.75");
    expect(wrapper.find("[data-testid='s14-metrics']").text()).toContain("6회");

    // 전달 저장소는 새로고침/뒤로 가기 대비 유지
    expect(handoffStore.result?.experimentSlug).toBe("cpu-scheduling");
    expect(experimentsApi.getMyAttempts).not.toHaveBeenCalled();

    // 하단 링크
    expect(wrapper.find("[data-testid='go-lab-btn']").attributes("href")).toBe("/labs/os");
    expect(wrapper.find("[data-testid='go-campus-btn']").attributes("href")).toBe("/campus");
  });

  it("url_journey 지표를 넘겨받으면 총 시간·요청별 시간 카드를 보이고, 새로고침해 넘겨받은 값이 없으면 카드를 숨긴다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({ slug: "url-journey", building_slug: "network", type_key: "url_journey" }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getMyAttempts).mockResolvedValue({ attempts: [], nextCursor: null });

    const { wrapper } = await mountS14("/experiments/url-journey/result", {
      authenticated: true,
      handoff: {
        experimentSlug: "url-journey",
        attempts: [],
        metrics: { total_ms: 1200, request_1_ms: 700, request_2_ms: 500, retransmissions: 9 },
      },
    });
    await flushPromises();
    expect(wrapper.findAll("[data-testid='s14-metrics'] .metric").map((el) => el.text())).toEqual([
      "총 시간1,200ms",
      "요청 1 · HTML700ms",
      "요청 2 · 리소스500ms",
    ]);

    const reloaded = await mountS14("/experiments/url-journey/result", { authenticated: true });
    await flushPromises();
    expect(reloaded.wrapper.find("[data-testid='s14-metrics']").exists()).toBe(false);
    expect(reloaded.wrapper.find("[data-testid='s14-empty-result']").exists()).toBe(true);
  });

  it("오개념 id와 맞는 문장이 실험 정보에 없으면 오개념 줄을 숨기고 id를 노출하지 않는다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({ misconceptions: [{ id: "rr-always-fast", text: "RR은 항상 빠르다" }] }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 102, key: "q2", kind: "ox", body: "FCFS는 선점형이다.", choices: null },
    ]);

    const { wrapper } = await mountS14("/experiments/cpu-scheduling/result", {
      handoff: {
        experimentSlug: "cpu-scheduling",
        attempts: [
          {
            questionId: 102,
            is_correct: false,
            answer: false,
            explanation: "FCFS는 비선점형입니다.",
            misconception: "fcfs-is-preemptive",
          },
        ],
        metrics: null,
      },
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='s14-verdict-102']").text()).toContain("틀림");
    expect(wrapper.find("[data-testid='s14-misconception-102']").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("fcfs-is-preemptive");
  });

  it("전달 저장소가 없고 로그인 상태면 /me/attempts에서 문제별 최신 풀이를 복원하고 재방문 안내를 표시한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 201, key: "q1", kind: "choice", body: "문항 1", choices: ["FCFS", "SJF"] },
      { id: 202, key: "q2", kind: "choice", body: "문항 2", choices: ["RR", "SRTF"] },
    ]);
    // q1은 서버와 같은 최신순(newest-first), q2는 오래된 순(oldest-first)으로 섞어
    // "첫 항목 고정"과 "마지막 항목 고정" 변이를 모두 잡는다 (S3).
    vi.mocked(experimentsApi.getMyAttempts).mockResolvedValue({
      attempts: [
        {
          id: 2,
          question_id: 201,
          question_key: "q1",
          question_body: "문항 1",
          experiment_slug: "cpu-scheduling",
          experiment_title: "CPU 스케줄링 실험실",
          building_slug: "os",
          context: "experiment",
          answer: "SJF",
          is_correct: true,
          created_at: "2026-12-19T02:00:00Z",
        },
        {
          id: 1,
          question_id: 201,
          question_key: "q1",
          question_body: "문항 1",
          experiment_slug: "cpu-scheduling",
          experiment_title: "CPU 스케줄링 실험실",
          building_slug: "os",
          context: "experiment",
          answer: "FCFS",
          is_correct: false,
          created_at: "2026-12-19T01:00:00Z",
        },
        {
          id: 3,
          question_id: 202,
          question_key: "q2",
          question_body: "문항 2",
          experiment_slug: "cpu-scheduling",
          experiment_title: "CPU 스케줄링 실험실",
          building_slug: "os",
          context: "experiment",
          answer: "RR",
          is_correct: false,
          created_at: "2026-12-19T01:00:00Z",
        },
        {
          id: 4,
          question_id: 202,
          question_key: "q2",
          question_body: "문항 2",
          experiment_slug: "cpu-scheduling",
          experiment_title: "CPU 스케줄링 실험실",
          building_slug: "os",
          context: "experiment",
          answer: "SRTF",
          is_correct: true,
          created_at: "2026-12-19T02:00:00Z",
        },
      ],
      nextCursor: null,
    });

    // 다른 실험 slug의 handoff는 무시돼야 한다
    const { wrapper } = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: {
        experimentSlug: "other-experiment",
        attempts: [
          {
            questionId: 999,
            is_correct: false,
            answer: "X",
            explanation: "다른 실험",
            misconception: null,
          },
        ],
        metrics: null,
      },
    });
    await flushPromises();

    expect(experimentsApi.getMyAttempts).toHaveBeenCalledWith({
      experiment_slug: "cpu-scheduling",
      limit: 20,
    });
    expect(wrapper.find("[data-testid='s14-revisit-hint']").text()).toContain(
      "해설은 실험을 다시 하면 볼 수 있어요",
    );
    expect(wrapper.find("[data-testid='s14-card-999']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s14-verdict-201']").text()).toContain("맞음");
    expect(wrapper.find("[data-testid='s14-answer-201']").text()).toContain("내 답: SJF");
    expect(wrapper.find("[data-testid='s14-verdict-202']").text()).toContain("맞음");
    expect(wrapper.find("[data-testid='s14-answer-202']").text()).toContain("내 답: SRTF");
    expect(wrapper.find("[data-testid='s14-explanation-201']").exists()).toBe(false);
  });

  it("전달 저장소가 없고 비로그인이면 EmptyState와 로그인 안내를 표시하되 추천과 영상은 그대로 보여 준다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: false,
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='s14-anon-notice']").text()).toContain(
      "로그인하면 기록과 맞춤 추천을 받을 수 있어요",
    );
    expect(wrapper.find("[data-testid='s14-empty-result']").text()).toContain("결과가 없어요");
    expect(wrapper.find("[data-testid='go-experiment-btn']").attributes("href")).toBe(
      "/experiments/cpu-scheduling",
    );
    expect(wrapper.find("[data-testid='recommendation-list']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='rec-reason']").text()).toContain("운영체제 실험");
    expect(wrapper.find("[data-testid='video-list']").exists()).toBe(true);
  });

  it("실험이 404면 없는 실험 안내와 캠퍼스로 돌아가기 링크를 보여 준다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockRejectedValue(
      new ApiError({ status: 404, code: "NOT_FOUND", message: "없음" }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS14("/experiments/missing-exp/result");
    await flushPromises();

    expect(wrapper.find("[data-testid='s14-not-found']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='s14-back-campus']").attributes("href")).toBe("/campus");
  });

  it("지도교수 안내의 4가지 조건과 모두 정답일 때 숨김을 정확히 분기한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 301, key: "q1", kind: "ox", body: "문항", choices: null },
    ]);

    const wrongHandoff: ExperimentResultHandoff = {
      experimentSlug: "cpu-scheduling",
      attempts: [
        {
          questionId: 301,
          is_correct: false,
          answer: true,
          explanation: "해설",
          misconception: null,
        },
      ],
      metrics: null,
    };
    const rightHandoff: ExperimentResultHandoff = {
      experimentSlug: "cpu-scheduling",
      attempts: [
        {
          questionId: 301,
          is_correct: true,
          answer: true,
          explanation: "해설",
          misconception: null,
        },
      ],
      metrics: null,
    };

    // 1) 인증 사용자 + 오답 -> 복습 과제 준비 안내 + T3 링크
    const verifiedWrong = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: wrongHandoff,
    });
    await flushPromises();
    expect(verifiedWrong.wrapper.find("[data-testid='advisor-notice-verified']").exists()).toBe(
      true,
    );
    expect(verifiedWrong.wrapper.find("[data-testid='advisor-t3-link']").attributes("href")).toBe(
      "/campus/terminal/assignments",
    );

    // 2) 미인증 사용자 + 오답 -> 지도교수 전용 미인증 안내 + 인증 화면 링크 (AI 조교 문구 없음)
    const unverifiedWrong = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: false,
      handoff: wrongHandoff,
    });
    await flushPromises();
    const unverifiedBox = unverifiedWrong.wrapper.find("[data-testid='advisor-notice-unverified']");
    expect(unverifiedBox.exists()).toBe(true);
    expect(unverifiedBox.text()).toContain(
      "이메일 인증을 마치면 지도교수가 오답을 보고 복습 과제를 준비해 줘요",
    );
    expect(unverifiedBox.text()).not.toContain("AI 조교");
    expect(
      unverifiedWrong.wrapper.find("[data-testid='advisor-verify-link']").attributes("href"),
    ).toBe("/auth/verify-email");

    // 3) 비로그인 + 오답 -> 안내 숨김
    const anonWrong = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: false,
      handoff: wrongHandoff,
    });
    await flushPromises();
    expect(anonWrong.wrapper.find("[data-testid='advisor-notice']").exists()).toBe(false);

    // 4) 모두 정답 (비과제) -> 안내 숨김
    const allCorrect = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: rightHandoff,
    });
    await flushPromises();
    expect(allCorrect.wrapper.find("[data-testid='advisor-notice']").exists()).toBe(false);

    // 5a) ?assignment=42 쿼리 -> 과제를 마쳤어요 + T3 링크 (모두 정답이어도 표시)
    const viaQuery = await mountS14("/experiments/cpu-scheduling/result?assignment=42", {
      authenticated: true,
      emailVerified: true,
      handoff: rightHandoff,
    });
    await flushPromises();
    expect(viaQuery.wrapper.find("[data-testid='advisor-notice-assignment']").text()).toContain(
      "과제를 마쳤어요",
    );
    expect(viaQuery.wrapper.find("[data-testid='advisor-t3-link']").attributes("href")).toBe(
      "/campus/terminal/assignments",
    );

    // 5b) /me/attempts 최신 풀이가 context=advisor -> 과제를 마쳤어요 표시
    vi.mocked(experimentsApi.getMyAttempts).mockResolvedValue({
      attempts: [
        {
          id: 9,
          question_id: 301,
          question_key: "q1",
          question_body: "문항",
          experiment_slug: "cpu-scheduling",
          experiment_title: "CPU 스케줄링 실험실",
          building_slug: "os",
          context: "advisor",
          answer: true,
          is_correct: true,
          created_at: "2026-12-19T05:00:00Z",
        },
      ],
      nextCursor: null,
    });
    const viaAttempts = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: null,
    });
    await flushPromises();
    expect(viaAttempts.wrapper.find("[data-testid='advisor-notice-assignment']").exists()).toBe(
      true,
    );
  });

  it("언마운트 뒤 늦게 도착한 상세 응답은 document.title을 덮지 않고 /me/attempts도 호출하지 않는다", async () => {
    let resolveDetail!: (value: experimentsApi.ExperimentDetail) => void;
    vi.mocked(experimentsApi.getExperimentDetail).mockImplementation(
      () =>
        new Promise((resolve) => {
          resolveDetail = resolve;
        }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    document.title = "이전 화면";
    const { wrapper } = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: null,
    });

    document.title = "캠퍼스 지도 | CS 실험 캠퍼스";
    wrapper.unmount();

    resolveDetail(makeExperiment());
    await flushPromises();

    expect(document.title).toBe("캠퍼스 지도 | CS 실험 캠퍼스");
    expect(experimentsApi.getMyAttempts).not.toHaveBeenCalled();
  });

  it("/me/attempts에서 가장 최근 풀이가 experiment이면 과거 advisor 풀이가 섞여 있어도 과제 완료 안내를 숨긴다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 301, key: "q1", kind: "ox", body: "문항 1", choices: null },
      { id: 302, key: "q2", kind: "ox", body: "문항 2", choices: null },
    ]);
    vi.mocked(experimentsApi.getMyAttempts).mockResolvedValue({
      attempts: [
        {
          id: 20,
          question_id: 301,
          question_key: "q1",
          question_body: "문항 1",
          experiment_slug: "cpu-scheduling",
          experiment_title: "CPU 스케줄링 실험실",
          building_slug: "os",
          context: "experiment",
          answer: true,
          is_correct: true,
          created_at: "2026-12-19T12:00:00Z",
        },
        {
          id: 19,
          question_id: 302,
          question_key: "q2",
          question_body: "문항 2",
          experiment_slug: "cpu-scheduling",
          experiment_title: "CPU 스케줄링 실험실",
          building_slug: "os",
          context: "advisor",
          answer: true,
          is_correct: true,
          created_at: "2026-12-18T12:00:00Z",
        },
      ],
      nextCursor: null,
    });

    const { wrapper } = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: null,
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='advisor-notice-assignment']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='advisor-notice']").exists()).toBe(false);
  });

  it.each([
    { query: "assignment=-1", expectAssignmentNotice: false, label: "-1" },
    { query: "assignment=0", expectAssignmentNotice: false, label: "0" },
    { query: "assignment=abc", expectAssignmentNotice: false, label: "abc" },
    { query: "assignment=", expectAssignmentNotice: false, label: "빈 값" },
    { query: "assignment=1e3", expectAssignmentNotice: false, label: "1e3" },
    { query: "assignment=0x10", expectAssignmentNotice: false, label: "0x10" },
    { query: "assignment=1.0", expectAssignmentNotice: false, label: "1.0" },
    {
      query: "assignment=123456789012345678901",
      expectAssignmentNotice: false,
      label: "21자리 수",
    },
    { query: "assignment=x&assignment=2", expectAssignmentNotice: false, label: "x&2" },
    { query: "assignment=1&assignment=x", expectAssignmentNotice: true, label: "1&x" },
  ])(
    "?assignment= 쿼리 파싱($label)은 /^[1-9]\\d{0,9}$/ 첫 값만 과제 번호로 인정한다 (S8·S9)",
    async ({ query, expectAssignmentNotice }) => {
      vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
      vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
        { id: 301, key: "q1", kind: "ox", body: "문항", choices: null },
      ]);

      const { wrapper } = await mountS14(`/experiments/cpu-scheduling/result?${query}`, {
        authenticated: true,
        emailVerified: true,
        handoff: {
          experimentSlug: "cpu-scheduling",
          attempts: [
            {
              questionId: 301,
              is_correct: true,
              answer: true,
              explanation: "해설",
              misconception: null,
            },
          ],
          metrics: null,
        },
      });
      await flushPromises();

      expect(wrapper.find("[data-testid='advisor-notice-assignment']").exists()).toBe(
        expectAssignmentNotice,
      );
    },
  );

  it("답에 HTML·script 태그가 들어 있어도 DOM 요소를 만들지 않고 일반 텍스트로 렌더링한다 (S10)", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 401, key: "q1", kind: "predict", body: "문항", choices: null },
    ]);

    const rawAnswer = "<b>x</b><script>alert(1)</script>";
    const { wrapper } = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: {
        experimentSlug: "cpu-scheduling",
        attempts: [
          {
            questionId: 401,
            is_correct: true,
            answer: rawAnswer,
            explanation: "안전한 해설",
            misconception: null,
          },
        ],
        metrics: null,
      },
    });
    await flushPromises();

    const answerEl = wrapper.find("[data-testid='s14-answer-401']");
    expect(answerEl.text()).toContain(rawAnswer);
    expect(answerEl.find("b").exists()).toBe(false);
    expect(answerEl.find("script").exists()).toBe(false);
  });

  it("/me/attempts 요청이 실패하면 오류 상태를 보여 주고 재시도 버튼으로 복구한다 (S20)", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 501, key: "q1", kind: "ox", body: "문항", choices: null },
    ]);
    vi.mocked(experimentsApi.getMyAttempts)
      .mockRejectedValueOnce(new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "실패" }))
      .mockResolvedValueOnce({
        attempts: [
          {
            id: 50,
            question_id: 501,
            question_key: "q1",
            question_body: "문항",
            experiment_slug: "cpu-scheduling",
            experiment_title: "CPU 스케줄링 실험실",
            building_slug: "os",
            context: "experiment",
            answer: true,
            is_correct: true,
            created_at: "2026-12-19T06:00:00Z",
          },
        ],
        nextCursor: null,
      });

    const { wrapper } = await mountS14("/experiments/cpu-scheduling/result", {
      authenticated: true,
      emailVerified: true,
      handoff: null,
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='s14-attempts-error']").exists()).toBe(true);
    await wrapper
      .find("[data-testid='s14-attempts-error'] [data-testid='error-retry']")
      .trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='s14-attempts-error']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='s14-verdict-501']").text()).toContain("맞음");
    expect(wrapper.find("[data-testid='s14-answer-501']").text()).toContain("내 답: O");
  });

  it("formatAttemptAnswer는 선택형·OX·예측형·알 수 없는 값을 안전하게 문자열로 변환한다", () => {
    expect(formatAttemptAnswer(1, { kind: "choice", choices: ["FCFS", "RR"] })).toBe("RR");
    expect(formatAttemptAnswer("SJF", { kind: "choice", choices: ["FCFS", "SJF"] })).toBe("SJF");
    expect(formatAttemptAnswer(true, { kind: "ox", choices: null })).toBe("O");
    expect(formatAttemptAnswer(false, { kind: "ox", choices: null })).toBe("X");
    expect(formatAttemptAnswer("<script>x</script>", { kind: "predict", choices: null })).toBe(
      "<script>x</script>",
    );
    expect(formatAttemptAnswer({ k: 1 }, null)).toBe('{"k":1}');
  });
});
