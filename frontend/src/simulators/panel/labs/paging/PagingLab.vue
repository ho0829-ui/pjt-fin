<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { PROCESS_COLOR_TOKENS } from "@/simulators/cpu_scheduler/ui/cpuHelpers";
import { detectDeviceQuality } from "@/three/quality";
import { readSavedViewMode } from "@/views/S12-lab/labHelpers";

import type { PagingStageHandle } from "./createPagingStage";
import { countFaults, type PagingPolicy, type PagingStep, requestPage, runPaging } from "./engine";

/**
 * 페이지 교체 실험. 책상(RAM)이 꽉 차면 누구를 창고(디스크)로 돌려보낼지 직접 고르고,
 * 같은 요청을 알고리즘에 맡긴 결과와 폴트 수를 견준다.
 */
const props = defineProps<{
  /** 다른 단계에 다녀왔을 때 하던 곳에서 잇는다. 화면을 여는 동안만 기억하고 저장하지 않는다. */
  initialState?: PagingLabState | null;
}>();
const emit = defineEmits<{ activity: [] }>();

type Player = "ME" | PagingPolicy;
const PLAYERS: readonly { key: Player; label: string; rule: string }[] = [
  { key: "ME", label: "내가 고르기", rule: "자리가 꽉 차면 내보낼 페이지를 눌러요" },
  { key: "FIFO", label: "FIFO", rule: "먼저 들어온 페이지부터 내보내요" },
  { key: "LRU", label: "LRU", rule: "가장 오래 안 쓴 페이지를 내보내요" },
  { key: "OPT", label: "최적", rule: "앞으로 가장 늦게 쓸 페이지를 내보내요" },
];
const WORKLOADS = [
  { key: "belady", label: "이상한 순서", refs: [1, 2, 3, 4, 1, 2, 5, 1, 2, 3, 4, 5] },
  { key: "favorite", label: "단골이 있는 순서", refs: [1, 2, 1, 3, 1, 4, 1, 2, 5, 1, 2, 1] },
  { key: "loop", label: "빙글빙글 순서", refs: [1, 2, 3, 4, 1, 2, 3, 4, 1, 2, 3, 4] },
] as const;
const FRAME_COUNTS = [3, 4] as const;
const STEP_MS = 1050;

interface PagingRecord {
  key: string;
  label: string;
  faults: number;
  mine: boolean;
}
export interface PagingLabState {
  player: Player;
  frameCount: number;
  workloadKey: (typeof WORKLOADS)[number]["key"];
  steps: PagingStep[];
  records: PagingRecord[];
}

const player = ref<Player>(props.initialState?.player ?? "ME");
const frameCount = ref<number>(props.initialState?.frameCount ?? 3);
const workloadKey = ref<PagingLabState["workloadKey"]>(props.initialState?.workloadKey ?? "belady");
const steps = ref<PagingStep[]>(props.initialState?.steps ?? []);
const playing = ref(false);
/** 끝까지 돌린 결과. 같은 조건을 다시 돌리면 새 결과로 바꾼다. */
const records = ref<PagingRecord[]>(props.initialState?.records ?? []);

const refs = computed<readonly number[]>(
  () => WORKLOADS.find(({ key }) => key === workloadKey.value)!.refs,
);
const pages = computed(() => [...new Set(refs.value)].sort((a, b) => a - b));
const frames = computed<(number | null)[]>(
  () => steps.value.at(-1)?.frames ?? Array<number | null>(frameCount.value).fill(null),
);
const finished = computed(() => steps.value.length >= refs.value.length);
const wanted = computed(() => refs.value[steps.value.length] ?? null);
/** 자리가 없어 내보낼 페이지를 묻는 중. 앞 페이지가 자리에 앉은 다음에 묻는다. */
const asking = ref(false);
const choosing = computed(() => asking.value && playing.value);
const plan = computed(() =>
  player.value === "ME" ? null : runPaging(refs.value, frameCount.value, player.value),
);
const faults = computed(() => countFaults(steps.value));
const best = computed(() => countFaults(runPaging(refs.value, frameCount.value, "OPT")));
const rule = computed(() => PLAYERS.find(({ key }) => key === player.value)!.rule);

