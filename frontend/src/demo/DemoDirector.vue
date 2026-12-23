<script setup lang="ts">
import {
  computed,
  defineAsyncComponent,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  watch,
} from "vue";
import { useRouter } from "vue-router";

import { completeAdvisorAssignment, listAdvisorAssignments } from "@/api/advisor";
import ServiceLogo from "@/components/ServiceLogo.vue";
import { useAuthStore } from "@/stores/auth";
import { useDemoStore } from "@/stores/demo";
import { useThemeStore } from "@/stores/theme";
import {
  CAMPUS_ATLASES,
  CAMPUS_MODEL_URL,
  campusNightTextureUrl,
  LAB_ASSETS,
} from "@/three/assets";

import DemoBoard from "./DemoBoard.vue";
import { DEMO_BEATS, type DemoContext, EXPERIMENT_SLUG } from "./scenes";
import { createStage, DemoAborted, type DemoStage } from "./stage";

const DemoEnding = defineAsyncComponent(() => import("./DemoEnding.vue"));

/**
 * 발표 화면. `/?demo`로 열면 실제 서비스 위에 얹혀, 키를 누를 때마다 다음 장면으로 데려간다.
 * 장면 사이에는 사이트를 평소처럼 직접 조작할 수 있다.
 *
 * 다음: → · PageDown · Space  /  이전: ← · PageUp  /  오른쪽 아래 구석: 목록·끝내기
 */
const FADE_MS = 320;
/** 리모컨이 한 번에 두 번 눌려도 장면을 건너뛰지 않게 한다. */
const DOUBLE_PRESS_MS = 350;

const router = useRouter();
const auth = useAuthStore();
const demo = useDemoStore();
const theme = useThemeStore();
const themeBefore = theme.time;

/** -1이면 시작 전 화면 */
const index = ref(-1);
const veiled = ref(false);
const caption = ref<string | null>(null);
/** 장면이 바뀌어도 같은 기술이면 이름표는 그대로 있다. */
const tech = computed(() => DEMO_BEATS[index.value]?.tech ?? null);
const ending = computed(() => DEMO_BEATS[index.value]?.ending ?? null);
const board = computed(() => DEMO_BEATS[index.value]?.board ?? null);
const spot = shallowRef<{ box: DOMRect; text: string } | null>(null);
const press = shallowRef<{ x: number; y: number; key: number } | null>(null);
const loaded = ref(0);
const preparing = ref<"idle" | "working" | "done" | "failed">("idle");

let run: AbortController | null = null;
let lastPress = 0;
let pressKey = 0;
const preload = new AbortController();

const PRELOAD_URLS = [
  CAMPUS_MODEL_URL,
  ...CAMPUS_ATLASES.map(campusNightTextureUrl),
  ...Object.values(LAB_ASSETS.engine_room),
];

const ready = computed(() => auth.isAuthenticated && auth.me?.email_verified === true);
const checks = computed(() => [
  {
    ok: ready.value,
    text: !auth.isAuthenticated
      ? "로그인이 필요해요"
      : ready.value
        ? "로그인됨"
        : "이메일 인증이 필요해요",
  },
  {
    ok: loaded.value === PRELOAD_URLS.length,
    text: `3D 파일 ${loaded.value} / ${PRELOAD_URLS.length}`,
  },
  {
    ok: preparing.value === "done",
    text: preparing.value === "failed" ? "지난 과제를 정리하지 못했어요" : "지난 과제 정리",
  },
]);

async function cut(signal: AbortSignal, change: () => Promise<void>): Promise<void> {
  veiled.value = true;
  try {
    await new Promise((resolve) => setTimeout(resolve, FADE_MS));
    if (signal.aborted) throw new DemoAborted();
    await change();
  } finally {
    // 그사이 다음 장면이 시작됐으면 그 장면이 걷는다.
    if (!signal.aborted) veiled.value = false;
  }
}

