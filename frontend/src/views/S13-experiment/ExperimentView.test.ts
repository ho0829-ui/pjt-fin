import { flushPromises, mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import * as advisorApi from "@/api/advisor";
import { getBuilding, type BuildingDetail } from "@/api/buildings";
import { ApiError } from "@/api/errors";
import * as experimentsApi from "@/api/experiments";
import { SIMULATORS } from "@/simulators";
import type { CpuSchedulerState } from "@/simulators/cpu_scheduler";
import { useAuthStore } from "@/stores/auth";
import { useExperimentHandoffStore } from "@/stores/experimentHandoff";
import { roomStageFor } from "@/three/roomStageData";

import { resolveStartState } from "./configPriority";
import ExperimentQuizStep from "./ExperimentQuizStep.vue";
import ExperimentScene from "./ExperimentScene.vue";
import ExperimentView from "./ExperimentView.vue";

vi.mock("@/api/advisor", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/advisor")>();
  return {
    ...actual,
    getAdvisorAssignment: vi.fn(),
  };
});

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
    getMyProgress: vi.fn(async () => []),
  };
});

vi.mock("@/api/buildings", () => ({ getBuilding: vi.fn(async () => ({ experiments: [] })) }));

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

async function mountS13(
  path = "/experiments/cpu-scheduling",
  options: { authenticated?: boolean } = {},
) {
  const pinia = createPinia();
  setActivePinia(pinia);
  if (options.authenticated) {
    const authStore = useAuthStore();
    authStore.setSession({
      access_token: "test-session-token",
      token_type: "Bearer",
      expires_in: 900,
      user: {
        id: 1,
        email: "tester@example.com",
        nickname: "테스터",
        role: "student",
        email_verified: true,
        auth_provider: "local",
        created_at: "2026-12-19T00:00:00Z",
      },
    });
  }
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: "/experiments/:slug", name: "S13", component: ExperimentView },
      { path: "/experiments/:slug/result", name: "S14", component: { template: "<div />" } },
      { path: "/lounge/write", name: "S27-write", component: { template: "<div />" } },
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

  it("설명을 소제목마다 한 장씩 넘기고 출처는 마지막 장에 둔다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({ content: "## 개념 소개\n첫 장\n\n## 결과 해석\n둘째 장" }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    const { wrapper } = await mountS13();
    await flushPromises();

    const content = () => wrapper.find("[data-testid='experiment-content']").text();
    expect(content()).toContain("첫 장");
    expect(content()).not.toContain("둘째 장");
    expect(wrapper.find("[data-testid='experiment-sources']").exists()).toBe(false);

    await wrapper.find("[data-testid='intro-next-section']").trigger("click");
    expect(content()).toContain("둘째 장");
    expect(wrapper.find("[data-testid='experiment-sources']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='intro-next-section']").exists()).toBe(false);

    await wrapper.find("[data-testid='intro-section-0']").trigger("click");
    expect(content()).toContain("첫 장");
  });

  it("왼쪽 장면에서 다음 단계·조교·개념 설명으로 갈 수 있다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        content:
          "## 개념 소개\n첫 문장이다. 둘째다. 셋째다. 넷째다.\n\n## 결과 해석\n시작이다. 가다. 나다. CPU 스케줄링은 순서를 정한다.",
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    const { wrapper } = await mountS13();
    await flushPromises();

    // 처음에는 핵심 문장과 두 문장만 보이고, 나머지는 눌러서 편다
    expect(wrapper.find("[data-testid='intro-lead']").text()).toBe("첫 문장이다.");
    expect(wrapper.findAll("[data-testid='intro-point']")).toHaveLength(2);
    await wrapper.find("[data-testid='intro-more']").trigger("click");
    expect(wrapper.findAll("[data-testid='intro-point']")).toHaveLength(3);

    // 개념 이름표 → 그 개념을 설명하는 장을 열고 접힌 문장도 펼친다
    await wrapper.find("[data-testid='concept-chip']").trigger("click");
    await flushPromises();
    expect(wrapper.find(".is-focused").text()).toContain("CPU 스케줄링은 순서를 정한다.");

    // 3D가 없는 환경에서는 같은 버튼이 장면 아래에 나온다
    await wrapper.find("[data-testid='scene-action-ask']").trigger("click");
    expect(wrapper.find("[data-testid='desktop-assistant-toggle']").text()).toBe("조교 닫기");
    await wrapper.find("[data-testid='scene-action-start']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='step-operate']").exists()).toBe(true);
  });

  it("손잡이를 누르면 글 칸이 전체 화면이 되고, 다시 누르면 돌아온다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({ content: "## 개념 소개\n첫째다. 둘째다. 셋째다. 넷째다." }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    const { wrapper } = await mountS13();
    await flushPromises();
    const handle = wrapper.find("[data-testid='panel-handle']");
    const stage = () => wrapper.find(".experiment-stage").classes();
    expect(handle.attributes("aria-expanded")).toBe("false");
    expect(wrapper.findAll("[data-testid='intro-point']")).toHaveLength(2);

    await handle.trigger("click");
    expect(handle.attributes("aria-expanded")).toBe("true");
    expect(stage()).toContain("experiment-stage--wide");
    // 넓은 화면에서는 접지 않고, 가려진 장면은 누를 수 없다
    expect(wrapper.findAll("[data-testid='intro-point']")).toHaveLength(3);
    expect(wrapper.find("[data-testid='s13-scene']").attributes("inert")).toBeDefined();

    await handle.trigger("click");
    expect(stage()).not.toContain("experiment-stage--wide");
    expect(wrapper.find("[data-testid='s13-scene']").attributes("inert")).toBeUndefined();

    // 실험 단계는 원래 화면을 다 쓰므로 손잡이가 없다
    await handle.trigger("click");
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='panel-handle']").exists()).toBe(false);
    expect(stage()).not.toContain("experiment-stage--wide");
  });

  it("연구실은 하는 도중에는 그대로 있다가, 실험을 끝내면 연구동과 똑같이 채워진다", async () => {
    const slugs = ["cpu-scheduling", "b", "c", "d", "e", "f"];
    vi.mocked(getBuilding).mockResolvedValue({
      experiments: slugs.map((slug) => ({ slug })),
    } as BuildingDetail);
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.putExperimentProgress).mockImplementation(
      async (_slug, { status }) => ({ status }) as experimentsApi.ExperimentProgress,
    );
    const open = async (completed: string[]) => {
      vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
        status: completed.includes("cpu-scheduling") ? "completed" : "in_progress",
        last_state: null,
      } as experimentsApi.ExperimentProgress);
      vi.mocked(experimentsApi.getMyProgress).mockResolvedValue(
        completed.map(
          (slug) =>
            ({ experiment_slug: slug, status: "completed" }) as experimentsApi.MyProgressItem,
        ),
      );
      const { wrapper } = await mountS13(undefined, { authenticated: true });
      await flushPromises();
      const scene = wrapper.findComponent(ExperimentScene);
      return {
        wrapper,
        stage: () => scene.props("roomStage"),
        shown: scene.props("shownStage"),
      };
    };
    const lab = (count: number) => roomStageFor(count / slugs.length);

    // 설명을 읽고 실험까지 가도 끝내기 전에는 아무것도 들어오지 않고, 끝내면 연구동의 1개 완료와 같다
    const first = await open([]);
    expect([first.stage(), first.shown]).toEqual([0, 0]);
    const now = () => first.wrapper.findComponent(ExperimentScene).props("roomStage");
    await first.wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await first.wrapper.find("[data-testid='step-btn-1']").trigger("click");
    expect(now()).toBe(0);
    await first.wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await first.wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(now()).toBe(lab(1));
    expect(lab(1)).toBe(2);

    // 이미 끝낸 실험을 다시 열면 연구동에서 보던 방 그대로다
    const again = await open(["cpu-scheduling"]);
    expect([again.stage(), again.shown]).toEqual([lab(1), lab(1)]);
    const fifth = await open(["b", "c", "d", "e", "f"]);
    expect([fifth.stage(), fifth.shown]).toEqual([lab(5), lab(5)]);
    const all = await open(slugs);
    expect([all.stage(), all.shown]).toEqual([8, 8]);

    // 진행 기록을 못 불러오면 연구동처럼 완성된 방을 보여 준다
    vi.mocked(experimentsApi.getMyProgress).mockRejectedValueOnce(new Error("network"));
    const { wrapper: failed } = await mountS13(undefined, { authenticated: true });
    await flushPromises();
    expect(failed.findComponent(ExperimentScene).props("roomStage")).toBe(8);
    vi.mocked(getBuilding).mockResolvedValue({ experiments: [] } as unknown as BuildingDetail);
    vi.mocked(experimentsApi.getMyProgress).mockResolvedValue([]);
  });

  it("채점 중에는 다음 화면 버튼이 눌리지 않고, 늦게 온 답 저장 응답이 끝낸 실험을 되돌리지 않는다", async () => {
    const slugs = ["cpu-scheduling", "b", "c"];
    vi.mocked(getBuilding).mockResolvedValue({
      experiments: slugs.map((slug) => ({ slug })),
    } as BuildingDetail);
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 901, key: "q1", kind: "predict", body: "질문", choices: ["RR", "SJF"] },
    ]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      status: "in_progress",
      attempts: 0,
      last_state: null,
    } as unknown as experimentsApi.ExperimentProgress);
    vi.mocked(experimentsApi.getMyProgress).mockResolvedValue([]);
    const late: (() => void)[] = [];
    vi.mocked(experimentsApi.putExperimentProgress).mockImplementation((_slug, { status }) => {
      const saved = { status } as experimentsApi.ExperimentProgress;
      return status === "completed"
        ? Promise.resolve(saved)
        : new Promise((resolve) => late.push(() => resolve(saved)));
    });
    let grade!: () => void;
    vi.mocked(experimentsApi.submitQuestionAttempt).mockReturnValue(
      new Promise((resolve) => {
        grade = () =>
          resolve({
            attempt_id: 1,
            saved: true,
            question_id: 901,
            is_correct: true,
            answer: "RR",
            explanation: "해설",
            misconception: null,
            created_at: "2026-12-19T00:00:00Z",
          });
      }),
    );
    const { wrapper } = await mountS13(undefined, { authenticated: true });
    await flushPromises();
    for (const id of ["intro-next-btn", "operate-next-btn", "quiz-choice-0", "quiz-next-btn"]) {
      await wrapper.get(`[data-testid='${id}']`).trigger("click");
      await flushPromises();
    }
    expect(wrapper.find("[data-testid='go-s14-btn']").exists()).toBe(false);
    expect(wrapper.get("[data-testid='step-result']").text()).toContain("채점 중…");

    grade();
    await flushPromises();
    expect(wrapper.find("[data-testid='go-s14-btn']").exists()).toBe(true);
    const room = () => wrapper.findComponent(ExperimentScene).props("roomStage");
    expect(room()).toBe(roomStageFor(1 / slugs.length));

    expect(late.length).toBeGreaterThan(0);
    late.forEach((respond) => respond());
    await flushPromises();
    expect(room()).toBe(roomStageFor(1 / slugs.length));
    vi.mocked(getBuilding).mockResolvedValue({ experiments: [] } as unknown as BuildingDetail);
  });

  it("설명을 넘겨도 연구실에 물건이 들어오지 않고, 전에 끝낸 실험은 채워진 채로 연다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({ content: "## 개념 소개\n하나.\n\n## 결과 해석\n둘." }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    const { wrapper } = await mountS13();
    await flushPromises();
    const stage = () => wrapper.findComponent(ExperimentScene).props("roomStage");
    expect(stage()).toBe(0);
    await wrapper.find("[data-testid='intro-next-section']").trigger("click");
    expect(stage()).toBe(0);
    wrapper.unmount();

    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      status: "completed",
      last_state: null,
    } as experimentsApi.ExperimentProgress);
    const done = await mountS13(undefined, { authenticated: true });
    await flushPromises();
    const scene = done.wrapper.findComponent(ExperimentScene);
    expect(scene.props("roomStage")).toBe(8);
    expect(scene.props("shownStage")).toBe(8);
  });

  it("넓은 화면에서는 버튼으로 조교를 열고 닫는다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    const { wrapper } = await mountS13();
    await flushPromises();

    const toggle = wrapper.find("[data-testid='desktop-assistant-toggle']");
    const drawer = wrapper.find("[data-testid='desktop-assistant-slot']");
    expect(toggle.attributes("aria-expanded")).toBe("false");
    expect(drawer.attributes("style")).toContain("display: none");

    await toggle.trigger("click");
    expect(toggle.attributes("aria-expanded")).toBe("true");
    expect(drawer.attributes("style") ?? "").not.toContain("display: none");

    await drawer.get("[data-testid='assistant-close']").trigger("click");
    expect(toggle.attributes("aria-expanded")).toBe("false");
    expect(drawer.attributes("style")).toContain("display: none");
  });

  it("404 응답이면 없는 실험 안내와 캠퍼스로 돌아가기 링크를 보여 준다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockRejectedValue(
      new ApiError({ status: 404, code: "NOT_FOUND", message: "실험을 찾을 수 없어요." }),
    );

    const { wrapper } = await mountS13("/experiments/missing-exp");
    await flushPromises();

    expect(wrapper.find("[data-testid='s13-not-found']").exists()).toBe(true);
    expect(wrapper.text()).toContain("없는 실험이에요");
    expect(wrapper.find("[data-testid='s13-back-campus']").text()).toBe("캠퍼스로 돌아가기");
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
    // 화면이 뜨지 않아도 나가는 버튼은 있다
    expect(wrapper.get("[data-testid='home-button']").attributes("href")).toBe("/campus");
    await wrapper.find("[data-testid='error-retry']").trigger("click");
    await flushPromises();

    expect(experimentsApi.getExperimentDetail).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[data-testid='s13-header']").exists()).toBe(true);
  });

  it("처음 열면 ②③④가 잠겨 있고, 앞 단계의 버튼을 눌러야 하나씩 열리며, 지난 단계로 돌아갈 수 있다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 91, key: "q1", kind: "predict", body: "질문 1", choices: ["A", "B"] },
    ]);

    const { wrapper } = await mountS13();
    await flushPromises();
    const has = (id: string) => wrapper.find(`[data-testid='${id}']`).exists();
    const click = (id: string) => wrapper.get(`[data-testid='${id}']`).trigger("click");
    const step = (no: number) => wrapper.get(`[data-testid='step-btn-${no}']`);
    const locked = () => [1, 2, 3, 4].filter((no) => step(no).attributes("disabled") !== undefined);

    expect([1, 2, 3, 4].map((no) => step(no).text())).toEqual([
      "1 설명",
      "2 실험",
      "3 문제",
      "4 결과",
    ]);
    expect(locked()).toEqual([2, 3, 4]);
    expect(step(2).attributes("title")).toContain("① 설명");
    expect(step(3).attributes("title")).toContain("② 실험");
    expect(step(4).attributes("title")).toContain("③ 문제를 모두 고르고");
    await step(3).trigger("click");
    expect(has("step-intro")).toBe(true);

    // ① → ②: 문제는 아직 잠겨 있다
    expect(wrapper.get("[data-testid='intro-next-btn']").text()).toBe("② 실험하기 →");
    await click("intro-next-btn");
    expect(has("step-operate")).toBe(true);
    expect(step(2).attributes("aria-current")).toBe("step");
    expect(locked()).toEqual([3, 4]);

    // ② → ③
    expect(wrapper.get("[data-testid='operate-next-btn']").text()).toBe("③ 문제 풀기 →");
    await click("operate-next-btn");
    expect(has("step-predict")).toBe(true);
    expect(step(3).attributes("aria-current")).toBe("step");
    expect(locked()).toEqual([4]);
    expect(wrapper.get("[data-testid='quiz-next-btn']").text()).toBe("④ 결과 확인하기 →");

    // 지난 단계로 돌아가도 열린 단계는 그대로다
    await step(1).trigger("click");
    expect(has("step-intro")).toBe(true);
    await step(3).trigger("click");
    expect(has("step-predict")).toBe(true);
  });

  it.each([
    ["문제가 있는", [{ id: 92, key: "q1", kind: "ox" as const, body: "질문", choices: null }]],
    ["문제가 없는", []],
  ])("%s 실험의 네 단계 어디에도 '예측'이라는 말이 없다", async (_name, questions) => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue(questions);
    vi.mocked(experimentsApi.submitQuestionAttempt).mockResolvedValue({
      attempt_id: null,
      saved: false,
      question_id: 92,
      is_correct: true,
      answer: true,
      explanation: "해설",
      misconception: null,
      created_at: "2026-12-19T00:00:00Z",
    });
    const { wrapper } = await mountS13();
    await flushPromises();
    // 버튼의 title 같은 속성까지 본다
    const check = () => expect(wrapper.html()).not.toContain("예측");
    check();
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    check();
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    check();
    await wrapper.find("[data-testid='step-btn-3']").trigger("click");
    check();
    if (questions.length > 0) {
      await wrapper.find("[data-testid='quiz-ox-o']").trigger("click");
      await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
      await flushPromises();
      expect(wrapper.get("[data-testid='attempt-card-92']").text()).toContain("내 답: O");
      check();
    }
  });

  it("단계를 넘기면 아래로 내려가 있던 화면이 새 단계의 처음으로 올라간다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    const { wrapper } = await mountS13();
    await flushPromises();
    const shown: (string | undefined)[] = [];
    // jsdom에는 scrollIntoView가 없다
    Element.prototype.scrollIntoView = function (this: Element) {
      shown.push((this as HTMLElement).dataset.testid);
    };
    try {
      await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
      await flushPromises();
      await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
      await flushPromises();
      expect(shown).toEqual(["step-operate", "step-result"]);
    } finally {
      Reflect.deleteProperty(Element.prototype, "scrollIntoView");
    }
  });

  it("왼쪽 장면은 ② 실험에서만 시뮬레이터에 자리를 내준다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 93, key: "q1", kind: "predict", body: "질문 1", choices: ["A", "B"] },
    ]);
    const { wrapper } = await mountS13();
    await flushPromises();
    const scene = () => wrapper.find("[data-testid='s13-scene']").exists();
    // 문제가 있어도 실험대 버튼은 바로 실험으로 간다
    const start = wrapper.get("[data-testid='scene-action-start']");
    expect(start.text()).toBe("실험 시작하기 →");
    expect(scene()).toBe(true);
    await start.trigger("click");
    expect(wrapper.find("[data-testid='step-operate']").exists()).toBe(true);
    expect(scene()).toBe(false);
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    expect(scene()).toBe(true);
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='step-result']").exists()).toBe(true);
    expect(scene()).toBe(true);
  });

  it("문제가 없는 실험은 ② 실험에서 바로 ④ 결과로 가고, 지난 단계로 돌아갈 수 있다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS13();
    await flushPromises();
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    const next = wrapper.get("[data-testid='operate-next-btn']");
    expect(next.text()).toBe("④ 결과 확인하기 →");
    await next.trigger("click");
    expect(wrapper.find("[data-testid='step-result']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='result-no-quiz']").exists()).toBe(true);

    // ③을 눌러 봐도 빈 안내에서 ④로 돌아올 수 있다
    await wrapper.find("[data-testid='step-btn-3']").trigger("click");
    expect(wrapper.find("[data-testid='step-predict']").text()).toContain(
      "이 실험은 문제가 없어요",
    );
    await wrapper.find("[data-testid='skip-empty-quiz-btn']").trigger("click");
    expect(wrapper.find("[data-testid='step-result']").exists()).toBe(true);

    await wrapper.find("[data-testid='step-btn-1']").trigger("click");
    expect(wrapper.find("[data-testid='step-intro']").exists()).toBe(true);
  });

  it("지원하지 않는 시뮬레이터 타입(cache_toggle)이면 ②에서 준비 중 안내를 표시한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        slug: "cache-toggle",
        building_slug: "control-room",
        building_name: "관제실",
        type_key: "cache_toggle",
        title: "캐시 끄기",
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS13("/experiments/cache-toggle");
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='unsupported-simulator']").text()).toContain(
      "이 시뮬레이터는 준비 중이에요",
    );
  });

  it.each([
    ["db_index", "db-index-simulator", "metric-pages_read"],
    ["hash_table", "hash-table-simulator", "metric-collisions"],
  ])(
    "%s 실험은 ②에서 시뮬레이터를, ④에서 결과 지표를 보여 준다",
    async (typeKey, simId, metricId) => {
      vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
        makeExperiment({ slug: "structure-lab", type_key: typeKey, config: {} }),
      );
      vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

      const { wrapper } = await mountS13("/experiments/structure-lab");
      await flushPromises();

      await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
      expect(wrapper.find(`[data-testid='${simId}']`).exists()).toBe(true);
      await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
      expect(wrapper.find(`[data-testid='${metricId}']`).exists()).toBe(true);
    },
  );

  it("출처 URL이 http/https가 아니면(javascript: 등) 링크가 아닌 텍스트로만 표시한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        sources: [
          { title: "안전한 출처", url: "https://example.com/doc" },
          { title: "위험 출처", url: "javascript:alert(1)" },
        ],
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS13();
    await flushPromises();

    const sourcesEl = wrapper.find("[data-testid='experiment-sources']");
    const links = sourcesEl.findAll("a");
    expect(links).toHaveLength(1);
    expect(links[0]!.attributes("href")).toBe("https://example.com/doc");
    expect(sourcesEl.find("[data-testid='source-plain-text']").text()).toBe("위험 출처");
  });
});

