import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as advisorApi from "@/api/advisor";
import * as experimentsApi from "@/api/experiments";
import { SIMULATORS } from "@/simulators";
import { useAuthStore } from "@/stores/auth";

import ExperimentView from "./ExperimentView.vue";

/*
 * 새로고침 → "이어서 하기" → 채점. 서버 대신 진행 저장을 흉내 내는 작은 기억(`server`)을 두고,
 * 화면을 내렸다가 다시 띄워 새로고침을 대신한다.
 */
vi.mock("@/api/advisor", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/advisor")>()),
  getAdvisorAssignment: vi.fn(),
}));
vi.mock("@/api/experiments", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/experiments")>()),
  getExperimentDetail: vi.fn(),
  getExperimentQuestions: vi.fn(),
  getExperimentProgress: vi.fn(),
  putExperimentProgress: vi.fn(),
  submitQuestionAttempt: vi.fn(),
  getMyProgress: vi.fn(async () => []),
}));
vi.mock("@/api/buildings", () => ({ getBuilding: vi.fn(async () => ({ experiments: [] })) }));

const api = vi.mocked(experimentsApi);
const SLUG = "cpu-scheduling";

type Progress = experimentsApi.ExperimentProgress;
type Question = Awaited<ReturnType<typeof experimentsApi.getExperimentQuestions>>[number];

const question = (id: number, body: string, choices = ["FCFS", "SJF"]) =>
  ({ id, key: `q${id}`, kind: "choice", body, choices }) as Question;

let server: Progress;
let questions: Question[];
let mounted: VueWrapper[] = [];

async function open(path = `/experiments/${SLUG}`) {
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().setSession({
    access_token: "test-session-token",
    token_type: "Bearer",
    expires_in: 900,
    user: {
      id: 1,
      email: "resume@example.com",
      nickname: "테스터",
      role: "student",
      email_verified: true,
      auth_provider: "local",
      created_at: "2026-12-19T00:00:00Z",
    },
  });
  const stub = { template: "<div />" };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/experiments/:slug", component: ExperimentView },
      { path: "/:rest(.*)*", component: stub },
    ],
  });
  await router.push(path);
  const wrapper = mount(ExperimentView, { global: { plugins: [pinia, router] } });
  mounted.push(wrapper);
  await flushPromises();
  return wrapper;
}

const has = (w: VueWrapper, id: string) => w.find(`[data-testid='${id}']`).exists();
async function click(w: VueWrapper, id: string) {
  await w.get(`[data-testid='${id}']`).trigger("click");
  await flushPromises();
}
/** 저장 대기 3초를 넘긴다 */
async function waitSave() {
  await vi.advanceTimersByTimeAsync(3000);
  await flushPromises();
}
const chosen = (w: VueWrapper) =>
  w.findAll("[role='radio']").findIndex((el) => el.attributes("aria-checked") === "true");
const savedState = () => server.last_state as Record<string, unknown> | null;

beforeEach(() => {
  vi.clearAllMocks();
  vi.useFakeTimers();
  questions = [question(1, "평균 대기 시간은?")];
  server = {
    experiment_id: 1,
    experiment_slug: SLUG,
    status: "not_started",
    best_score: null,
    attempts: 0,
    last_state: null,
    last_visited_at: null,
    updated_at: null,
  } as Progress;

  api.getExperimentDetail.mockResolvedValue({
    id: 1,
    slug: SLUG,
    building_slug: "os",
    building_name: "운영체제 연구동",
    type_key: "cpu_scheduler",
    title: "CPU 스케줄링 실험실",
    is_flagship: true,
    difficulty: 2,
    sort_order: 1,
    config: { algorithm: "FCFS", quantum: 2, context_switch: 0 },
    content: "## 개념\n설명.",
    sources: [],
    misconceptions: [],
    concepts: [],
  });
  api.getExperimentQuestions.mockImplementation(async () => questions);
  api.getExperimentProgress.mockImplementation(
    async () => JSON.parse(JSON.stringify(server)) as Progress,
  );
  api.putExperimentProgress.mockImplementation(async (_slug, body) => {
    server = {
      ...server,
      status: server.status === "completed" ? "completed" : (body.status ?? server.status),
      last_state: body.last_state ?? server.last_state,
    } as Progress;
    return JSON.parse(JSON.stringify(server)) as Progress;
  });
  api.submitQuestionAttempt.mockImplementation(async (id) => {
    server = { ...server, attempts: server.attempts + 1 };
    return {
      attempt_id: server.attempts,
      saved: true,
      question_id: id,
      is_correct: false,
      answer: "FCFS",
      explanation: "해설",
      misconception: null,
      created_at: "2026-12-22T00:00:00Z",
    };
  });
});