/** 밝힌 곳이 움직이거나 화면 크기가 바뀌어도 따라간다. */
async function spotlight(stage: DemoStage, testId: string, text: string): Promise<void> {
  const target = await stage.waitFor(testId);
  const view = target.getBoundingClientRect();
  if (view.top < 0 || view.bottom > window.innerHeight) {
    target.scrollIntoView({ block: "center", behavior: "smooth" });
    await stage.sleep(500);
  }
  const follow = () => {
    if (stage.signal.aborted) return;
    const box = target.getBoundingClientRect();
    const last = spot.value?.box;
    if (!last || last.x !== box.x || last.y !== box.y || last.width !== box.width) {
      spot.value = { box, text };
    }
    requestAnimationFrame(follow);
  };
  follow();
}

async function go(next: number): Promise<void> {
  const beat = DEMO_BEATS[next];
  if (!beat) return;
  run?.abort();
  run = new AbortController();
  const { signal } = run;
  index.value = next;
  caption.value = null;
  spot.value = null;
  veiled.value = false;
  const stage = createStage(signal, (x, y) => {
    press.value = { x, y, key: (pressKey += 1) };
  });
  const context: DemoContext = {
    ...stage,
    router,
    demo,
    theme,
    caption: (value) => {
      if (!signal.aborted) caption.value = value;
    },
    spotlight: (testId, text) => spotlight(stage, testId, text),
    cut: (change) => cut(signal, change),
  };
  try {
    await beat.run(context);
  } catch (error: unknown) {
    // 한 동작이 어긋나도 화면은 그대로 쓸 수 있다. 손으로 이어 가거나 다음 장면으로 넘긴다.
    if (!(error instanceof DemoAborted)) console.warn(`[demo] ${beat.scene}`, error);
  }
}

function standby(): void {
  run?.abort();
  run = null;
  index.value = -1;
  caption.value = null;
  spot.value = null;
  veiled.value = false;
}

function exit(): void {
  standby();
  theme.time = themeBefore;
  demo.exit();
}

/** 글을 쓰는 중이면 글자 키는 글로 둔다. 빈 칸이면 넘김으로 본다. */
function isTyping(target: EventTarget | null): boolean {
  return (
    (target instanceof HTMLTextAreaElement ||
      (target instanceof HTMLInputElement && target.type !== "range")) &&
    target.value !== ""
  );
}

function handleKeydown(event: KeyboardEvent): void {
  if (event.metaKey || event.ctrlKey || event.altKey || event.isComposing) return;
  const step = { ArrowRight: 1, PageDown: 1, " ": 1, ArrowLeft: -1, PageUp: -1 }[event.key];
  if (!step || (isTyping(event.target) && !event.key.startsWith("Page"))) return;
  event.preventDefault();
  event.stopPropagation();
  if (event.repeat || event.timeStamp - lastPress < DOUBLE_PRESS_MS) return;
  lastPress = event.timeStamp;
  if (!signingIn.value && index.value + step >= 0) void go(index.value + step);
}

/** 화살표 키가 방금 만진 슬라이더나 버튼에 먹히지 않게 손을 떼면 초점을 푼다. */
function handlePointerup(): void {
  setTimeout(() => {
    const active = document.activeElement;
    if (active instanceof HTMLButtonElement || active?.matches("input[type=range]")) {
      (active as HTMLElement).blur();
    }
  });
}

/** 로그인 화면을 쓸 수 있게 시작 전 화면을 잠깐 치운다. */
const signingIn = ref(false);
watch(
  () => auth.isAuthenticated,
  (signedIn) => {
    if (!signedIn || !signingIn.value) return;
    signingIn.value = false;
    void clearOldAssignments();
  },
);

