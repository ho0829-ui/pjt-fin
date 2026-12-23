import type { Router } from "vue-router";

import type { useDemoStore } from "@/stores/demo";
import type { useThemeStore } from "@/stores/theme";

import type { DemoBoardKind } from "./DemoBoard.vue";
import { find, type DemoStage } from "./stage";

export interface DemoContext extends DemoStage {
  router: Router;
  demo: ReturnType<typeof useDemoStore>;
  theme: ReturnType<typeof useThemeStore>;
  /** 화면 왼쪽 아래의 큰 글 */
  caption(value: string | null): void;
  /** 게임 튜토리얼처럼 누를 곳만 밝히고 나머지를 어둡게 한다. 다음 장면으로 넘기면 걷힌다. */
  spotlight(testId: string, text: string): Promise<void>;
  /** 화면을 바탕색으로 덮고 그 사이에 바꾼다. */
  cut(change: () => Promise<void>): Promise<void>;
}

/** 키를 한 번 누를 때마다 하나씩 넘어간다. 어느 것이든 앞 장면 없이 혼자 시작할 수 있다. */
export interface DemoBeat {
  scene: string;
  /** 이 장면에 쓴 기술이나 과목. 작게 보인다. */
  tech?: readonly string[];
  /** 화면만으로는 보이지 않는 이야기를 지금 화면 위에 펼친다. */
  board?: DemoBoardKind;
  /** 끝 장면. 기술 로고가 쌓이고, 다음에 인사가 나온다. */
  ending?: "stack" | "thanks";
  run(ctx: DemoContext): Promise<void>;
}

const LAB = "/labs/os";
const EXPERIMENT = "/experiments/cpu-scheduling";
export const EXPERIMENT_SLUG = "cpu-scheduling";
/** 학생이 할 말. 한 번에 한 단계씩, 스스로 까닭에 닿는다. */
const STUDENT_LINES = [
  "SJF가 더 짧을 줄 알았는데, 왜 RR의 평균 대기 시간이 더 짧게 나왔어요?",
  "보니까 SJF에서는 P1이 끝날 때까지 나머지가 계속 서 있었어요.",
  "아, SJF는 한번 시작하면 안 뺏으니까, 먼저 온 긴 작업을 다 같이 기다린 거네요!",
] as const;
const CAMPUS_TECH = ["Blender + Python", "Three.js"];
const LAB_TECH = ["Vue 3", "Three.js"];
const TA_TECH = ["RAG", "PostgreSQL + pgvector", "FastAPI"];
const ADVISOR_TECH = ["Celery", "Redis"];
const TERMINAL = "/campus/terminal/assignments";
/** 방이 다 채워지는 단계 */
const FULL_ROOM = 8;
const LOUNGE_SEARCH = "퀀텀";
const LOUNGE_POST = "RR 퀀텀은 어떻게";
const LOUNGE_POST_ID = 9007;
const LABS = [
  { slot: "lab-1", name: "운영체제" },
  { slot: "lab-2", name: "네트워크" },
  { slot: "lab-3", name: "데이터베이스" },
  { slot: "lab-4", name: "자료구조" },
] as const;

/** 캠퍼스를 카메라만 움직이는 풍경으로 연다. 이미 풍경이면 끊지 않고 이어서 움직인다. */
async function openCampus(ctx: DemoContext): Promise<void> {
  const { router, demo, theme } = ctx;
  const overview = { slot: null, ms: 3000 };
  if (router.currentRoute.value.path === "/campus" && demo.campusShot) {
    demo.campusShot = overview;
    return;
  }
  await ctx.cut(async () => {
    theme.time = "day";
    demo.campusShot = overview;
    await router.push("/campus");
    await ctx.waitFor("campus-canvas");
    // 3D가 준비되면 그 위로 드러난다. 못 열어도 그림으로 이어 간다.
    const deadline = performance.now() + 6000;
    while (find("campus-scene")?.dataset.mode !== "3d" && performance.now() < deadline) {
      await ctx.sleep(100);
    }
  });
}

function pressed(testId: string): boolean {
  return find(testId)?.getAttribute("aria-pressed") === "true";
}

