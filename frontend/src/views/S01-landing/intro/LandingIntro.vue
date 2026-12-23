<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";

import { SERVICE_NAME } from "@/brand";
import { useThemeStore } from "@/stores/theme";

import type { IntroSceneHandle } from "./createIntroScene";
import { type IntroOutcome, introQuality } from "./introGate";
import { createIntroMusic, type IntroMusic } from "./introMusic";
import { INTRO } from "./timeline";

/**
 * 첫 화면을 덮는 인트로. 끝나거나, 건너뛰거나, 장면을 못 불러오면 `done`으로 첫 화면을 내준다.
 * 배포 화면이 인트로 때문에 막히지 않게 불러오는 시간에 상한을 둔다.
 */
const props = defineProps<{
  /** 버튼으로 직접 튼 것. 더 오래 기다리고, 느려도 멈추지 않는다. */
  requested?: boolean;
}>();
const emit = defineEmits<{ done: [outcome: IntroOutcome] }>();

/** 처음 여는 브라우저는 3D 파일을 10MB쯤 받는다. 보통 5~7초 걸리고, 기다리는 동안에도 건너뛸 수 있다. */
const LOAD_TIMEOUT_MS = props.requested ? 40_000 : 12_000;
const FADE_MS = 700;
const SMOOTH_FRAME_S = 0.024;
const MIN_RATIO = 0.75;
/** 한 프레임이 오래 걸려도 장면이 건너뛰지 않게 한다. */
const MAX_FRAME_S = 1 / 20;
/** 음악이 있을 때는 장면이 조금 건너뛰더라도 박자를 지킨다. 처음 그리는 동안만 기다려 준다. */
const MUSIC_FRAME_S = 1 / 4;
const WARM_UP_S = 0.3;
/** 느린 컴퓨터에서는 장면이 늘어지므로 여기까지만 튼다. */
const PLAY_LIMIT_MS = (INTRO.end + 6) * 1000;
/** 초당 10장이 안 되는 상태가 이만큼 이어지면 바로 첫 화면을 내준다. */
const SLOW_FRAME_MS = 100;
const SLOW_FRAME_LIMIT = 15;

const theme = useThemeStore();
const canvasRef = ref<HTMLCanvasElement | null>(null);
const skipRef = ref<HTMLButtonElement | null>(null);
const playing = ref(false);
const leaving = ref(false);

let scene: IntroSceneHandle | null = null;
let music: IntroMusic | null = null;
let resizeObserver: ResizeObserver | null = null;
let rafId = 0;
let loadTimer: ReturnType<typeof setTimeout> | undefined;
let fadeTimer: ReturnType<typeof setTimeout> | undefined;
let unmounted = false;

function finish(outcome: IntroOutcome): void {
  if (leaving.value || unmounted) return;
  leaving.value = true;
  clearTimeout(loadTimer);
  music?.stop(FADE_MS / 1000);
  fadeTimer = setTimeout(() => emit("done", outcome), FADE_MS);
}

function play(handle: IntroSceneHandle, fullRatio: number): void {
  let time = 0;
  let last: number | null = null;
  let spent = 0;
  let slowFrames = 0;
  let ratio = fullRatio;
  let average = 1 / 60;
  const tick = (now: number) => {
    if (unmounted) return;
    const gap = last === null ? 0 : now - last;
    last = now;
    const limit = music && time > WARM_UP_S ? MUSIC_FRAME_S : MAX_FRAME_S;
    time += Math.min(gap / 1000, limit);
    // 탭을 숨긴 동안과 첫 셰이더 준비처럼 한 번만 긴 틈은 느린 것으로 세지 않는다.
    spent += Math.min(gap, 1000);
    // 한 장에 0.024초(초당 약 42장)보다 오래 걸리면 화질을 한 단계씩 낮춘다.
    average += (Math.min(gap, 100) / 1000 - average) * 0.06;
    if (average > SMOOTH_FRAME_S && ratio > MIN_RATIO) {
      ratio = Math.max(MIN_RATIO, ratio * 0.8);
      handle.setPixelRatio(ratio);
      average = 1 / 60;
    }
    slowFrames = gap > SLOW_FRAME_MS ? slowFrames + 1 : 0;
    try {
      handle.render(Math.min(time, INTRO.end));
      music?.follow(time);
    } catch (error: unknown) {
      if (import.meta.env.DEV) console.warn("[S01] 인트로를 그리지 못했습니다.", error);
      finish("interrupted");
      return;
    }
    playing.value = true;
    if (time >= INTRO.end || spent >= PLAY_LIMIT_MS) finish("ended");
    else if (!props.requested && slowFrames >= SLOW_FRAME_LIMIT) finish("interrupted");
    rafId = requestAnimationFrame(tick);
  };
  rafId = requestAnimationFrame(tick);
}