async function preloadFiles(): Promise<void> {
  void Promise.allSettled([
    import("@/views/S01-landing/intro/createIntroScene"),
    import("@/three/createCampusScene"),
    import("@/views/S10-campus-map/CampusMapView.vue"),
    import("@/views/S12-lab/LabView.vue"),
    import("@/views/S13-experiment/ExperimentView.vue"),
    import("@/simulators/cpu_scheduler/ui/CpuStage3D.vue"),
    import("@/views/T3-assignments/AssignmentsView.vue"),
    import("@/views/S14-experiment-result/ExperimentResultView.vue"),
    import("@/views/S22-lounge/LoungeListView.vue"),
    import("@/views/S26-lounge-post/PostDetailView.vue"),
    import("@/views/S23-conference/ConferenceGalleryView.vue"),
    import("./DemoEnding.vue"),
    import("./createTechStage"),
  ]);
  for (const url of PRELOAD_URLS) {
    try {
      const response = await fetch(url, { signal: preload.signal });
      await response.arrayBuffer();
      if (response.ok) loaded.value += 1;
    } catch {
      if (preload.signal.aborted) return;
    }
  }
}

/** 같은 과제가 진행 중이면 새 과제가 오지 않는다. 지난 연습에서 받은 과제를 완료로 바꿔 둔다. */
async function clearOldAssignments(): Promise<void> {
  await auth.ready;
  if (!ready.value) return;
  preparing.value = "working";
  try {
    const { assignments } = await listAdvisorAssignments({ status: "assigned", limit: 50 });
    const old = assignments.filter((item) => item.experiment_slug === EXPERIMENT_SLUG);
    await Promise.all(old.map((item) => completeAdvisorAssignment(item.id)));
    preparing.value = "done";
  } catch {
    preparing.value = "failed";
  }
}

onMounted(() => {
  document.documentElement.dataset.demo = "on";
  window.addEventListener("keydown", handleKeydown, true);
  window.addEventListener("pointerup", handlePointerup);
  void preloadFiles();
  void clearOldAssignments();
});

onBeforeUnmount(() => {
  run?.abort();
  preload.abort();
  delete document.documentElement.dataset.demo;
  window.removeEventListener("keydown", handleKeydown, true);
  window.removeEventListener("pointerup", handlePointerup);
});
</script>

<template>
  <Teleport to="body">
    <div class="demo" data-testid="demo-director">
      <Transition name="demo-fade">
        <DemoEnding v-if="ending" :thanks="ending === 'thanks'" />
      </Transition>

      <Transition name="demo-fade">
        <DemoBoard v-if="board" :key="board" :kind="board" />
      </Transition>

      <Transition name="demo-fade">
        <div
          v-if="spot"
          class="demo-spot"
          data-testid="demo-spot"
          :style="{
            left: `${spot.box.x}px`,
            top: `${spot.box.y}px`,
            width: `${spot.box.width}px`,
            height: `${spot.box.height}px`,
          }"
        >
          <p class="demo-spot__text">{{ spot.text }}</p>
        </div>
      </Transition>

      <div class="demo-caption">
        <Transition name="demo-rise" mode="out-in">
          <p v-if="caption" :key="caption" class="demo-caption__text" data-testid="demo-caption">
            {{ caption }}
          </p>
        </Transition>
        <Transition name="demo-rise" mode="out-in">
          <ul v-if="tech" :key="tech.join()" class="demo-caption__tech" data-testid="demo-tech">
            <li v-for="name in tech" :key="name">{{ name }}</li>
          </ul>
        </Transition>
      </div>

      <span
        v-if="press"
        :key="press.key"
        class="demo-press"
        :style="{ left: `${press.x}px`, top: `${press.y}px` }"
      />
      <div
        class="demo-veil"
        :class="{ 'demo-veil--on': veiled, 'demo-veil--night': index === 0 }"
      />

      <Transition name="demo-fade">
        <section v-if="index < 0 && !signingIn" class="demo-standby" data-testid="demo-standby">
          <ServiceLogo class="demo-standby__logo" />
          <button type="button" class="demo-standby__start" data-testid="demo-start" @click="go(0)">
            시작 <kbd>→</kbd>
          </button>
          <ul class="demo-standby__checks">
            <li v-for="check in checks" :key="check.text" :class="{ 'is-ok': check.ok }">
              {{ check.text }}
            </li>
          </ul>
          <RouterLink
            v-if="auth.initialized && !auth.isAuthenticated"
            :to="{ path: '/login', query: { redirect: '/' } }"
            class="demo-standby__login"
            @click="signingIn = true"
          >
            로그인하러 가기
          </RouterLink>
          <ol class="demo-standby__list">
            <li v-for="(beat, i) in DEMO_BEATS" :key="beat.scene">
              <button type="button" @click="go(i)">{{ i + 1 }}. {{ beat.scene }}</button>
            </li>
          </ol>
        </section>
      </Transition>

      <nav class="demo-corner" aria-label="발표 조작">
        <button type="button" @click="standby">목록</button>
        <button type="button" data-testid="demo-exit" @click="exit">발표 끝내기</button>
      </nav>
    </div>
  </Teleport>