describe("S13 퀴즈·힌트·결과 제출", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("③에서 힌트 1→2→3(has_next=false 시 숨김)과 답을 기억만 하고, ④에서 context·hint_level·elapsed_ms로 제출한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        misconceptions: [
          { id: "sjf-always-optimal", text: "SJF는 항상 평균 대기 시간이 가장 짧다" },
          { id: "rr-always-fast", text: "RR은 어떤 작업 조합에서도 빠르다" },
        ],
      }),
    );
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
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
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

    // 다 고르기 전에는 ④가 왜 잠겨 있는지 알려 준다
    expect(wrapper.get("[data-testid='quiz-next-hint']").text()).toContain("(0/2)");
    expect(wrapper.get("[data-testid='quiz-next-btn']").attributes("disabled")).toBeDefined();
    expect(wrapper.get("[data-testid='quiz-next-hint']").text()).toContain("④ 결과에서 채점돼요");
    expect(wrapper.get("[data-testid='step-btn-4']").attributes("title")).toContain("문제를 모두");

    // 1번 문항 답 선택 — 아직 제출하지 않는다
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    expect(wrapper.get("[data-testid='quiz-next-hint']").text()).toContain("(1/2)");
    expect(experimentsApi.submitQuestionAttempt).not.toHaveBeenCalled();

    // 2번 문항(OX) 답 선택
    await wrapper.find("[data-testid='quiz-next-q']").trigger("click");
    await wrapper.find("[data-testid='quiz-ox-o']").trigger("click");
    expect(experimentsApi.submitQuestionAttempt).not.toHaveBeenCalled();
    expect(wrapper.find("[data-testid='quiz-next-hint']").exists()).toBe(false);

    // ④ 결과 진입 시 제출
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    expect(wrapper.get("[data-testid='step-btn-4']").attributes("title")).toBeUndefined();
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
    expect(wrapper.find("[data-testid='attempt-misconception-102']").text()).toBe(
      "확인해 볼 오개념: RR은 어떤 작업 조합에서도 빠르다",
    );
    expect(wrapper.text()).not.toContain("rr-always-fast");
  });

  it("④ 오개념 id와 맞는 문장이 실험 정보에 없으면 오개념 줄을 숨기고 id를 노출하지 않는다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        misconceptions: [{ id: "rr-always-fast", text: "RR은 어떤 작업 조합에서도 빠르다" }],
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 111, key: "q1", kind: "predict", body: "질문 1", choices: ["A", "B"] },
    ]);
    vi.mocked(experimentsApi.submitQuestionAttempt).mockResolvedValue({
      attempt_id: null,
      saved: false,
      question_id: 111,
      is_correct: false,
      answer: "B",
      explanation: "오답 해설",
      misconception: "small-quantum-always-better",
      created_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13();
    await flushPromises();
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='attempt-verdict-111']").text()).toBe("오답");
    expect(wrapper.find("[data-testid='attempt-explanation-111']").text()).toBe("오답 해설");
    expect(wrapper.find("[data-testid='attempt-misconception-111']").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("small-quantum-always-better");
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
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='attempt-error-201']").text()).toContain("42초");
    await wrapper.find("[data-testid='retry-attempt-201']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[data-testid='attempt-verdict-201']").text()).toBe("정답");
  });

  it("④ → ② → ④ 재진입 시 답안 중복 제출과 completed 중복 저장을 하지 않으며, ③은 읽기 전용이 된다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      {
        id: 301,
        key: "q1",
        kind: "predict",
        body: "더 빠른 알고리즘은?",
        choices: ["FCFS", "SJF"],
      },
    ]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "completed",
      best_score: 0,
      attempts: 1,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(experimentsApi.submitQuestionAttempt).mockResolvedValue({
      attempt_id: 10,
      saved: true,
      question_id: 301,
      is_correct: false,
      answer: "SJF",
      explanation: "짧은 작업 우선이 평균 대기 시간이 짧아요.",
      misconception: null,
      created_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: true });
    await flushPromises();

    // ② → ③에서 오답 FCFS 선택 → ④
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(1);
    const completedCallsBefore = vi
      .mocked(experimentsApi.putExperimentProgress)
      .mock.calls.filter(([, payload]) => payload.status === "completed").length;
    expect(completedCallsBefore).toBe(1);

    // ④ → ② → ③ → ④ 재진입: 제출·completed 호출 수가 늘지 않는다
    await wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(1);
    const completedCallsAfter = vi
      .mocked(experimentsApi.putExperimentProgress)
      .mock.calls.filter(([, payload]) => payload.status === "completed").length;
    expect(completedCallsAfter).toBe(1);
    expect(wrapper.find("[data-testid='attempt-verdict-301']").text()).toBe("오답");

    // ④ 뒤 ③으로 돌아가면 읽기 전용이며 정답·해설을 보여 주고 답을 바꿀 수 없다
    await wrapper.find("[data-testid='step-btn-3']").trigger("click");
    expect(wrapper.find("[data-testid='quiz-choice-1']").attributes("disabled")).toBeDefined();
    expect(wrapper.find("[data-testid='quiz-readonly-result']").text()).toContain("SJF");
    await wrapper.find("[data-testid='quiz-choice-1']").trigger("click");

    await wrapper.find("[data-testid='step-btn-4']").trigger("click");
    await flushPromises();
    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(1);
    expect(wrapper.find("[data-testid='attempt-verdict-301']").text()).toBe("오답");
  });

  it("일부 문항만 실패한 경우 실패한 문항만 다시 제출된다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 401, key: "q1", kind: "predict", body: "문항 1", choices: ["A", "B"] },
      { id: 402, key: "q2", kind: "predict", body: "문항 2", choices: ["C", "D"] },
    ]);
    vi.mocked(experimentsApi.submitQuestionAttempt)
      .mockResolvedValueOnce({
        attempt_id: 1,
        saved: false,
        question_id: 401,
        is_correct: true,
        answer: "A",
        explanation: "해설 1",
        misconception: null,
        created_at: "2026-12-19T00:00:00Z",
      })
      .mockRejectedValueOnce(
        new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "일시 오류" }),
      )
      .mockResolvedValueOnce({
        attempt_id: 2,
        saved: false,
        question_id: 402,
        is_correct: true,
        answer: "C",
        explanation: "해설 2",
        misconception: null,
        created_at: "2026-12-19T00:00:00Z",
      });

    const { wrapper } = await mountS13();
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-q']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(2);
    expect(wrapper.find("[data-testid='attempt-verdict-401']").text()).toBe("정답");
    expect(wrapper.find("[data-testid='retry-attempt-402']").exists()).toBe(true);
    expect(wrapper.find("[data-testid='retry-attempt-401']").exists()).toBe(false);

    // 실패한 402만 다시 제출
    await wrapper.find("[data-testid='retry-attempt-402']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(3);
    expect(experimentsApi.submitQuestionAttempt).toHaveBeenLastCalledWith(402, expect.any(Object));
    expect(wrapper.find("[data-testid='attempt-verdict-402']").text()).toBe("정답");
  });

  it("퀴즈 선택지는 roving tabindex와 화살표 키(ArrowDown/ArrowUp)로 선택과 포커스를 순환 이동한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      {
        id: 405,
        key: "q_kb",
        kind: "predict",
        body: "키보드 내비게이션 문항",
        choices: ["FCFS", "SJF", "RR"],
      },
    ]);

    const pinia = createPinia();
    setActivePinia(pinia);
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [
        { path: "/experiments/:slug", name: "S13", component: ExperimentView },
        { path: "/labs/:slug", name: "S12", component: { template: "<div />" } },
        { path: "/login", name: "S02", component: { template: "<div />" } },
      ],
    });
    await router.push("/experiments/cpu-scheduling");
    await router.isReady();

    const wrapper = mount(ExperimentView, {
      global: { plugins: [pinia, router] },
      attachTo: document.body,
    });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");

    const c0 = wrapper.find("[data-testid='quiz-choice-0']");
    const c1 = wrapper.find("[data-testid='quiz-choice-1']");
    const c2 = wrapper.find("[data-testid='quiz-choice-2']");

    // 초기 roving tabindex: 첫 선택지만 0, 나머지 -1
    expect(c0.attributes("tabindex")).toBe("0");
    expect(c1.attributes("tabindex")).toBe("-1");
    expect(c2.attributes("tabindex")).toBe("-1");

    // ArrowDown: 0 → 1 선택 + 포커스 + tabindex 이동
    (c0.element as HTMLButtonElement).focus();
    await c0.trigger("keydown", { key: "ArrowDown" });
    expect(c1.attributes("aria-checked")).toBe("true");
    expect(c1.attributes("tabindex")).toBe("0");
    expect(c0.attributes("tabindex")).toBe("-1");
    expect(document.activeElement).toBe(c1.element);

    // ArrowUp 두 번: 1 → 0 → 2(끝으로 순환)
    await c1.trigger("keydown", { key: "ArrowUp" });
    expect(c0.attributes("aria-checked")).toBe("true");
    expect(document.activeElement).toBe(c0.element);

    await c0.trigger("keydown", { key: "ArrowUp" });
    expect(c2.attributes("aria-checked")).toBe("true");
    expect(c2.attributes("tabindex")).toBe("0");
    expect(document.activeElement).toBe(c2.element);

    wrapper.unmount();
  });
});