/** 실험 주소를 열고 설명을 넘겨 실험 단계의 무대까지 간다. */
async function enterStage(ctx: DemoContext, path: string, stageId: string): Promise<void> {
  ctx.theme.time = "day";
  // 같은 실험의 다른 단계에 있으면 처음부터 다시 연다.
  if (ctx.router.currentRoute.value.path === path) await ctx.router.push("/campus");
  await ctx.router.push(path);
  await ctx.waitFor("experiment-step-bar");
  find("resume-restart-btn")?.click();
  while (!find(stageId)) {
    find("intro-next-btn")?.click();
    await ctx.sleep(120);
  }
  await ctx.sleep(1200);
}

/** CPU 실험의 실험 단계를 연다. 이미 열려 있으면 그대로 둔다. */
async function openExperiment(ctx: DemoContext, prepare?: () => Promise<void>): Promise<void> {
  if (ctx.router.currentRoute.value.path === EXPERIMENT && find("cpu-stage")) {
    await prepare?.();
    return;
  }
  await ctx.cut(async () => {
    ctx.demo.campusShot = null;
    await enterStage(ctx, EXPERIMENT, "cpu-stage");
    await prepare?.();
  });
}

/** RR과 SJF의 대결을 끝까지 돌린 상태로 만든다. */
async function finishDuel(ctx: DemoContext): Promise<void> {
  if (find("cpu-duel-result") && pressed("duel-btn-SJF")) return;
  if (!pressed("algo-btn-RR")) (await ctx.waitFor("algo-btn-RR")).click();
  await ctx.sleep(50);
  if (!pressed("duel-btn-SJF")) (await ctx.waitFor("duel-btn-SJF")).click();
  await ctx.sleep(50);
  (await ctx.waitFor("cpu-finish-btn")).click();
  await ctx.waitFor("cpu-duel-result");
}

async function closeAssistant(ctx: DemoContext): Promise<void> {
  if (!find("assistant-panel")) return;
  (await ctx.waitFor("assistant-close")).click();
  await ctx.sleep(200);
}

async function openAssistant(ctx: DemoContext): Promise<void> {
  if (!find("assistant-panel")) await ctx.click("desktop-assistant-toggle");
  await ctx.waitFor("ta-input");
}

/** 조교의 답이 끝난 횟수. 답하는 중에는 보내기 대신 멈추기가 보인다. */
function answered(): number {
  if (find("ta-stop")) return 0;
  return document.querySelectorAll("[data-testid=ta-message-assistant]").length;
}

async function chooseHint(ctx: DemoContext, level: number): Promise<void> {
  (await ctx.waitFor(`hint-level-${level}`)).click();
  await ctx.sleep(300);
  if (find("hint-level-confirm-yes")) await ctx.click("hint-level-confirm-yes");
}

/** 학생의 n번째 말을 친다. 앞의 대화가 없으면 처음부터 이어 온다. */
async function talk(ctx: DemoContext, turn: number, send: boolean): Promise<void> {
  if (!find("ta-input")) {
    await openExperiment(ctx);
    await finishDuel(ctx);
    await openAssistant(ctx);
  }
  if (turn === 0) {
    const typed = (find("ta-input") as HTMLTextAreaElement | null)?.value === STUDENT_LINES[0];
    if (!typed || !send) {
      // 발표 중에는 이 버튼이 숨어 있어 find로는 찾지 못한다.
      const fresh = document.querySelector<HTMLButtonElement>("[data-testid=ta-new-conversation]");
      if (fresh && !fresh.disabled) fresh.click();
      await chooseHint(ctx, 1);
      await ctx.type("ta-input", STUDENT_LINES[0]);
    }
  } else {
    if (document.querySelectorAll("[data-testid=ta-message-user]").length < turn) {
      await talk(ctx, turn - 1, true);
    }
    await ctx.until(() => answered() >= turn);
    await chooseHint(ctx, turn + 1);
    await ctx.type("ta-input", STUDENT_LINES[turn]!);
    await ctx.sleep(400);
  }
  if (send) await ctx.click("ta-send");
}