const message = computed(() => {
  if (choosing.value) return `${wanted.value}번이 들어올 자리가 없어요. 누구를 내보낼까요?`;
  if (finished.value) {
    if (player.value === "ME") {
      return faults.value === best.value
        ? `완벽해요! 폴트 ${faults.value}번, 최적과 같아요`
        : `폴트 ${faults.value}번. 최적은 ${best.value}번이에요. 다시 도전!`;
    }
    return `폴트 ${faults.value}번`;
  }
  const last = steps.value.at(-1);
  if (!playing.value && !last) return rule.value;
  if (!last) return "요청이 들어와요";
  if (last.hit) return `${last.page}번은 책상에 있어요. 바로 사용!`;
  return last.evicted === null
    ? `${last.page}번을 창고에서 꺼내 와요`
    : `${last.evicted}번을 내보내고 ${last.page}번을 꺼내 와요`;
});

/** 같은 알고리즘에서 자리를 늘렸는데 폴트가 늘었을 때만 알린다. */
const beladyFound = computed(() => {
  const at = (count: number) =>
    records.value.find(({ key }) => key === `FIFO:${count}`)?.faults ?? null;
  const [three, four] = [at(3), at(4)];
  return three !== null && four !== null && four > three;
});
const longestRecord = computed(() => Math.max(1, ...records.value.map((r) => r.faults)));

let timer: ReturnType<typeof setTimeout> | undefined;

function schedule(delay = STEP_MS): void {
  clearTimeout(timer);
  if (playing.value && !asking.value && !finished.value) timer = setTimeout(advance, delay);
}

function commit(step: PagingStep): void {
  asking.value = false;
  steps.value = [...steps.value, step];
  emit("activity");
  if (!finished.value) {
    schedule();
    return;
  }
  playing.value = false;
  const key = `${player.value}:${frameCount.value}`;
  const label = `${PLAYERS.find((p) => p.key === player.value)!.label.replace("내가 고르기", "나")} · ${frameCount.value}칸`;
  records.value = [
    ...records.value.filter((record) => record.key !== key),
    { key, label, faults: faults.value, mine: player.value === "ME" },
  ];
}

function advance(): void {
  if (wanted.value === null) return;
  const step = plan.value
    ? plan.value[steps.value.length]!
    : requestPage(frames.value, wanted.value, null);
  if (step) commit(step);
  else asking.value = true;
}

function evict(page: number): void {
  const slot = frames.value.indexOf(page);
  if (!choosing.value || slot < 0) return;
  const byButton = slotsRef.value?.contains(document.activeElement);
  commit(requestPage(frames.value, wanted.value!, slot)!);
  // 고른 자리 버튼은 곧 잠기므로, 키보드로 고르던 초점을 시작 버튼으로 옮겨 둔다.
  if (byButton) void nextTick(() => playRef.value?.focus());
}

function reset(): void {
  clearTimeout(timer);
  playing.value = false;
  asking.value = false;
  steps.value = [];
}

function toggle(): void {
  if (playing.value) {
    playing.value = false;
    clearTimeout(timer);
    return;
  }
  if (finished.value) steps.value = [];
  playing.value = true;
  emit("activity");
  schedule(steps.value.length === 0 ? 350 : STEP_MS);
}

function choosePlayer(next: Player): void {
  reset();
  player.value = next;
  toggle();
}

function chooseFrames(count: number): void {
  reset();
  frameCount.value = count;
  emit("activity");
}

function chooseWorkload(key: (typeof WORKLOADS)[number]["key"]): void {
  reset();
  records.value = [];
  workloadKey.value = key;
  emit("activity");
}

/** 돌아왔을 때는 멈춘 채로 보여 주고, ▶ 시작을 누르면 이어서 돈다. */
function getLabState(): PagingLabState {
  return {
    player: player.value,
    frameCount: frameCount.value,
    workloadKey: workloadKey.value,
    steps: steps.value,
    records: records.value,
  };
}

defineExpose({ getLabState });