describe("S13 진행 저장·이어하기·지도교수 과제", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.useRealTimers();
  });

  it("비로그인은 진행 PUT을 호출하지 않고 안내를 표시한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: false });
    await flushPromises();

    expect(wrapper.find("[data-testid='anon-notice']").exists()).toBe(true);
    expect(experimentsApi.getExperimentProgress).not.toHaveBeenCalled();
    expect(experimentsApi.putExperimentProgress).not.toHaveBeenCalled();
  });

  it("로그인 시 ①에서 in_progress 저장, ② 상태 변경은 3초 디바운스, 4096B 초과는 경고만 남기고 저장 안 함, ④에서 completed 저장", async () => {
    vi.useFakeTimers();
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});

    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: true });
    await flushPromises();

    // ① 진입 시 in_progress 저장
    expect(experimentsApi.putExperimentProgress).toHaveBeenCalledTimes(1);
    expect(experimentsApi.putExperimentProgress).toHaveBeenLastCalledWith("cpu-scheduling", {
      status: "in_progress",
    });

    // ② 상태 변경 3초 디바운스
    const validState = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "RR", quantum: 2 }),
      5,
    );
    const vm = wrapper.vm as unknown as {
      scheduleStateSave: (s: CpuSchedulerState) => void;
    };
    vm.scheduleStateSave(validState);
    expect(experimentsApi.putExperimentProgress).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(2999);
    expect(experimentsApi.putExperimentProgress).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(1);
    await flushPromises();
    expect(experimentsApi.putExperimentProgress).toHaveBeenCalledTimes(2);
    expect(experimentsApi.putExperimentProgress).toHaveBeenLastCalledWith("cpu-scheduling", {
      status: "in_progress",
      last_state: validState,
    });

    // 4096바이트 초과 상태는 저장하지 않고 console.warn만 호출
    const oversizedState: CpuSchedulerState = {
      ...validState,
      gantt: Array.from({ length: 400 }, (_, i) => [`P${i}_LONG_LABEL`, i, i + 1]),
    };
    vm.scheduleStateSave(oversizedState);
    await vi.advanceTimersByTimeAsync(3000);
    await flushPromises();
    expect(experimentsApi.putExperimentProgress).toHaveBeenCalledTimes(2);
    expect(warnSpy).toHaveBeenCalledTimes(1);

    // ④ 진입 시 completed 저장
    vm.scheduleStateSave(validState);
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();

    expect(experimentsApi.putExperimentProgress).toHaveBeenLastCalledWith("cpu-scheduling", {
      status: "completed",
      last_state: validState,
    });

    warnSpy.mockRestore();
    vi.useRealTimers();
  });

  it("저장된 last_state가 있으면 이어하기 배너를 띄우고, 이어서 하기 선택 시 설정과 tick을 복원한다", async () => {
    const savedState = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "SRTF" }),
      7,
    );
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: savedState,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: savedState,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: true });
    await flushPromises();

    expect(wrapper.find("[data-testid='resume-banner']").exists()).toBe(true);
    await wrapper.find("[data-testid='resume-continue-btn']").trigger("click");

    expect(wrapper.find("[data-testid='step-operate']").exists()).toBe(true);
    const vm = wrapper.vm as unknown as {
      startState: { config: { algorithm: string }; initialTick: number; source: string };
    };
    expect(vm.startState.source).toBe("last_state");
    expect(vm.startState.config.algorithm).toBe("SRTF");
    expect(vm.startState.initialTick).toBe(7);
  });

  it("과제로 열면 simulator_config가 기본 설정보다 우선하고, 과제 퀴즈를 context=advisor로 제출한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: SIMULATORS.cpu_scheduler.toSimulatorState(
        SIMULATORS.cpu_scheduler.run({ algorithm: "SJF" }),
        3,
      ),
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(advisorApi.getAdvisorAssignment).mockResolvedValue({
      id: 42,
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      experiment_title: "CPU 스케줄링 실험실",
      building_slug: "os",
      type_key: "cpu_scheduler",
      kind: "misconception_lab",
      misconception_id: "rr-always-fast",
      misconception: "RR은 항상 빠르다",
      reason: "길이가 같은 4개 프로세스에서 RR과 SJF를 비교해 보세요.",
      status: "assigned",
      due_at: null,
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
      simulator_config: { algorithm: "RR", quantum: 1 },
      questions: [
        {
          id: 501,
          key: "aq1",
          kind: "predict",
          body: "이 과제에서 더 빠른 알고리즘은?",
          choices: ["RR", "SJF"],
          context: "advisor",
        },
      ],
    });
    vi.mocked(experimentsApi.submitQuestionAttempt).mockResolvedValue({
      attempt_id: 99,
      saved: true,
      question_id: 501,
      is_correct: true,
      answer: "SJF",
      explanation: "동일 버스트에서는 SJF가 더 짧습니다.",
      misconception: null,
      created_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13("/experiments/cpu-scheduling?assignment=42", {
      authenticated: true,
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='assignment-banner']").text()).toContain(
      "길이가 같은 4개 프로세스에서 RR과 SJF를 비교해 보세요.",
    );
    expect(wrapper.find("[data-testid='assignment-misconception']").text()).toContain(
      "RR은 항상 빠르다",
    );

    const vm = wrapper.vm as unknown as {
      startState: { config: { algorithm: string; quantum: number }; source: string };
    };
    expect(vm.startState.source).toBe("assignment");
    expect(vm.startState.config.algorithm).toBe("RR");
    expect(vm.startState.config.quantum).toBe(1);

    // ②는 과제 설정으로 열리고, ③에서 과제 문제를 푼다
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    expect(wrapper.get("[data-testid='algo-btn-RR']").attributes("aria-pressed")).toBe("true");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    expect(wrapper.get("[data-testid='quiz-body']").text()).toBe("이 과제에서 더 빠른 알고리즘은?");
    await wrapper.find("[data-testid='quiz-choice-1']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledWith(501, {
      answer: "SJF",
      context: "advisor",
      hint_level: 0,
      elapsed_ms: expect.any(Number),
    });
  });

  it("과제 404면 기본 설정으로 열고 과제 불러오기 실패 배너를 보여 준다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(advisorApi.getAdvisorAssignment).mockRejectedValue(
      new ApiError({ status: 404, code: "NOT_FOUND", message: "없음" }),
    );

    const { wrapper } = await mountS13("/experiments/cpu-scheduling?assignment=999", {
      authenticated: true,
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='assignment-banner']").text()).toContain(
      "과제를 불러오지 못했어요",
    );
    const vm = wrapper.vm as unknown as {
      startState: { config: { algorithm: string }; source: string };
    };
    expect(vm.startState.source).toBe("default");
    expect(vm.startState.config.algorithm).toBe("FCFS");
  });

  it("설정 우선순위는 재진입 상태 > 과제 > last_state > 기본 설정 순이다", () => {
    const defaultConfig = { algorithm: "FCFS" };
    const lastState = { type: "cpu_scheduler", t: 4, config: { algorithm: "SJF" } };
    const assignmentConfig = { algorithm: "RR", quantum: 3 };
    const reentryState = { type: "cpu_scheduler", t: 6, config: { algorithm: "SRTF" } };

    const fromReentry = resolveStartState({
      typeKey: "cpu_scheduler",
      reentryState,
      assignmentConfig,
      lastState,
      defaultConfig,
      useLastState: true,
    });
    expect(fromReentry.source).toBe("reentry");
    expect((fromReentry.config as { algorithm: string }).algorithm).toBe("SRTF");
    expect(fromReentry.initialTick).toBe(6);

    const fromAssignment = resolveStartState({
      typeKey: "cpu_scheduler",
      assignmentConfig,
      lastState,
      defaultConfig,
      useLastState: true,
    });
    expect(fromAssignment.source).toBe("assignment");
    expect((fromAssignment.config as { algorithm: string }).algorithm).toBe("RR");

    const fromLastState = resolveStartState({
      typeKey: "cpu_scheduler",
      assignmentConfig: null,
      lastState,
      defaultConfig,
      useLastState: true,
    });
    expect(fromLastState.source).toBe("last_state");
    expect((fromLastState.config as { algorithm: string }).algorithm).toBe("SJF");
    expect(fromLastState.initialTick).toBe(4);

    const fromDefault = resolveStartState({
      typeKey: "cpu_scheduler",
      assignmentConfig: null,
      lastState,
      defaultConfig,
      useLastState: false,
    });
    expect(fromDefault.source).toBe("default");
    expect((fromDefault.config as { algorithm: string }).algorithm).toBe("FCFS");
    expect(fromDefault.initialTick).toBe(0);
  });

  it("로그인 상태에서 ② 자동 저장 응답이 돌아와도 이어하기 배너가 뜨지 않고 진행 중인 tick·재생·설정이 유지된다", async () => {
    vi.useFakeTimers();
    const rafSpy = vi.spyOn(window, "requestAnimationFrame").mockImplementation(() => 1);
    const cancelRafSpy = vi.spyOn(window, "cancelAnimationFrame").mockImplementation(() => {});

    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });

    let resolveSavePut!: (v: experimentsApi.ExperimentProgress) => void;
    vi.mocked(experimentsApi.putExperimentProgress)
      .mockResolvedValueOnce({
        experiment_id: 1,
        experiment_slug: "cpu-scheduling",
        status: "in_progress",
        best_score: null,
        attempts: 0,
        last_state: null,
        last_visited_at: "2026-12-19T00:00:00Z",
        updated_at: "2026-12-19T00:00:00Z",
      })
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveSavePut = resolve;
          }),
      );

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: true });
    await flushPromises();

    // ② 진입 후 t=3까지 한 단계씩 진행 → 3초 뒤 저장 PUT 발송(응답 대기)
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    for (let i = 0; i < 3; i++) {
      await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    }
    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe("t = 3");

    await vi.advanceTimersByTimeAsync(3000);
    expect(experimentsApi.putExperimentProgress).toHaveBeenCalledTimes(2);
    const sentStateAtT3 = vi.mocked(experimentsApi.putExperimentProgress).mock.calls[1]![1]
      .last_state;

    // 저장 응답 전에 사용자가 t=5로 진행하고 재생 시작
    await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe("t = 5");
    await wrapper.find("[data-testid='cpu-play-btn']").trigger("click");
    expect(wrapper.find("[data-testid='cpu-play-btn']").text()).toBe("일시정지");

    // 이제 저장 응답 도착(t=3 last_state 포함)
    resolveSavePut({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: sentStateAtT3,
      last_visited_at: "2026-12-19T00:00:03Z",
      updated_at: "2026-12-19T00:00:03Z",
    });
    await flushPromises();

    // 배너는 나타나지 않고, t=5와 재생 상태가 그대로 유지된다
    expect(wrapper.find("[data-testid='resume-banner']").exists()).toBe(false);
    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe("t = 5");
    expect(wrapper.find("[data-testid='cpu-play-btn']").text()).toBe("일시정지");

    rafSpy.mockRestore();
    cancelRafSpy.mockRestore();
    vi.useRealTimers();
  });

  it("저장 응답이 오는 동안 사용자가 바꾼 시뮬레이터 설정값이 덮어써지지 않고 유지된다", async () => {
    vi.useFakeTimers();

    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });

    let resolveSavePut!: (v: experimentsApi.ExperimentProgress) => void;
    vi.mocked(experimentsApi.putExperimentProgress)
      .mockResolvedValueOnce({
        experiment_id: 1,
        experiment_slug: "cpu-scheduling",
        status: "in_progress",
        best_score: null,
        attempts: 0,
        last_state: null,
        last_visited_at: "2026-12-19T00:00:00Z",
        updated_at: "2026-12-19T00:00:00Z",
      })
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveSavePut = resolve;
          }),
      );

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: true });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    await vi.advanceTimersByTimeAsync(3000);
    expect(experimentsApi.putExperimentProgress).toHaveBeenCalledTimes(2);
    const oldFcfsState = vi.mocked(experimentsApi.putExperimentProgress).mock.calls[1]![1]
      .last_state;

    // 저장 응답 대기 중에 RR + 퀀텀 5로 설정 변경
    await wrapper.find("[data-testid='algo-btn-RR']").trigger("click");
    await wrapper.find("[data-testid='quantum-input']").setValue("5");

    // 이전 FCFS 저장 응답 도착
    resolveSavePut({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: oldFcfsState,
      last_visited_at: "2026-12-19T00:00:03Z",
      updated_at: "2026-12-19T00:00:03Z",
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='algo-btn-RR']").attributes("aria-pressed")).toBe("true");
    expect((wrapper.find("[data-testid='quantum-input']").element as HTMLInputElement).value).toBe(
      "5",
    );
    expect(wrapper.find("[data-testid='resume-banner']").exists()).toBe(false);

    vi.useRealTimers();
  });

  it("이전 slug의 늦은 응답과 저장 응답은 새 slug 화면을 덮어쓰지 않는다", async () => {
    let resolveExpA!: (v: experimentsApi.ExperimentDetail) => void;
    let resolveSaveA!: (v: experimentsApi.ExperimentProgress) => void;

    vi.mocked(experimentsApi.getExperimentDetail)
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveExpA = resolve;
          }),
      )
      .mockResolvedValueOnce(makeExperiment({ id: 2, slug: "exp-b", title: "B 실험" }));
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 2,
      experiment_slug: "exp-b",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress)
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveSaveA = resolve;
          }),
      )
      .mockResolvedValue({
        experiment_id: 2,
        experiment_slug: "exp-b",
        status: "in_progress",
        best_score: null,
        attempts: 0,
        last_state: null,
        last_visited_at: "2026-12-19T00:00:00Z",
        updated_at: "2026-12-19T00:00:00Z",
      });

    const { wrapper, router } = await mountS13("/experiments/exp-a", { authenticated: true });

    // exp-a 응답 전에 exp-b로 이동
    await router.push("/experiments/exp-b");
    await flushPromises();
    expect(wrapper.find("h1").text()).toContain("B 실험");

    // 뒤늦게 exp-a 응답이 도착해도 B 실험을 덮어쓰지 않는다
    resolveExpA(makeExperiment({ id: 1, slug: "exp-a", title: "A 실험" }));
    await flushPromises();
    expect(wrapper.find("h1").text()).toContain("B 실험");

    // B에서 시작된 진행 저장 응답이 뒤늦게 와도 다른 slug로 이동 후라면 오류 상태를 덮어쓰지 않는다
    if (resolveSaveA) {
      resolveSaveA({
        experiment_id: 1,
        experiment_slug: "exp-a",
        status: "completed",
        best_score: null,
        attempts: 0,
        last_state: null,
        last_visited_at: "2026-12-19T00:00:00Z",
        updated_at: "2026-12-19T00:00:00Z",
      });
      await flushPromises();
    }
    expect(wrapper.find("h1").text()).toContain("B 실험");
  });

  it("다른 실험의 과제 ID로 열면 안내 배너를 띄우고 기본 설정과 현재 실험 문항을 사용한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 11, key: "cpu_q1", kind: "predict", body: "CPU 원래 문항", choices: ["FCFS", "RR"] },
    ]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(advisorApi.getAdvisorAssignment).mockResolvedValue({
      id: 9,
      experiment_id: 99,
      experiment_slug: "hash-lab",
      experiment_title: "해시 실험실",
      building_slug: "ds",
      type_key: "hash_table",
      kind: "misconception_lab",
      misconception_id: "hash-bad",
      misconception: "해시 오개념",
      reason: "다른 실험 과제입니다.",
      status: "assigned",
      due_at: null,
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
      simulator_config: { capacity: 16 },
      questions: [
        {
          id: 999,
          key: "hash_q",
          kind: "predict",
          body: "해시 문항",
          choices: ["A", "B"],
          context: "advisor",
        },
      ],
    });

    const { wrapper } = await mountS13("/experiments/cpu-scheduling?assignment=9", {
      authenticated: true,
    });
    await flushPromises();

    expect(wrapper.find("[data-testid='assignment-banner']").text()).toContain(
      "이 실험의 과제가 아니에요",
    );
    const vm = wrapper.vm as unknown as {
      startState: { config: { algorithm: string }; source: string };
    };
    expect(vm.startState.source).toBe("default");
    expect(vm.startState.config.algorithm).toBe("FCFS");

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='quiz-body']").text()).toBe("CPU 원래 문항");
  });

  it("답하지 않은 채 힌트를 보고 ③을 떠났다 돌아와도 힌트 본문과 hint_level이 유지되어 ④ 제출에 반영된다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      {
        id: 701,
        key: "q1",
        kind: "predict",
        body: "힌트 유지 테스트 문항",
        choices: ["RR", "SJF"],
      },
    ]);
    vi.mocked(experimentsApi.getQuestionHint)
      .mockResolvedValueOnce({
        question_id: 701,
        level: 1,
        hint: "유지되는 힌트 1",
        max_level: 3,
        has_next: true,
      })
      .mockResolvedValueOnce({
        question_id: 701,
        level: 2,
        hint: "유지되는 힌트 2",
        max_level: 3,
        has_next: true,
      });
    vi.mocked(experimentsApi.submitQuestionAttempt).mockResolvedValue({
      attempt_id: null,
      saved: false,
      question_id: 701,
      is_correct: true,
      answer: "RR",
      explanation: "해설",
      misconception: null,
      created_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13();
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='hint-btn']").trigger("click");
    await flushPromises();
    await wrapper.find("[data-testid='hint-btn']").trigger("click");
    await flushPromises();

    // 답 선택 없이 ①로 갔다가 ③으로 복귀
    await wrapper.find("[data-testid='step-btn-1']").trigger("click");
    await wrapper.find("[data-testid='step-btn-3']").trigger("click");

    expect(wrapper.find("[data-testid='hint-item-1']").text()).toContain("유지되는 힌트 1");
    expect(wrapper.find("[data-testid='hint-item-2']").text()).toContain("유지되는 힌트 2");
    expect(wrapper.find("[data-testid='hint-level-indicator']").text()).toContain("힌트 2 / 3");

    // 답 선택 후 ④ 제출 시 hint_level: 2 반영
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();

    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledWith(701, {
      answer: "RR",
      context: "experiment",
      hint_level: 2,
      elapsed_ms: expect.any(Number),
    });
  });

  it("힌트 1단계 응답의 has_next가 false면 3단계에 도달하지 않아도 다음 힌트 버튼을 즉시 숨긴다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 702, key: "q1", kind: "predict", body: "단일 힌트 문항", choices: ["A", "B"] },
    ]);
    vi.mocked(experimentsApi.getQuestionHint).mockResolvedValueOnce({
      question_id: 702,
      level: 1,
      hint: "유일한 1단계 힌트",
      max_level: 1,
      has_next: false,
    });

    const { wrapper } = await mountS13();
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='hint-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='hint-item-1']").text()).toContain("유일한 1단계 힌트");
    expect(wrapper.find("[data-testid='hint-btn']").exists()).toBe(false);
  });

  it("조교 패널에 slug·문항 DB 번호 대신 실험 제목과 '문제 풀이'를 보여 준다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      {
        id: 7319,
        key: "q1",
        kind: "ox",
        body: "FCFS는 도착한 순서대로 실행한다.",
        choices: null,
      },
    ]);

    const { wrapper } = await mountS13();
    await flushPromises();
    const panel = wrapper.find("[data-testid='assistant-panel']");
    expect(panel.find("[data-testid='assistant-state-empty']").text()).toBe(
      "지금 보고 있는 화면: CPU 스케줄링 실험실",
    );

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(panel.find("[data-testid='assistant-question-id']").text()).toContain("문제 풀이");
    expect(panel.text()).not.toMatch(/7319|cpu-scheduling/);
  });

  it("로그인 상태에서 ② RR·tick 진행 후 ④→②→④로 재진입해도 알고리즘·tick·④ 지표·조교 요약·질문 첨부가 유지된다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper, router } = await mountS13("/experiments/cpu-scheduling", {
      authenticated: true,
    });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='algo-btn-RR']").trigger("click");
    for (let i = 0; i < 5; i += 1) {
      await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    }

    // ② → ④ 첫 진입 지표 확인
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    const firstMetricsText = wrapper.find("[data-testid='result-metrics']").text();
    expect(firstMetricsText).toContain("4.00");

    // ④ → ② 재진입: RR과 t=5가 유지돼야 한다
    await wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='algo-btn-RR']").attributes("aria-pressed")).toBe("true");
    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe("t = 5");
    expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toContain("RR");
    expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toContain("t=5");

    // ② → ④ 재진입: 지표가 기본 FCFS(10.75)로 바뀌지 않고 그대로 4.00 유지
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='result-metrics']").text()).toBe(firstMetricsText);
    expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toContain("RR");
    expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toContain("t=5");

    // 이 실험 질문하기도 재진입 후 실행한 상태(RR, t=5)를 첨부한다
    await wrapper.find("[data-testid='ask-lounge-btn']").trigger("click");
    await flushPromises();
    expect(router.currentRoute.value.path).toBe("/lounge/write");
    const taken = useExperimentHandoffStore().take();
    expect(taken?.simulatorState?.type).toBe("cpu_scheduler");
    expect(taken?.simulatorState?.t).toBe(5);
    expect((taken?.simulatorState as CpuSchedulerState).config.algorithm).toBe("RR");
  });

  it("비로그인 상태에서 ② RR·tick 진행 후 ④→②→④로 재진입해도 알고리즘·tick·④ 지표가 유지된다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: false });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='algo-btn-RR']").trigger("click");
    for (let i = 0; i < 4; i += 1) {
      await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    }

    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    const firstMetricsText = wrapper.find("[data-testid='result-metrics']").text();
    expect(firstMetricsText).toContain("4.00");

    await wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='algo-btn-RR']").attributes("aria-pressed")).toBe("true");
    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe("t = 4");

    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.find("[data-testid='result-metrics']").text()).toBe(firstMetricsText);
  });

  it("url_journey도 ④에 시뮬레이터와 같은 값의 지표 카드를 보이고, 재진입·S14 전달에서도 그대로다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        slug: "url-journey",
        building_slug: "network",
        building_name: "네트워크 연구동",
        type_key: "url_journey",
        title: "URL을 치면 일어나는 일",
        config: { rtt_ms: 50 },
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "url-journey",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });

    const { wrapper } = await mountS13("/experiments/url-journey", { authenticated: true });
    await flushPromises();
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='url-tls-1.2']").trigger("click");
    await wrapper.find("[data-testid='url-keep-alive']").setValue(true);
    await wrapper.find("[data-testid='url-finish-btn']").trigger("click");
    const engine = SIMULATORS.url_journey.run({ rtt_ms: 50, tls_version: "1.2", keep_alive: true });
    expect(wrapper.find("[data-testid='url-total']").text()).toBe(`${engine.total_ms}ms`);

    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    const cards = () =>
      wrapper.findAll("[data-testid='result-metrics'] .metric").map((el) => el.text());
    const expected = [
      `총 시간${engine.total_ms}ms`,
      `요청 1 · HTML${engine.requests[0]!.ms}ms`,
      `요청 2 · 리소스${engine.requests[1]!.ms}ms`,
    ];
    expect(cards()).toEqual(expected);
    expect(useExperimentHandoffStore().result?.metrics).toEqual({
      total_ms: engine.total_ms,
      request_1_ms: engine.requests[0]!.ms,
      request_2_ms: engine.requests[1]!.ms,
      retransmissions: 0,
    });
    // 서버로 보내는 진행 저장에는 지표를 넣지 않는다
    const lastSave = vi.mocked(experimentsApi.putExperimentProgress).mock.calls.at(-1)![1];
    expect(Object.keys(lastSave).sort()).toEqual(["last_state", "status"]);
    expect(lastSave.last_state).not.toHaveProperty("metrics");

    await wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await flushPromises();
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(cards()).toEqual(expected);
  });

  it("panel 실험에서 ② step 3까지 이동 후 ③→②로 돌아오면 step 3이 유지된다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        slug: "panel-reentry",
        type_key: "panel",
        title: "패널 실험",
        config: {
          steps: [
            { title: "1단계", body: "첫 카드" },
            { title: "2단계", body: "둘째 카드" },
            { title: "3단계", body: "셋째 카드" },
            { title: "4단계", body: "넷째 카드" },
          ],
        },
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 801, key: "pq1", kind: "predict", body: "패널 문항", choices: ["A", "B"] },
    ]);

    const { wrapper } = await mountS13("/experiments/panel-reentry", { authenticated: false });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");

    // 1/4 → 2/4 → 3/4 (0-indexed step=2, UI "3 / 4")
    await wrapper.find("[data-testid='panel-next-btn']").trigger("click");
    await wrapper.find("[data-testid='panel-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='panel-counter']").text()).toBe("3 / 4");

    // ③에서 답을 고르고 ②로 복귀
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='panel-counter']").text()).toBe("3 / 4");
    expect(wrapper.find("[data-testid='panel-card-title']").text()).toBe("3단계");
  });

  it("③ 문제에 다녀와도 ②의 알고리즘과 tick이 그대로고, 그동안 조교는 하던 실험 상태를 안다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 802, key: "q1", kind: "predict", body: "질문 1", choices: ["A", "B"] },
    ]);
    const { wrapper } = await mountS13();
    await flushPromises();
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    expect(wrapper.find("[data-testid='assistant-question-id']").exists()).toBe(false);
    await wrapper.find("[data-testid='algo-btn-RR']").trigger("click");
    for (let i = 0; i < 3; i += 1) {
      await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    }
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='assistant-state-summary']").text()).toContain("t=3");
    expect(wrapper.find("[data-testid='assistant-question-id']").exists()).toBe(true);

    await wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await flushPromises();
    expect(wrapper.get("[data-testid='algo-btn-RR']").attributes("aria-pressed")).toBe("true");
    expect(wrapper.get("[data-testid='cpu-tick']").text()).toBe("t = 3");
    expect(wrapper.find("[data-testid='assistant-question-id']").exists()).toBe(false);
  });

  it("페이지 교체 무대도 ③에 다녀오면 자리 수·폴트 기록·진행 위치가 그대로고, 저장 값에는 넣지 않는다", async () => {
    vi.useFakeTimers();
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        slug: "virtual-memory-and-paging",
        type_key: "panel",
        config: { steps: [{ title: "1단계", body: "첫 카드" }] },
      }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 803, key: "q1", kind: "predict", body: "질문 1", choices: ["A", "B"] },
    ]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      status: "not_started",
      attempts: 0,
      last_state: null,
    } as unknown as experimentsApi.ExperimentProgress);
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      status: "in_progress",
    } as experimentsApi.ExperimentProgress);
    const { wrapper } = await mountS13("/experiments/virtual-memory-and-paging", {
      authenticated: true,
    });
    await flushPromises();
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await vi.dynamicImportSettled();
    await flushPromises();
    const run = async (count: number) => {
      for (let i = 0; i < count; i += 1) {
        await vi.advanceTimersByTimeAsync(1100);
      }
    };
    // FIFO 4칸을 끝까지 돌려 기록을 남기고, 이어서 LRU를 세 번째 요청까지만 돌린다
    await wrapper.get("[data-testid='paging-frames-4']").trigger("click");
    await wrapper.get("[data-testid='paging-player-FIFO']").trigger("click");
    await run(13);
    await wrapper.get("[data-testid='paging-player-LRU']").trigger("click");
    await run(3);
    await wrapper.get("[data-testid='paging-play']").trigger("click");
    const look = () => ({
      frames: wrapper.get("[data-testid='paging-frames-4']").attributes("aria-pressed"),
      player: wrapper.get("[data-testid='paging-player-LRU']").attributes("aria-pressed"),
      records: wrapper.get("[data-testid='paging-records']").text(),
      tape: wrapper.findAll(".tape__cell").map((cell) => cell.attributes("aria-label")),
      slots: wrapper.findAll(".paging__slot").map((slot) => slot.text()),
    });
    const before = look();
    expect(before.records).toContain("10");
    expect(before.tape.filter((label) => /폴트|적중/.test(label ?? ""))).toHaveLength(3);

    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    await wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await flushPromises();
    expect(look()).toEqual(before);

    // 멈춘 곳에서 이어서 돈다
    await wrapper.get("[data-testid='paging-play']").trigger("click");
    await run(1);
    expect(look().tape.filter((label) => /폴트|적중/.test(label ?? ""))).toHaveLength(4);

    const saved = vi
      .mocked(experimentsApi.putExperimentProgress)
      .mock.calls.flatMap(([, payload]) => (payload.last_state ? [payload.last_state] : []));
    expect(saved.length).toBeGreaterThan(0);
    for (const state of saved) {
      expect(Object.keys(state as object).sort()).toEqual(["config", "step", "t", "type"]);
    }
    wrapper.unmount();
    vi.useRealTimers();
  });

  it("3D 무대가 있는 실험을 과제로 열면 새 설명 카드가 펼쳐져 있고, 그냥 열면 접혀 있다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(
      makeExperiment({
        slug: "virtual-memory-and-paging",
        type_key: "panel",
        config: { steps: [{ title: "1단계", body: "원래 카드" }] },
      }),
    );
    vi.mocked(advisorApi.getAdvisorAssignment).mockResolvedValue({
      id: 43,
      experiment_id: 1,
      experiment_slug: "virtual-memory-and-paging",
      experiment_title: "가상 메모리와 페이지 교체",
      building_slug: "os",
      type_key: "panel",
      kind: "misconception_lab",
      misconception_id: "more-frames",
      misconception: "자리를 늘리면 폴트가 늘 줄어든다",
      reason: "카드를 읽어 보세요.",
      status: "assigned",
      due_at: null,
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
      simulator_config: { steps: [{ title: "새 설명", body: "과제 카드" }] },
      questions: [],
    });
    const cards = async (path: string) => {
      const { wrapper } = await mountS13(path, { authenticated: true });
      await flushPromises();
      await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
      await vi.dynamicImportSettled();
      await flushPromises();
      const details = wrapper.get(".panel-cards");
      const seen = { open: details.attributes("open") !== undefined, text: details.text() };
      wrapper.unmount();
      return seen;
    };

    const opened = await cards("/experiments/virtual-memory-and-paging?assignment=43");
    expect(opened.open).toBe(true);
    expect(opened.text).toContain("과제 카드");
    const plain = await cards("/experiments/virtual-memory-and-paging");
    expect(plain.open).toBe(false);
    expect(plain.text).toContain("원래 카드");
  });

  it("같은 slug에서 ?assignment=만 바뀔 때 늦은 제출 응답이 새 세션을 completed나 ③ 잠금으로 만들지 않는다", async () => {
    let resolveStaleSubmit!: (v: experimentsApi.QuestionAttemptResult) => void;
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 901, key: "q1", kind: "predict", body: "일반 문항", choices: ["FCFS", "RR"] },
    ]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(experimentsApi.submitQuestionAttempt).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveStaleSubmit = resolve;
        }),
    );
    vi.mocked(advisorApi.getAdvisorAssignment).mockResolvedValue({
      id: 7,
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      experiment_title: "CPU 스케줄링 실험실",
      building_slug: "os",
      type_key: "cpu_scheduler",
      kind: "misconception_lab",
      misconception_id: "m1",
      misconception: "오개념",
      reason: "과제 사유",
      status: "assigned",
      due_at: null,
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
      simulator_config: { algorithm: "RR", quantum: 2 },
      questions: [
        {
          id: 902,
          key: "aq1",
          kind: "predict",
          body: "과제 문항",
          choices: ["A", "B"],
          context: "advisor",
        },
      ],
    });

    const { wrapper, router } = await mountS13("/experiments/cpu-scheduling", {
      authenticated: true,
    });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();
    expect(experimentsApi.submitQuestionAttempt).toHaveBeenCalledTimes(1);

    // 제출 응답 대기 중에 같은 slug의 과제로 이동
    await router.push("/experiments/cpu-scheduling?assignment=7");
    await flushPromises();

    // 이전 세션의 늦은 제출 응답 도착
    resolveStaleSubmit({
      attempt_id: 1,
      saved: true,
      question_id: 901,
      is_correct: true,
      answer: "FCFS",
      explanation: "해설",
      misconception: null,
      created_at: "2026-12-19T00:00:00Z",
    });
    await flushPromises();

    const completedCalls = vi
      .mocked(experimentsApi.putExperimentProgress)
      .mock.calls.filter(([, payload]) => payload.status === "completed");
    expect(completedCalls).toHaveLength(0);

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    expect(
      (wrapper.find("[data-testid='quiz-choice-0']").element as HTMLButtonElement).disabled,
    ).toBe(false);
    expect(wrapper.find("[data-testid='quiz-mode-notice']").text()).not.toContain("채점이 완료");
  });

  it("이어하기 배너는 안내 문구를 포함하며, 새 실행 첫 자동 저장 성공이나 ④ 완료 뒤 자동으로 접힌다", async () => {
    vi.useFakeTimers();
    const savedState = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "SRTF" }),
      5,
    );
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: savedState,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: savedState,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    // 1) 첫 자동 저장 성공 시 접힘
    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: true });
    await flushPromises();

    const banner = wrapper.find("[data-testid='resume-banner']");
    expect(banner.exists()).toBe(true);
    expect(banner.text()).toContain("이어서 하지 않으면 새 기록으로 바뀌어요");

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    await vi.advanceTimersByTimeAsync(3100);
    await flushPromises();

    expect(wrapper.find("[data-testid='resume-banner']").exists()).toBe(false);

    // 2) 자동 저장 없이 바로 ④ 완료해도 접힘
    const { wrapper: wrapper2 } = await mountS13("/experiments/cpu-scheduling", {
      authenticated: true,
    });
    await flushPromises();
    expect(wrapper2.find("[data-testid='resume-banner']").exists()).toBe(true);
    await wrapper2.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper2.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(wrapper2.find("[data-testid='resume-banner']").exists()).toBe(false);

    vi.useRealTimers();
  });

  it("이어하기 배너에 답하지 않고 ② 실험 단계로 들어가면 기본 설정과 t=0으로 시작한다", async () => {
    const savedState = SIMULATORS.cpu_scheduler.toSimulatorState(
      SIMULATORS.cpu_scheduler.run({ algorithm: "SRTF" }),
      7,
    );
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: savedState,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: savedState,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: true });
    await flushPromises();

    expect(wrapper.find("[data-testid='resume-banner']").exists()).toBe(true);
    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await flushPromises();

    expect(wrapper.find("[data-testid='algo-btn-FCFS']").attributes("aria-pressed")).toBe("true");
    expect(wrapper.find("[data-testid='cpu-tick']").text()).toBe("t = 0");
  });

  it("문항이 0개인 실험에서 ④ → ② → ④로 재진입해도 completed PUT은 1회만 전송된다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "completed",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: true });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    await wrapper.find("[data-testid='step-btn-2']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();

    const completedCalls = vi
      .mocked(experimentsApi.putExperimentProgress)
      .mock.calls.filter(([, payload]) => payload.status === "completed");
    expect(completedCalls).toHaveLength(1);
  });

  it("이전 slug의 늦은 실패 저장 응답은 새 slug 화면에 저장 실패 바를 띄우지 않는다", async () => {
    let rejectSaveA!: (err: unknown) => void;
    vi.mocked(experimentsApi.getExperimentDetail).mockImplementation(async (s) =>
      makeExperiment({ id: s === "exp-a" ? 1 : 2, slug: s, title: s === "exp-a" ? "A" : "B" }),
    );
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "exp-a",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress)
      .mockImplementationOnce(
        () =>
          new Promise((_resolve, reject) => {
            rejectSaveA = reject;
          }),
      )
      .mockResolvedValue({
        experiment_id: 2,
        experiment_slug: "exp-b",
        status: "in_progress",
        best_score: null,
        attempts: 0,
        last_state: null,
        last_visited_at: "2026-12-19T00:00:00Z",
        updated_at: "2026-12-19T00:00:00Z",
      });

    const { wrapper, router } = await mountS13("/experiments/exp-a", { authenticated: true });
    await flushPromises();

    await router.push("/experiments/exp-b");
    await flushPromises();

    rejectSaveA(
      new ApiError({ status: 500, code: "INTERNAL_ERROR", message: "이전 실험 저장 실패" }),
    );
    await flushPromises();

    expect(wrapper.find("[data-testid='progress-save-error']").exists()).toBe(false);
  });

  it("채점 완료 후 자식이 update:answer를 직접 emit해도 저장된 답이 바뀌지 않는다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([
      { id: 410, key: "q_lock", kind: "predict", body: "잠금 방어 문항", choices: ["FCFS", "RR"] },
    ]);
    vi.mocked(experimentsApi.submitQuestionAttempt).mockResolvedValue({
      attempt_id: null,
      saved: false,
      question_id: 410,
      is_correct: false,
      answer: "RR",
      explanation: "RR이 더 짧습니다.",
      misconception: null,
      created_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper } = await mountS13();
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await wrapper.find("[data-testid='quiz-choice-0']").trigger("click");
    await wrapper.find("[data-testid='quiz-next-btn']").trigger("click");
    await flushPromises();

    await wrapper.find("[data-testid='step-btn-3']").trigger("click");
    await flushPromises();

    const quizStep = wrapper.findComponent(ExperimentQuizStep);
    quizStep.vm.$emit("update:answer", 410, { answer: "RR", hintLevel: 0, elapsedMs: 50 });
    await flushPromises();

    expect(wrapper.find("[data-testid='quiz-choice-0']").attributes("aria-checked")).toBe("true");
    expect(wrapper.find("[data-testid='quiz-choice-1']").attributes("aria-checked")).toBe("false");
  });
});