</template>

<style>
/* 발표 중에는 이야기와 상관없는 줄과 버튼을 걷어 낸다. */
[data-demo] :is(.campus-header, .campus-banner-bar, .campus-map-viewport, .campus-terminal-fab),
[data-demo] :is([data-testid="campus-start-guide"], .campus-pin-anchor, .intro__skip),
[data-demo] :is([data-testid="s01-actions"], [data-testid="lab-quality-badge"]),
[data-demo] [data-testid="view-s01"] .page-body:not(.s01-hero__inner) {
  display: none !important;
}

/* 뒷자리에서도 답변이 읽히게 한다. 낮은 화면에서는 키우면 답변 칸이 오히려 좁아진다. */
@media (min-height: 800px) {
  [data-demo] .assistant-drawer {
    zoom: 1.25;
  }

  /* 커진 만큼 화면 높이로 나눠야 아래로 넘치지 않는다. 11rem은 위쪽 두 줄과 여백이다. */
  [data-demo] .assistant-drawer .assistant-panel {
    max-height: calc((100dvh - 11rem) / 1.25) !important;
  }
}

/* 주고받은 말이 한눈에 보이게 대화 칸을 넓힌다. */
[data-demo] .assistant-drawer .ta-chat > div:has([data-testid="ta-new-conversation"]) {
  display: none !important;
}

/* 기술 이름표가 놓이는 자리 */
[data-demo] .step-operate__footer [data-testid="ask-lounge-btn"] {
  visibility: hidden;
}

html[data-demo] {
  scrollbar-width: none;
}

[data-demo] .s01-hero {
  min-height: 100dvh !important;
}

[data-demo] main:has(.s01-hero) > header {
  display: none !important;
}
</style>

<style scoped>
.demo {
  position: fixed;
  inset: 0;
  z-index: 2100;
  pointer-events: none;
}

.demo-caption {
  position: absolute;
  bottom: 1.25rem;
  left: 1.5rem;
  display: grid;
  gap: 0.75rem;
  justify-items: start;
}

.demo-caption__text {
  padding: 0.75rem 1.5rem;
  margin: 0;
  color: white;
  font-size: 2.25rem;
  font-weight: 800;
  background-color: color-mix(in srgb, var(--intro-night) 78%, transparent);
  border-radius: 1.25rem;
}

.demo-caption__tech {
  display: flex;
  gap: 0.5rem;
  padding: 0;
  margin: 0;
  list-style: none;
}

.demo-caption__tech li {
  padding: 0.375rem 1rem;
  color: white;
  font-size: 1.125rem;
  font-weight: 700;
  background-color: color-mix(in srgb, var(--intro-night) 78%, transparent);
  border-radius: 999px;
}

.demo-spot {
  position: absolute;
  border-radius: 1.5rem;
  box-shadow: 0 0 0 200vmax color-mix(in srgb, var(--intro-night) 62%, transparent);
}