// --- 3D 무대. 못 열면 아래 자리 버튼만으로 같은 실험을 한다. ---
const canvasRef = ref<HTMLCanvasElement | null>(null);
const slotsRef = ref<HTMLElement | null>(null);
const playRef = ref<HTMLButtonElement | null>(null);
const stageOn = ref(false);
let stage: PagingStageHandle | null = null;
let unmounted = false;

function push(): void {
  const last = steps.value.at(-1);
  stage?.update({
    pages: pages.value,
    frames: frames.value,
    wanted: playing.value ? wanted.value : null,
    last: last ? { seq: steps.value.length, hit: last.hit, page: last.page } : null,
    choosing: choosing.value,
    colorTokens: PROCESS_COLOR_TOKENS,
  });
}

function dropStage(): void {
  stage?.dispose();
  stage = null;
  stageOn.value = false;
}

onMounted(async () => {
  if (
    typeof ResizeObserver === "undefined" ||
    typeof window.matchMedia !== "function" ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    !window.matchMedia("(min-width: 768px)").matches
  ) {
    return;
  }
  try {
    const { quality } = await detectDeviceQuality({
      isMobile: false,
      userPref: readSavedViewMode(),
    });
    if (unmounted || quality === "2d") return;
    const { createPagingStage } = await import("./createPagingStage");
    const canvas = canvasRef.value;
    if (unmounted || !canvas) return;
    stage = createPagingStage(canvas, { quality, onLost: dropStage, onPick: evict });
    stageOn.value = true;
    push();
  } catch {
    dropStage();
  }
});

watch([steps, playing, choosing, frameCount, workloadKey], push);

onBeforeUnmount(() => {
  unmounted = true;
  clearTimeout(timer);
  dropStage();
});

const colorOf = (page: number | null) =>
  page === null
    ? undefined
    : `var(${PROCESS_COLOR_TOKENS[pages.value.indexOf(page) % PROCESS_COLOR_TOKENS.length]})`;
</script>