describe("S13 조교 패널·S14/S27 전달 연동", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
  });

  it("로그인 상태에서 이 실험 질문하기를 누르면 현재 simulatorState를 저장하고 /lounge/write로 이동한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "in_progress",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    const { wrapper, router } = await mountS13("/experiments/cpu-scheduling", {
      authenticated: true,
    });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
    await wrapper.find("[data-testid='ask-lounge-btn']").trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.path).toBe("/lounge/write");
    expect(router.currentRoute.value.query.experiment).toBe("cpu-scheduling");

    const handoff = useExperimentHandoffStore();
    const taken = handoff.take();
    expect(taken?.experimentSlug).toBe("cpu-scheduling");
    expect(taken?.simulatorState?.type).toBe("cpu_scheduler");
    expect(taken?.simulatorState?.t).toBe(1);
  });

  it("비로그인 상태에서 이 실험 질문하기를 누르면 이동하지 않고 로그인 안내를 표시한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    const { wrapper, router } = await mountS13("/experiments/cpu-scheduling", {
      authenticated: false,
    });
    await flushPromises();

    await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await wrapper.find("[data-testid='ask-lounge-btn']").trigger("click");
    await flushPromises();

    expect(router.currentRoute.value.path).toBe("/experiments/cpu-scheduling");
    expect(wrapper.find("[data-testid='ask-login-notice']").exists()).toBe(true);
  });

  it("모바일 조교 시트를 열면 포커스를 옮기고, Esc로 닫으면 여는 버튼으로 포커스를 돌려준다", async () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    try {
      const pinia = createPinia();
      setActivePinia(pinia);
      const router = createRouter({
        history: createMemoryHistory(),
        routes: [
          { path: "/experiments/:slug", name: "S13", component: ExperimentView },
          { path: "/labs/:slug", name: "S12", component: { template: "<div />" } },
          { path: "/login", name: "S02", component: { template: "<div />" } },
        ],
      });
      await router.push("/experiments/cpu-scheduling");
      await router.isReady();

      const wrapper = mount(ExperimentView, {
        global: { plugins: [pinia, router] },
        attachTo: document.body,
      });
      await flushPromises();

      const openBtn = wrapper.find("[data-testid='mobile-assistant-open']");
      await openBtn.trigger("click");
      await flushPromises();

      const sheet = wrapper.find("[data-testid='mobile-assistant-sheet']");
      expect(sheet.exists()).toBe(true);
      expect(document.activeElement).toBe(sheet.element);

      // Esc 키로 시트 닫기 → 여는 버튼으로 포커스 복원
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", cancelable: true }));
      await flushPromises();

      expect(wrapper.find("[data-testid='mobile-assistant-sheet']").exists()).toBe(false);
      expect(document.activeElement).toBe(openBtn.element);

      wrapper.unmount();
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it("모바일에서 조교 시트가 닫혀 있으면 tick이 바뀌어도 toSimulatorState를 호출하지 않고, 열면 계산한다", async () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    const toStateSpy = vi.spyOn(SIMULATORS.cpu_scheduler, "toSimulatorState");
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);

    try {
      const { wrapper } = await mountS13("/experiments/cpu-scheduling", { authenticated: false });
      await flushPromises();

      await wrapper.find("[data-testid='intro-next-btn']").trigger("click");
      await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
      await wrapper.find("[data-testid='cpu-step-btn']").trigger("click");
      await flushPromises();

      // 시트가 닫혀 있으므로 assistantSimulatorState를 조회해도 null이고 toSimulatorState 호출 0회
      const vm = wrapper.vm as unknown as { assistantSimulatorState: unknown };
      expect(vm.assistantSimulatorState).toBeNull();
      expect(toStateSpy).toHaveBeenCalledTimes(0);

      // 시트를 열면 그제야 상태를 계산해 표시한다
      await wrapper.find("[data-testid='mobile-assistant-open']").trigger("click");
      await flushPromises();
      expect(toStateSpy).toHaveBeenCalled();
      expect(wrapper.find("[data-testid='assistant-state-summary']").text()).toContain("t=2");
    } finally {
      toStateSpy.mockRestore();
      window.matchMedia = originalMatchMedia;
    }
  });

  it("④ 결과의 다음 실험 추천 보기 링크는 과제 진입 시 ?assignment={id}를 포함하고 일반 진입 시 생략한다", async () => {
    vi.mocked(experimentsApi.getExperimentDetail).mockResolvedValue(makeExperiment());
    vi.mocked(experimentsApi.getExperimentQuestions).mockResolvedValue([]);
    vi.mocked(experimentsApi.getExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "not_started",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: null,
      updated_at: null,
    });
    vi.mocked(experimentsApi.putExperimentProgress).mockResolvedValue({
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      status: "completed",
      best_score: null,
      attempts: 0,
      last_state: null,
      last_visited_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    // 1) 일반 진입 -> ?assignment 없음
    const { wrapper: normalWrapper } = await mountS13("/experiments/cpu-scheduling", {
      authenticated: true,
    });
    await flushPromises();
    await normalWrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await normalWrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(normalWrapper.find("[data-testid='go-s14-btn']").attributes("href")).toBe(
      "/experiments/cpu-scheduling/result",
    );

    // 2) 과제 진입 -> ?assignment=42 포함
    vi.mocked(advisorApi.getAdvisorAssignment).mockResolvedValue({
      id: 42,
      experiment_id: 1,
      experiment_slug: "cpu-scheduling",
      experiment_title: "CPU 스케줄링 실험실",
      building_slug: "os",
      type_key: "cpu_scheduler",
      kind: "misconception_lab",
      misconception_id: "m1",
      misconception: "오개념",
      reason: "복습 과제",
      status: "assigned",
      due_at: null,
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
      simulator_config: { algorithm: "RR", quantum: 2 },
      questions: [],
    });

    const { wrapper: assignWrapper } = await mountS13("/experiments/cpu-scheduling?assignment=42", {
      authenticated: true,
    });
    await flushPromises();
    await assignWrapper.find("[data-testid='intro-next-btn']").trigger("click");
    await assignWrapper.find("[data-testid='operate-next-btn']").trigger("click");
    await flushPromises();
    expect(assignWrapper.find("[data-testid='go-s14-btn']").attributes("href")).toBe(
      "/experiments/cpu-scheduling/result?assignment=42",
    );
  });
});