.demo-spot::before {
  position: absolute;
  inset: -0.5rem;
  content: "";
  border: 0.3rem solid var(--logo-orange);
  border-radius: 1.9rem;
  animation: demo-spot 1.3s ease-in-out infinite;
}

@keyframes demo-spot {
  50% {
    opacity: 0.55;
    transform: scale(1.035);
  }
}

.demo-spot__text {
  position: absolute;
  bottom: calc(100% + 1.75rem);
  left: 50%;
  padding: 0.75rem 1.5rem;
  margin: 0;
  color: var(--intro-night);
  font-size: 1.75rem;
  font-weight: 800;
  white-space: nowrap;
  background-color: white;
  border-radius: 1.25rem;
  transform: translateX(-50%);
  animation: demo-spot-text 1.3s ease-in-out infinite;
}

.demo-spot__text::after {
  position: absolute;
  top: 100%;
  left: 50%;
  margin-left: -0.75rem;
  content: "";
  border: 0.75rem solid transparent;
  border-top-color: white;
}

@keyframes demo-spot-text {
  50% {
    transform: translate(-50%, 0.4rem);
  }
}

.demo-press {
  position: absolute;
  width: 3.5rem;
  height: 3.5rem;
  margin: -1.75rem;
  background-color: color-mix(in srgb, var(--logo-orange) 45%, transparent);
  border-radius: 50%;
  animation: demo-press 620ms ease-out both;
}

@keyframes demo-press {
  from {
    transform: scale(0.2);
  }

  to {
    opacity: 0;
    transform: scale(1.3);
  }
}

.demo-veil {
  position: absolute;
  inset: 0;
  background-color: var(--color-base);
  opacity: 0;
  transition: opacity 320ms ease;
}

/* 인트로는 밤에서 시작한다. */
.demo-veil--night {
  background-color: var(--intro-night);
}

.demo-veil--on {
  opacity: 1;
}

.demo-standby {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  gap: 2rem;
  align-items: center;
  justify-content: center;
  color: white;
  pointer-events: auto;
  background-color: var(--intro-night);
}

.demo-standby__logo {
  --logo-word: white;

  font-size: 5rem;
}

.demo-standby button {
  color: inherit;
  background: none;
  border: 0;
}

.demo-standby .demo-standby__start {
  padding: 0.75rem 2rem;
  font-size: 1.25rem;
  font-weight: 700;
  background-color: color-mix(in srgb, white 16%, transparent);
  border-radius: 999px;
}

.demo-standby__checks,
.demo-standby__list {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1.25rem;
  justify-content: center;
  max-width: 60rem;
  padding: 0;
  margin: 0;
  list-style: none;
  opacity: 0.65;
}

.demo-standby__checks li::before {
  margin-right: 0.375rem;
  content: "·";
}

.demo-standby__checks .is-ok::before {
  content: "✓";
}

.demo-standby__login {
  color: white;
}

.demo-corner {
  position: absolute;
  right: 0;
  bottom: 0;
  display: flex;
  gap: 0.25rem;
  padding: 0.5rem;
  pointer-events: auto;
  opacity: 0;
}

.demo-corner:hover,
.demo-corner:focus-within {
  opacity: 1;
}

.demo-corner button {
  padding: 0.25rem 0.75rem;
  color: white;
  font-size: 0.875rem;
  background-color: var(--intro-night);
  border: 0;
  border-radius: 999px;
}

.demo-fade-enter-active,
.demo-fade-leave-active {
  transition: opacity 450ms ease;
}

.demo-fade-enter-from,
.demo-fade-leave-to {
  opacity: 0;
}

.demo-rise-enter-active {
  transition:
    opacity 400ms ease,
    transform 400ms ease;
}

.demo-rise-leave-active {
  transition: opacity 200ms ease;
}

.demo-rise-enter-from {
  opacity: 0;
  transform: translateY(0.75rem);
}

.demo-rise-leave-to {
  opacity: 0;
}
</style>