async function start(): Promise<void> {
  // 그래픽 등급을 알아보는 동안 장면 코드를 함께 받는다.
  const code = Promise.all([import("./createIntroScene"), import("@/three/assets")]);
  code.catch(() => {});
  const quality = await introQuality();
  const canvas = canvasRef.value;
  if (!quality || !canvas || unmounted) {
    finish("unsupported");
    return;
  }
  const [{ createIntroScene }, { loadCampusModel, loadCampusNightTextures }] = await code;
  if (unmounted || leaving.value) return;
  const handle = await createIntroScene(canvas, {
    ...quality,
    endsInDay: theme.time === "day",
    loadModel: loadCampusModel,
    loadNightTextures: loadCampusNightTextures,
  });
  if (unmounted || leaving.value) {
    handle.dispose();
    return;
  }
  clearTimeout(loadTimer);
  scene = handle;
  const resize = () => handle.resize(canvas.clientWidth, canvas.clientHeight);
  resize();
  resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(canvas);
  // 저절로 열린 인트로는 조용히 튼다. 소리는 버튼으로 직접 튼 사람에게만 들려준다.
  if (props.requested) music = createIntroMusic();
  handle.warmUp();
  play(handle, quality.pixelRatio);
}

function handleKeydown(event: KeyboardEvent): void {
  if (event.key === "Escape") finish("ended");
}

onMounted(() => {
  window.addEventListener("keydown", handleKeydown);
  document.body.classList.add("s01-intro-open");
  skipRef.value?.focus({ preventScroll: true });
  loadTimer = setTimeout(() => finish("interrupted"), LOAD_TIMEOUT_MS);
  start().catch((error: unknown) => {
    if (import.meta.env.DEV) console.warn("[S01] 인트로를 불러오지 못했습니다.", error);
    finish("interrupted");
  });
});

onBeforeUnmount(() => {
  unmounted = true;
  music?.stop(0.2);
  cancelAnimationFrame(rafId);
  clearTimeout(loadTimer);
  clearTimeout(fadeTimer);
  resizeObserver?.disconnect();
  window.removeEventListener("keydown", handleKeydown);
  document.body.classList.remove("s01-intro-open");
  scene?.dispose();
  scene = null;
});
</script>

<template>
  <Teleport to="body">
    <div
      class="intro"
      :class="{ 'intro--leaving': leaving }"
      role="dialog"
      aria-modal="true"
      :aria-label="`${SERVICE_NAME} 인트로`"
      data-testid="s01-intro"
    >
      <canvas
        ref="canvasRef"
        class="intro__canvas"
        :class="{ 'intro__canvas--on': playing }"
        aria-hidden="true"
        @webglcontextlost="finish('interrupted')"
      />
      <span v-if="!playing" class="intro__loading" aria-hidden="true" />
      <button
        ref="skipRef"
        type="button"
        class="intro__skip"
        data-testid="s01-intro-skip"
        @click="finish('ended')"
      >
        건너뛰기
      </button>
    </div>
  </Teleport>
</template>

<style>
body.s01-intro-open {
  overflow: hidden;
}
</style>

<style scoped>
.intro {
  position: fixed;
  inset: 0;
  z-index: 2000;
  background-color: var(--intro-night);
  transition: opacity 700ms ease;
}

.intro--leaving {
  opacity: 0;
  pointer-events: none;
}

.intro__canvas {
  display: block;
  width: 100%;
  height: 100%;
  opacity: 0;
  transition: opacity 500ms ease;
}

.intro__canvas--on {
  opacity: 1;
}

/* 불러오는 동안에도 첫 장면의 주황 블록이 기다린다. */
.intro__loading {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 1.5rem;
  height: 1.5rem;
  margin: -0.75rem;
  background-color: var(--logo-orange);
  border-radius: 0.2rem;
  box-shadow: 0 0 2.5rem var(--logo-orange);
  animation: intro-wait 1.6s ease-in-out infinite;
}

@keyframes intro-wait {
  50% {
    transform: translateY(-0.75rem) rotate(90deg);
  }
}

.intro__skip {
  position: absolute;
  right: 1.5rem;
  bottom: 1.5rem;
  min-height: var(--touch-min);
  padding: 0 1.25rem;
  font-weight: 600;
  color: white;
  background-color: color-mix(in srgb, white 14%, transparent);
  border: 0;
  border-radius: 999px;
  backdrop-filter: blur(12px);
}

.intro__skip:hover {
  background-color: color-mix(in srgb, white 24%, transparent);
}

.intro__skip:focus-visible {
  outline: 2px solid white;
  outline-offset: 3px;
}
</style>