<template>
  <div class="sim paging" data-testid="paging-lab">
    <div class="sim-main">
      <div class="paging__top">
        <div class="paging__players" role="group" aria-label="누가 고를까요">
          <button
            v-for="option in PLAYERS"
            :key="option.key"
            type="button"
            class="paging__player"
            :class="{ 'paging__player--on': player === option.key }"
            :aria-pressed="player === option.key"
            :data-testid="`paging-player-${option.key}`"
            @click="choosePlayer(option.key)"
          >
            {{ option.label }}
          </button>
        </div>
        <div class="d-flex gap-2">
          <button
            ref="playRef"
            type="button"
            class="btn paging__play"
            data-testid="paging-play"
            @click="toggle"
          >
            {{ playing ? "일시정지" : finished ? "다시 하기" : "▶ 시작" }}
          </button>
          <button
            type="button"
            class="btn btn-outline-light"
            data-testid="paging-reset"
            @click="reset"
          >
            초기화
          </button>
        </div>
      </div>

      <ol class="tape" aria-label="페이지 요청 순서">
        <li
          v-for="(page, index) in refs"
          :key="index"
          class="tape__cell"
          :class="{
            'tape__cell--hit': steps[index]?.hit,
            'tape__cell--fault': steps[index] && !steps[index]!.hit,
            'tape__cell--now': index === steps.length && playing,
          }"
          :style="{ '--page': colorOf(page) }"
          :aria-label="`${page}번${steps[index] ? (steps[index]!.hit ? ' 적중' : ' 폴트') : ''}`"
        >
          <span class="tape__page">{{ page }}</span>
          <span class="tape__mark" aria-hidden="true">{{
            steps[index] ? (steps[index]!.hit ? "✓" : "✕") : ""
          }}</span>
        </li>
      </ol>

      <p
        class="paging__message"
        :class="{ 'paging__message--ask': choosing }"
        aria-live="polite"
        data-testid="paging-message"
      >
        {{ message }}
      </p>

      <div class="paging__stage sim-scene" :class="{ 'paging__stage--flat': !stageOn }">
        <canvas ref="canvasRef" class="paging__canvas" aria-hidden="true" />
        <div ref="slotsRef" class="paging__slots" role="group" aria-label="책상(RAM) 자리">
          <button
            v-for="(page, index) in frames"
            :key="index"
            type="button"
            class="paging__slot"
            :class="{ 'paging__slot--ask': choosing }"
            :disabled="!choosing"
            :style="{ '--page': colorOf(page) }"
            :aria-label="page === null ? '빈자리' : `${page}번 내보내기`"
            :data-testid="`paging-slot-${index}`"
            @click="page !== null && evict(page)"
          >
            {{ page ?? "" }}
          </button>
        </div>
      </div>
    </div>

    <div class="sim-side">
      <section>
        <h3 class="paging__title">책상 자리</h3>
        <div class="paging__options">
          <button
            v-for="count in FRAME_COUNTS"
            :key="count"
            type="button"
            class="paging__option"
            :class="{ 'paging__option--on': frameCount === count }"
            :aria-pressed="frameCount === count"
            :data-testid="`paging-frames-${count}`"
            @click="chooseFrames(count)"
          >
            <span class="paging__pads" aria-hidden="true"><i v-for="n in count" :key="n" /></span>
            {{ count }}칸
          </button>
        </div>
      </section>

      <section>
        <h3 class="paging__title">요청 순서</h3>
        <div class="paging__options">
          <button
            v-for="load in WORKLOADS"
            :key="load.key"
            type="button"
            class="paging__option"
            :class="{ 'paging__option--on': workloadKey === load.key }"
            :aria-pressed="workloadKey === load.key"
            :data-testid="`paging-workload-${load.key}`"
            @click="chooseWorkload(load.key)"
          >
            {{ load.label }}
          </button>
        </div>
      </section>

      <section>
        <h3 class="paging__title">창고까지 다녀온 횟수 (폴트)</h3>
        <p v-if="records.length === 0" class="text-ink-muted mb-0">
          끝까지 돌리면 여기서 견줄 수 있어요.
        </p>
        <TransitionGroup v-else name="record" tag="ul" class="records" data-testid="paging-records">
          <li v-for="record in records" :key="record.key" class="record">
            <span class="record__name">{{ record.label }}</span>
            <span class="record__track">
              <span
                class="record__bar"
                :class="{ 'record__bar--mine': record.mine }"
                :style="{ width: `${(record.faults / longestRecord) * 100}%` }"
              />
            </span>
            <strong class="font-mono">{{ record.faults }}</strong>
          </li>
        </TransitionGroup>
        <p v-if="beladyFound" class="paging__found" role="status" data-testid="paging-belady">
          자리를 늘렸는데 폴트가 늘었어요! 이것이 <strong>벨라디의 역설</strong>이에요.
        </p>
      </section>

      <slot />
    </div>
  </div>
</template>

<style scoped>
.paging__top {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
  justify-content: space-between;
}

.paging__players {
  display: inline-flex;
  gap: 0.25rem;
  padding: 0.25rem;
  background-color: var(--color-device);
  border-radius: 1.125rem;
}

.paging__player {
  min-height: 2.5rem;
  padding: 0 1rem;
  font-weight: 600;
  color: var(--color-ink-muted);
  background: none;
  border: 0;
  border-radius: 0.875rem;
}

.paging__player--on,
.paging__play {
  font-weight: 700;
  color: var(--color-on-accent);
  background-color: var(--exp-accent, var(--color-building-os));
}

.tape {
  display: flex;
  gap: 0.375rem;
  padding: 0;
  margin: 0;
  list-style: none;
}

.tape__cell {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  align-items: center;
  min-width: 0;
  padding: 0.375rem 0 0.125rem;
  background-color: var(--color-card);
  border-radius: 0.875rem;
  transition:
    transform 0.25s ease,
    background-color 0.25s ease;
}

.tape__page {
  display: grid;
  place-items: center;
  width: 2rem;
  max-width: 90%;
  height: 2rem;
  font-weight: 800;
  color: var(--color-on-accent);
  background-color: var(--page);
  border-radius: 0.6rem;
}

.tape__mark {
  height: 1.375rem;
  font-weight: 800;
  line-height: 1.375rem;
}