/** 문제를 읽을 틈을 두고 답을 고른다. */
async function pickAnswer(ctx: DemoContext, text: string, pause: number): Promise<void> {
  await ctx.waitFor("quiz-body");
  await ctx.sleep(pause);
  const choice = [...document.querySelectorAll<HTMLElement>("[role=radio]")].find((el) =>
    el.textContent?.trim().endsWith(text),
  );
  if (!choice) throw new Error(`선택지 "${text}"가 없습니다.`);
  await ctx.click(choice);
  await ctx.sleep(Math.max(300, pause * 0.7));
}

/** 세 문제를 풀고 채점 버튼 앞에서 멈춘다. 2번은 일부러 틀린다. */
async function solveQuiz(ctx: DemoContext, pause: number): Promise<void> {
  if (find("quiz-body")) {
    // 푸는 도중에 넘겼으면 그 자리에서 첫 문제부터 다시 고른다.
    await closeAssistant(ctx);
    find("quiz-nav-0")?.click();
  } else {
    await openExperiment(ctx);
    await finishDuel(ctx);
    await closeAssistant(ctx);
    await ctx.click("operate-next-btn");
  }
  await pickAnswer(ctx, "RR", pause);
  await ctx.click("quiz-next-q");
  await pickAnswer(ctx, "퀀텀 1", pause);
  await ctx.click("quiz-next-q");
  await pickAnswer(ctx, "X (아니다)", pause);
}

function isPlaying(testId: string): boolean {
  return find(testId)?.textContent?.includes("일시정지") ?? false;
}

const doneCount = (algorithm: string) => Number(find(`cpu-done-${algorithm}`)?.dataset.done ?? 0);

async function press(ctx: DemoContext, testId: string): Promise<void> {
  if (!pressed(testId)) (await ctx.waitFor(testId)).click();
  await ctx.sleep(50);
}

/** RR과 SJF를 나란히 세우고 출발하기 전에 멈춰 둔다. */
async function lineUpDuel(ctx: DemoContext): Promise<void> {
  await press(ctx, "speed-btn-0.5x");
  await press(ctx, "algo-btn-RR");
  await press(ctx, "duel-btn-SJF");
  (await ctx.waitFor("cpu-reset-btn")).click();
}

async function openLab(ctx: DemoContext): Promise<void> {
  if (ctx.router.currentRoute.value.path === LAB) return;
  await ctx.cut(async () => {
    ctx.theme.time = "day";
    ctx.demo.campusShot = null;
    await ctx.router.push(LAB);
    await ctx.waitFor("s12-building-name");
    await ctx.sleep(1200);
  });
}

/** 다른 화면으로 옮겨, 자료가 다 뜬 뒤에 드러낸다. */
async function visit(ctx: DemoContext, path: string, testId: string): Promise<void> {
  await ctx.cut(async () => {
    ctx.theme.time = "day";
    ctx.demo.campusShot = null;
    await ctx.router.push(path);
    await ctx.waitFor(testId);
    await ctx.sleep(300);
  });
}

/** 채점 결과가 스쳐 지나가지 않게, 화면을 덮은 사이에 제출하고 과제함으로 간다. */
async function submitQuiz(ctx: DemoContext): Promise<void> {
  if (ctx.router.currentRoute.value.path !== EXPERIMENT || find("go-s14-btn")) return;
  const submit = await ctx.waitFor("quiz-next-btn");
  submit.click();
  await ctx.waitFor("go-s14-btn");
}

/** 설명 보드는 밝은 화면에서 읽는다. */
async function daylight({ theme }: DemoContext): Promise<void> {
  theme.time = "day";
}

/** 끝 장면이 화면을 덮은 뒤, 뒤에서 돌던 실험을 닫는다. */
async function leaveScreen(ctx: DemoContext): Promise<void> {
  ctx.theme.time = "day";
  await ctx.sleep(700);
  ctx.demo.campusShot = null;
  if (ctx.router.currentRoute.value.path !== "/library") await ctx.router.push("/library");
}