afterEach(() => {
  mounted.forEach((wrapper) => wrapper.unmount());
  mounted = [];
  vi.useRealTimers();
});

/** 실험을 지나 ③ 문제까지 간다 */
async function openQuiz(path?: string) {
  const wrapper = await open(path);
  await click(wrapper, "intro-next-btn");
  await click(wrapper, "operate-next-btn");
  return wrapper;
}

/** ③에서 두 번째 보기를 고르고 저장될 때까지 기다린 뒤 새로고침한다 */
async function answerAndReload() {
  const first = await openQuiz();
  await click(first, "quiz-choice-1");
  await waitSave();
  first.unmount();
  return open();
}

describe("S13 새로고침 뒤 이어서 하기", () => {
  it("고른 답과 실험 상태가 살아 있어 ③ 문제로 가고, ④에서 한 번만 채점한다", async () => {
    const first = await open();
    await click(first, "intro-next-btn");
    const operated = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "RR", quantum: 2 }),
      5,
    );
    await click(first, "algo-btn-RR");
    for (let i = 0; i < 5; i += 1) await click(first, "cpu-step-btn");
    await click(first, "operate-next-btn");
    // ③으로 갈 때 기다리지 않고 저장한다
    expect(savedState()).toMatchObject({ t: 5, config: { algorithm: "RR" } });
    await click(first, "quiz-choice-1");
    await waitSave();
    expect(savedState()).toMatchObject({ ...operated, quiz: { answers: [{ answer: "SJF" }] } });
    first.unmount();

    const second = await open();
    await click(second, "resume-continue-btn");
    expect(has(second, "step-predict")).toBe(true);
    expect(chosen(second)).toBe(1);
    expect(second.get("[data-testid='assistant-state-summary']").text()).toContain("t=5");
    const { startState } = second.vm as unknown as {
      startState: { config: { algorithm: string }; initialTick: number };
    };
    expect(startState.config.algorithm).toBe("RR");
    expect(startState.initialTick).toBe(5);

    // 시뮬레이터를 다시 열지 않아도 ④에 그 실험의 지표가 나온다
    await click(second, "quiz-next-btn");
    expect(second.get("[data-testid='result-metrics']").text()).toContain(
      SIMULATORS.cpu_scheduler.run({ algorithm: "RR", quantum: 2 }).avg_wait.toFixed(2),
    );
    expect(api.submitQuestionAttempt).toHaveBeenCalledTimes(1);
    expect(api.submitQuestionAttempt).toHaveBeenCalledWith(
      1,
      expect.objectContaining({ answer: "SJF", context: "experiment" }),
    );
    expect(server.status).toBe("completed");
    expect(savedState()).toMatchObject(operated);
    expect(savedState()).not.toHaveProperty("quiz");
  });

  it("③으로 이어서 와도 ②로 돌아가면 하던 실험 그대로고, 다시 ③에 가면 답이 남아 있다", async () => {
    const first = await open();
    await click(first, "intro-next-btn");
    await click(first, "algo-btn-SRTF");
    for (let i = 0; i < 4; i += 1) await click(first, "cpu-step-btn");
    await click(first, "operate-next-btn");
    await click(first, "quiz-choice-1");
    await waitSave();
    first.unmount();

    const second = await open();
    await click(second, "resume-continue-btn");
    await click(second, "step-btn-1");
    expect(has(second, "step-intro")).toBe(true);
    await click(second, "step-btn-2");
    expect(second.get("[data-testid='algo-btn-SRTF']").attributes("aria-pressed")).toBe("true");
    expect(second.get("[data-testid='cpu-tick']").text()).toBe("t = 4");
    await click(second, "operate-next-btn");
    expect(chosen(second)).toBe(1);
  });

  it("실험을 만지지 않고 고른 답도 새로고침 뒤에 남는다", async () => {
    const second = await answerAndReload();
    await click(second, "resume-continue-btn");
    expect(has(second, "step-predict")).toBe(true);
    expect(chosen(second)).toBe(1);
  });

  it("제출이 한참 걸리다 실패한 채 화면을 닫아도 고른 답이 남는다", async () => {
    const first = await openQuiz();
    await click(first, "quiz-choice-1");
    api.submitQuestionAttempt.mockImplementationOnce(
      () => new Promise((_resolve, reject) => setTimeout(() => reject(new Error("network")), 5000)),
    );
    await click(first, "quiz-next-btn");
    await waitSave();
    await waitSave();
    expect(has(first, "attempt-error-1")).toBe(true);
    expect(server.status).toBe("in_progress");
    first.unmount();

    const second = await open();
    await click(second, "resume-continue-btn");
    expect(has(second, "step-predict")).toBe(true);
    expect(chosen(second)).toBe(1);
  });

  it("옛 순서로 답만 저장된 기록은 ③으로 가고, ②는 기본 설정으로 열리며 채점까지 된다", async () => {
    // 저장된 답은 화면이 만든 그대로 쓰고, 옛 순서처럼 실험 상태만 뺀다
    (await answerAndReload()).unmount();
    server.last_state = {
      type: "cpu_scheduler",
      quiz: savedState()!.quiz,
    } as Progress["last_state"];

    const wrapper = await open();
    await click(wrapper, "resume-continue-btn");
    expect(has(wrapper, "step-predict")).toBe(true);
    expect(chosen(wrapper)).toBe(1);
    expect(has(wrapper, "assistant-state-empty")).toBe(true);

    await click(wrapper, "step-btn-2");
    expect(wrapper.get("[data-testid='algo-btn-FCFS']").attributes("aria-pressed")).toBe("true");
    expect(wrapper.get("[data-testid='cpu-tick']").text()).toBe("t = 0");
    await click(wrapper, "operate-next-btn");
    await click(wrapper, "quiz-next-btn");
    expect(api.submitQuestionAttempt).toHaveBeenCalledTimes(1);
    expect(server.status).toBe("completed");
  });

  it("옛 순서 기록에서 ②를 열지 않고 바로 채점해도 끝난다", async () => {
    (await answerAndReload()).unmount();
    server.last_state = {
      type: "cpu_scheduler",
      quiz: savedState()!.quiz,
    } as Progress["last_state"];

    const wrapper = await open();
    await click(wrapper, "resume-continue-btn");
    await click(wrapper, "quiz-next-btn");
    expect(has(wrapper, "result-metrics")).toBe(false);
    expect(has(wrapper, "attempt-verdict-1")).toBe(true);
    expect(server.status).toBe("completed");
  });

  it("답을 다 고르지 않았어도 고른 답을 살린 채 ③으로 간다", async () => {
    questions = [question(1, "첫 문항"), question(2, "둘째 문항")];
    const second = await answerAndReload();
    await click(second, "resume-continue-btn");
    expect(has(second, "step-predict")).toBe(true);
    expect(chosen(second)).toBe(1);
  });

  it("답이 없으면 저장된 실험 상태로 ②에 보내고, ③에서 답을 골라도 그 상태가 남는다", async () => {
    server.status = "in_progress";
    server.last_state = {
      ...SIMULATORS.cpu_scheduler.toSimulatorState(
        SIMULATORS.cpu_scheduler.run({ algorithm: "SRTF" }),
        7,
      ),
    };
    const wrapper = await open();
    await click(wrapper, "resume-continue-btn");
    expect(has(wrapper, "step-operate")).toBe(true);
    expect(wrapper.get("[data-testid='cpu-tick']").text()).toBe("t = 7");
    const { startState } = wrapper.vm as unknown as {
      startState: { config: { algorithm: string }; initialTick: number };
    };
    expect(startState).toMatchObject({ config: { algorithm: "SRTF" }, initialTick: 7 });
    await click(wrapper, "operate-next-btn");
    expect(chosen(wrapper)).toBe(-1);

    await click(wrapper, "quiz-choice-0");
    await waitSave();
    // 답을 저장해도 전에 저장된 실험 상태는 남는다
    expect(savedState()).toMatchObject({ type: "cpu_scheduler", t: 7 });
    await click(wrapper, "quiz-next-btn");
    expect(api.submitQuestionAttempt).toHaveBeenCalledTimes(1);
  });

  it("채점까지 끝낸 뒤 새로고침하면 그 답을 살리지 않아 다시 채점하지 않는다", async () => {
    const first = await openQuiz();
    await click(first, "quiz-choice-1");
    await waitSave();
    const beforeGrading = savedState();
    await click(first, "quiz-next-btn");
    expect(api.submitQuestionAttempt).toHaveBeenCalledTimes(1);
    first.unmount();
    // 완료 저장이 실패했거나 늦게 온 저장이 덮어써서 답이 서버에 남은 경우까지 본다
    server.last_state = beforeGrading;

    const second = await open();
    await click(second, "resume-continue-btn");
    expect(has(second, "step-operate")).toBe(true);
    await click(second, "operate-next-btn");
    expect(chosen(second)).toBe(-1);
    expect(api.submitQuestionAttempt).toHaveBeenCalledTimes(1);
  });

  it("그사이 문항이 바뀌었으면 예전 답을 버리고 다시 고르게 한다", async () => {
    const first = await openQuiz();
    await click(first, "quiz-choice-1");
    await waitSave();
    first.unmount();
    questions = [question(1, "평균 대기 시간은?", ["FCFS", "RR"])];

    const second = await open();
    await click(second, "resume-continue-btn");
    expect(has(second, "step-operate")).toBe(true);
    await click(second, "operate-next-btn");
    expect(chosen(second)).toBe(-1);
  });

  it("과제로 열면 저장된 답을 살리지 않고, 과제에서 고른 답도 저장하지 않는다", async () => {
    const plain = await answerAndReload();
    plain.unmount();
    const before = savedState();
    vi.mocked(advisorApi.getAdvisorAssignment).mockResolvedValue({
      id: 7,
      experiment_slug: SLUG,
      simulator_config: { algorithm: "RR", quantum: 1 },
      questions: [question(1, "평균 대기 시간은?")],
    } as unknown as advisorApi.AdvisorAssignmentDetail);

    const wrapper = await open(`/experiments/${SLUG}?assignment=7`);
    expect(has(wrapper, "resume-banner")).toBe(false);
    await click(wrapper, "intro-next-btn");
    await click(wrapper, "operate-next-btn");
    expect(chosen(wrapper)).toBe(-1);
    await click(wrapper, "quiz-choice-0");
    await waitSave();
    expect(savedState()).toEqual(before);
  });

  it("처음부터 하기를 고르면 저장된 답을 쓰지 않는다", async () => {
    const second = await answerAndReload();
    await click(second, "resume-restart-btn");
    await click(second, "intro-next-btn");
    await click(second, "operate-next-btn");
    expect(chosen(second)).toBe(-1);
  });

  it("답을 여러 번 바꿔도 3초에 한 번만 저장한다", async () => {
    const wrapper = await openQuiz();
    const before = api.putExperimentProgress.mock.calls.length;
    await click(wrapper, "quiz-choice-0");
    await vi.advanceTimersByTimeAsync(2000);
    await click(wrapper, "quiz-choice-1");
    await vi.advanceTimersByTimeAsync(2999);
    expect(api.putExperimentProgress).toHaveBeenCalledTimes(before);
    await vi.advanceTimersByTimeAsync(1);
    expect(api.putExperimentProgress).toHaveBeenCalledTimes(before + 1);
  });
});