.tape__cell--hit {
  color: var(--color-live);
  background-color: color-mix(in srgb, var(--color-live) 18%, var(--color-card));
}

.tape__cell--fault {
  color: var(--color-building-lounge);
  background-color: color-mix(in srgb, var(--color-building-lounge) 18%, var(--color-card));
}

.tape__cell--now {
  outline: 3px solid var(--exp-accent, var(--color-building-os));
  transform: translateY(-4px);
}

.paging__stage {
  position: relative;
  min-height: 16rem;
  overflow: hidden;
  border-radius: 1.5rem;
}

.paging__stage--flat {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
  align-items: center;
  justify-content: center;
  min-height: 14rem;
}

.paging__canvas {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
}

.paging__stage--flat .paging__canvas {
  display: none;
}

.paging__message {
  align-self: center;
  padding: 0.625rem 1.25rem;
  margin: 0;
  font-weight: 700;
  color: var(--color-ink-strong);
  background-color: var(--color-card);
  border-radius: 999px;
}

.paging__message--ask {
  font-size: 1.125rem;
  color: var(--color-on-accent);
  background-color: var(--color-building-hall);
}

/* 3D 무대에서는 페이지를 직접 누르므로 자리 버튼은 키보드로 갔을 때만 드러난다. */
.paging__slots {
  position: absolute;
  bottom: 0.75rem;
  left: 50%;
  display: flex;
  gap: 0.5rem;
  opacity: 0;
  transform: translateX(-50%);
  pointer-events: none;
}

.paging__slots:focus-within {
  opacity: 1;
  pointer-events: auto;
}

.paging__stage--flat .paging__slots {
  position: static;
  opacity: 1;
  transform: none;
  pointer-events: auto;
}

.paging__slot {
  width: 4.5rem;
  height: 4.5rem;
  font-size: 1.5rem;
  font-weight: 800;
  color: var(--color-on-accent);
  background-color: var(--page, var(--color-line));
  border: 0;
  border-radius: 1.25rem;
}

.paging__slot--ask {
  outline: 3px solid var(--color-building-lounge);
  outline-offset: 3px;
}

.paging__slot:focus-visible {
  outline: 4px solid var(--color-ink-strong);
}

.paging__title {
  margin-bottom: 0.625rem;
  font-size: 1rem;
  font-weight: 700;
}

.paging__options {
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
  gap: 0.5rem;
}

.paging__option {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
  align-items: center;
  justify-content: center;
  min-height: 3.25rem;
  padding: 0.625rem 0.25rem;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--color-ink-strong);
  word-break: keep-all;
  background-color: var(--color-device);
  border: 2px solid transparent;
  border-radius: 1rem;
}

.paging__option--on {
  background-color: color-mix(in srgb, var(--color-building-os) 16%, var(--color-card));
  border-color: var(--color-building-os);
}

.paging__pads {
  display: flex;
  gap: 0.25rem;
}

.paging__pads i {
  width: 1.1rem;
  height: 1.1rem;
  background-color: var(--color-building-control-room);
  border-radius: 0.3rem;
}

.records {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 0;
  margin: 0;
  list-style: none;
}

.record {
  display: grid;
  grid-template-columns: 5.5rem minmax(0, 1fr) 1.75rem;
  gap: 0.5rem;
  align-items: center;
  font-weight: 700;
}

.record > strong {
  text-align: right;
}

.record__track {
  height: 1rem;
  overflow: hidden;
  background-color: var(--color-line);
  border-radius: 999px;
}

.record__bar {
  display: block;
  height: 100%;
  background-color: var(--color-building-lounge);
  border-radius: inherit;
}

.record__bar--mine {
  background-color: var(--color-building-os);
}

.record-enter-active {
  transition:
    transform 0.4s cubic-bezier(0.2, 1.5, 0.4, 1),
    opacity 0.3s ease;
}

.record-enter-from {
  opacity: 0;
  transform: translateX(1.5rem);
}

.paging__found {
  padding: 0.875rem 1rem;
  margin: 0.875rem 0 0;
  color: var(--color-on-accent);
  background-color: var(--color-building-hall);
  border-radius: 1rem;
}
</style>