export const DEMO_BEATS: readonly DemoBeat[] = [
  {
    scene: "인트로",
    async run(ctx) {
      ctx.demo.campusShot = null;
      await ctx.cut(async () => {
        ctx.theme.time = "day";
        await ctx.router.push("/");
        await ctx.waitFor("view-s01");
        // 되돌아와서 다시 틀 때는 돌던 인트로를 먼저 닫는다.
        document.querySelector<HTMLElement>("[data-testid=s01-intro-skip]")?.click();
        while (find("s01-intro")) await ctx.sleep(100);
        // 발표 중에는 이 버튼이 숨어 있어 find로는 찾지 못한다.
        document.querySelector<HTMLElement>("[data-testid=s01-intro-replay]")?.click();
        await ctx.waitFor("s01-intro");
      });
    },
  },
  {
    scene: "왜 만들었나",
    async run(ctx) {
      await openCampus(ctx);
      ctx.caption("CS 공부, 어떻게 하고 계세요?");
    },
  },
  {
    scene: "캠퍼스",
    tech: CAMPUS_TECH,
    async run(ctx) {
      await openCampus(ctx);
      for (const { slot, name } of LABS) {
        ctx.demo.campusShot = { slot, ms: 1800 };
        ctx.caption(name);
        await ctx.sleep(3400);
      }
      ctx.demo.campusShot = { slot: null, ms: 2600 };
      ctx.caption(null);
    },
  },
  {
    // 한 번에 다 채워지는 모습을 보여 주는 것이고, 발표 계정의 기록은 바꾸지 않는다.
    scene: "연구실",
    tech: CAMPUS_TECH,
    async run(ctx) {
      if (ctx.demo.campusShot) {
        ctx.demo.campusShot = { slot: "lab-1", ms: 1300 };
        await ctx.sleep(1100);
      }
      await ctx.cut(async () => {
        ctx.demo.campusShot = null;
        // 이미 이 방에 있으면 빈 방으로 다시 연다.
        ctx.theme.time = "day";
        if (ctx.router.currentRoute.value.path === LAB) await ctx.router.push("/library");
        ctx.demo.roomStage = 0;
        await ctx.router.push(LAB);
        await ctx.waitFor("s12-building-name");
        await ctx.sleep(1200);
      });
      await ctx.sleep(1200);
      ctx.demo.roomStage = FULL_ROOM;
    },
  },
  {
    scene: "실험 고르기",
    tech: CAMPUS_TECH,
    async run(ctx) {
      if (ctx.demo.roomStage !== null) ctx.demo.roomStage = FULL_ROOM;
      await openLab(ctx);
      await ctx.spotlight(`lab-side-item-${EXPERIMENT_SLUG}`, "CPU 스케줄링을 눌러 보세요");
    },
  },
  {
    scene: "실험 준비",
    tech: LAB_TECH,
    async run(ctx) {
      if (find(`lab-side-item-${EXPERIMENT_SLUG}`)) {
        await ctx.click(`lab-side-item-${EXPERIMENT_SLUG}`);
        await ctx.sleep(700);
      }
      await openExperiment(ctx, () => lineUpDuel(ctx));
      await closeAssistant(ctx);
      ctx.caption("SJF와 RR, 누가 덜 기다릴까요?");
    },
  },
  {
    // 둘은 할 일의 양이 같아 끝나는 때도 같다. 차이가 가장 잘 보이는, RR이 짧은 작업을 다 끝낸 순간에 멈춘다.
    scene: "실험 대결",
    tech: LAB_TECH,
    async run(ctx) {
      await openExperiment(ctx, () => lineUpDuel(ctx));
      await ctx.click("cpu-play-btn");
      await ctx.waitFor("cpu-done-RR");
      await ctx.until(() => doneCount("RR") >= 3);
      if (isPlaying("cpu-play-btn")) find("cpu-play-btn")?.click();
    },
  },
  {
    // 볼 것은 이미 봤으니 나머지는 빠르게 끝낸다.
    scene: "대결 결과",
    tech: LAB_TECH,
    async run(ctx) {
      await openExperiment(ctx, async () => {
        if (!pressed("duel-btn-SJF")) await lineUpDuel(ctx);
      });
      await press(ctx, "speed-btn-2x");
      if (!find("cpu-duel-result") && !isPlaying("cpu-play-btn")) await ctx.click("cpu-play-btn");
    },
  },
  {
    scene: "조교에게 질문",
    tech: TA_TECH,
    run: (ctx) => talk(ctx, 0, false),
  },
  {
    scene: "조교: 되묻기",
    tech: TA_TECH,
    run: (ctx) => talk(ctx, 0, true),
  },
  {
    scene: "조교: 힌트",
    tech: TA_TECH,
    run: (ctx) => talk(ctx, 1, true),
  },
  {
    scene: "조교: 정답",
    tech: TA_TECH,
    run: (ctx) => talk(ctx, 2, true),
  },
  {
    scene: "AI 데이터",
    board: "data",
    tech: TA_TECH,
    run: daylight,
  },
  {
    scene: "프롬프트",
    board: "prompt",
    tech: TA_TECH,
    run: daylight,
  },
  {
    scene: "문제 풀기",
    run: (ctx) => solveQuiz(ctx, 1600),
  },
  {
    scene: "단말기 과제",
    tech: ADVISOR_TECH,
    async run(ctx) {
      const { router } = ctx;
      if (router.currentRoute.value.path === EXPERIMENT && !find("go-s14-btn")) {
        // 푸는 도중에 넘겼으면 마저 풀고 낸다.
        const ready = find("quiz-next-btn") as HTMLButtonElement | null;
        if (!ready || ready.disabled) await solveQuiz(ctx, 0);
      }
      await ctx.cut(async () => {
        ctx.theme.time = "day";
        ctx.demo.campusShot = null;
        await submitQuiz(ctx);
        await router.push(TERMINAL);
        await ctx.waitFor("view-t3");
      });
    },
  },
  {
    scene: "과제 Agent",
    board: "agent",
    tech: ADVISOR_TECH,
    run: daylight,
  },
  {
    scene: "추천",
    tech: ["학습 기록 · 오답 · 관심사"],
    async run(ctx) {
      await ctx.cut(async () => {
        ctx.theme.time = "day";
        ctx.demo.campusShot = null;
        await ctx.router.push(`${EXPERIMENT}/result`);
        const list = await ctx.waitFor("recommendation-list");
        await ctx.waitFor("rec-grid");
        await ctx.sleep(300);
        list.scrollIntoView({ block: "center" });
      });
      await ctx.sleep(900);
      await ctx.spotlight("rec-grid", "왜 추천하는지도 알려 줘요");
    },
  },
  {
    scene: "라운지",
    async run(ctx) {
      await visit(ctx, "/lounge", "s22-list");
      await ctx.sleep(1200);
      await ctx.type("s22-search-input", LOUNGE_SEARCH);
      await ctx.sleep(300);
      await ctx.click("s22-search-submit");
      let post: HTMLElement | undefined;
      await ctx.until(() => {
        const links = document.querySelectorAll<HTMLElement>("[data-testid=s22-post-link]");
        post = [...links].find((link) => link.textContent?.includes(LOUNGE_POST));
        return post !== undefined && links.length < 5;
      });
      await ctx.sleep(1200);
      await ctx.click(post!);
      const shared = await ctx.waitFor("shared-cpu");
      await ctx.sleep(500);
      shared.scrollIntoView({ block: "center", behavior: "smooth" });
    },
  },
  {
    scene: "글 속 실험",
    async run(ctx) {
      if (!find("shared-cpu")) await visit(ctx, `/lounge/posts/${LOUNGE_POST_ID}`, "shared-cpu");
      (await ctx.waitFor("shared-cpu")).scrollIntoView({ block: "center" });
      await ctx.sleep(400);
      const quantum = (await ctx.waitFor("shared-quantum")) as HTMLInputElement;
      for (const value of [2, 3]) {
        quantum.value = String(value);
        quantum.dispatchEvent(new Event("input", { bubbles: true }));
        await ctx.sleep(350);
      }
    },
  },
  {
    scene: "학회장",
    run: (ctx) => visit(ctx, "/conference", "s23-grid"),
  },
  {
    scene: "협업",
    board: "team",
    run: daylight,
  },
  {
    scene: "대표 기술",
    ending: "stack",
    run: leaveScreen,
  },
  {
    scene: "감사합니다",
    ending: "thanks",
    run: leaveScreen,
  },
];
