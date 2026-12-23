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

import { SIMULATORS, type SimulatorConfigInput } from "@/simulators";
import {
  type CpuAlgorithm,
  type CpuSchedulerConfig,
  type CpuSchedulerResult,
  type CpuSchedulerState,
} from "@/simulators/cpu_scheduler";

import {
  buildLiveAnnouncement,
  buildTimeTicks,
  contextSwitchesAt,
  CPU_ALGORITHMS,
  currentQuantumStep,
  ganttUpTo,
  processColorVar,
} from "./cpuHelpers";
import { cpuLaneAt, injectProcess } from "./cpuStageModel";

const CpuStage3D = defineAsyncComponent(() => import("./CpuStage3D.vue"));

export interface CpuSimulatorMetrics {
  avg_wait: number;
  avg_turnaround: number;
  context_switches: number;
}

const SPEED_OPTIONS = [
  { label: "0.5x", intervalMs: 900 },
  { label: "1x", intervalMs: 450 },
  { label: "2x", intervalMs: 200 },
] as const;

/** 폭이 좁으면 무대가 너무 작아져 평면 그림이 더 잘 보인다. */
const stageAllowed =
  typeof ResizeObserver !== "undefined" &&
  typeof window.matchMedia === "function" &&
  window.matchMedia("(min-width: 768px)").matches;

const props = withDefaults(
  defineProps<{
    initialConfig?: SimulatorConfigInput<"cpu_scheduler">;
    initialTick?: number;
  }>(),
  {
    initialConfig: undefined,
    initialTick: 0,
  },
);

const emit = defineEmits<{
  activity: [payload: { tick: number; isFinished: boolean }];
  metricsChange: [metrics: CpuSimulatorMetrics | null];
}>();

function cloneConfig(input?: SimulatorConfigInput<"cpu_scheduler">): CpuSchedulerConfig {
  return SIMULATORS.cpu_scheduler.withDefaults(input ?? {});
}

const formConfig = ref<CpuSchedulerConfig>(cloneConfig(props.initialConfig));
let nextRowKey = 1;
const processRowKeys = ref<number[]>(formConfig.value.processes.map(() => nextRowKey++));
const currentTick = ref(Math.max(0, Math.trunc(props.initialTick)));
const playing = ref(false);
const speedIndex = ref(1);
/** 3D 무대를 못 여는 기기에서는 평면 그림을 쓴다. */
const stageFailed = ref(false);
const compareAlgorithm = ref<CpuAlgorithm | null>(null);
const prefersReducedMotion = ref(
  typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false,
);

let rafId: number | null = null;
let lastFrameTime = 0;
let mediaQuery: MediaQueryList | null = null;

function handleMotionChange(event: MediaQueryListEvent): void {
  prefersReducedMotion.value = event.matches;
}

onMounted(() => {
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    mediaQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    prefersReducedMotion.value = mediaQuery.matches;
    mediaQuery.addEventListener?.("change", handleMotionChange);
  }
});

onBeforeUnmount(() => {
  stopPlayback();
  mediaQuery?.removeEventListener?.("change", handleMotionChange);
});

const validationError = computed<string | null>(() => {
  try {
    SIMULATORS.cpu_scheduler.validateConfig(formConfig.value);
    return null;
  } catch (err: unknown) {
    return err instanceof Error ? err.message : "설정을 확인해 주세요.";
  }
});

const simulationResult = computed<CpuSchedulerResult | null>(() => {
  if (validationError.value !== null) return null;
  try {
    return SIMULATORS.cpu_scheduler.run(formConfig.value);
  } catch {
    return null;
  }
});

const makespan = computed(() => simulationResult.value?.makespan ?? 0);
/** 멈추는 시각. 3D 대결에서는 두 줄 가운데 늦게 끝나는 쪽까지 돌린다. */
const endTick = computed(() =>
  use3D.value ? Math.max(makespan.value, compareResult.value?.makespan ?? 0) : makespan.value,
);
const isFinished = computed(
  () => simulationResult.value !== null && currentTick.value >= endTick.value,
);

const currentFrame = computed(() => {
  const res = simulationResult.value;
  if (!res || currentTick.value >= res.makespan) return null;
  return res.frames[currentTick.value] ?? null;
});

const quantumStep = computed(() => {
  const res = simulationResult.value;
  if (!res) return null;
  return currentQuantumStep(res, currentTick.value);
});

const displayedSwitches = computed(() => {
  const res = simulationResult.value;
  if (!res) return 0;
  return contextSwitchesAt(res, currentTick.value);
});

const visibleGantt = computed(() => {
  const res = simulationResult.value;
  if (!res) return [];
  return ganttUpTo(res, currentTick.value);
});

const remainingMakespan = computed(() => Math.max(0, makespan.value - currentTick.value));
const timeTicks = computed(() => buildTimeTicks(makespan.value));

const liveAnnouncement = computed(() => {
  const res = simulationResult.value;
  if (!res) return "";
  return buildLiveAnnouncement(res, currentTick.value);
});

const processIndexMap = computed(() => {
  const map = new Map<string, number>();
  formConfig.value.processes.forEach((p, idx) => {
    map.set(p.id, idx);
  });
  return map;
});

function colorForPid(pid: string): string {
  return processColorVar(processIndexMap.value.get(pid) ?? 0);
}

const compareCandidates = computed(() =>
  CPU_ALGORITHMS.filter((algo) => algo !== formConfig.value.algorithm),
);

const compareResult = computed<CpuSchedulerResult | null>(() => {
  if (!compareAlgorithm.value || validationError.value !== null) return null;
  if (compareAlgorithm.value === formConfig.value.algorithm) return null;
  try {
    return SIMULATORS.cpu_scheduler.run({
      ...formConfig.value,
      algorithm: compareAlgorithm.value,
    });
  } catch {
    return null;
  }
});

// --- 3D 무대 ---
const use3D = computed(() => !prefersReducedMotion.value && !stageFailed.value && stageAllowed);
/** 숫자를 고치는 중이라 설정이 잠깐 틀려도 무대는 마지막 장면을 그대로 보여 준다. */
const stageLanes = shallowRef<CpuSchedulerResult[]>([]);
watch(
  [simulationResult, compareResult],
  ([mine, rival]) => {
    if (mine) stageLanes.value = rival ? [mine, rival] : [mine];
  },
  { immediate: true, flush: "sync" },
);
/** 줄마다 지금까지 쌓인 기다림. 막대 길이로 견준다. */
const waitBars = computed(() => {
  const bars = stageLanes.value.map((result) => {
    const { actors, totalWait } = cpuLaneAt(result, currentTick.value);
    return {
      algorithm: result.config.algorithm,
      wait: totalWait,
      average: result.avg_wait,
      done: actors.filter(({ place }) => place === "done").length,
      total: actors.length,
    };
  });
  const full = Math.max(1, ...stageLanes.value.map((r) => r.avg_wait * r.processes.length));
  return bars.map((bar) => ({ ...bar, percent: Math.min(100, (bar.wait / full) * 100) }));
});
const duelResult = computed(() => {
  const [mine, other] = waitBars.value;
  if (!isFinished.value || !mine || !other) return null;
  const gap = Math.abs(mine.average - other.average);
  if (gap < 0.005) return "무승부! 평균 대기 시간이 같아요";
  const winner = mine.average < other.average ? mine : other;
  return `${winner.algorithm} 승! 평균 ${gap.toFixed(2)}만큼 덜 기다렸어요`;
});

const THROW_SIZES = [
  { label: "짧은 작업", burst: 2 },
  { label: "보통 작업", burst: 6 },
  { label: "긴 작업", burst: 12 },
] as const;
/** [도착, 실행 시간]. 알고리즘에 따라 결과가 크게 갈리는 상황들이다. */
const SCENARIOS = [
  {
    key: "together",
    label: "한꺼번에 도착",
    jobs: [
      [0, 12],
      [0, 2],
      [0, 4],
      [0, 1],
    ],
  },
  {
    key: "long-first",
    label: "긴 작업이 먼저",
    jobs: [
      [0, 14],
      [1, 3],
      [2, 1],
      [3, 1],
    ],
  },
  {
    key: "equal",
    label: "길이가 똑같이",
    jobs: [
      [0, 5],
      [0, 5],
      [0, 5],
      [0, 5],
    ],
  },
] as const;

function applyScenario(jobs: readonly (readonly [number, number])[]): void {
  stopPlayback();
  formConfig.value = {
    ...formConfig.value,
    processes: jobs.map(([arrival, burst], index) => ({ id: `P${index + 1}`, arrival, burst })),
  };
  processRowKeys.value = jobs.map(() => nextRowKey++);
  currentTick.value = 0;
  emitActivity();
  togglePlay();
}

const canThrow = computed(
  () =>
    simulationResult.value !== null &&
    injectProcess(formConfig.value, currentTick.value, endTick.value, 1) !== null,
);

/** 돌아가는 도중에 작업을 던져 넣는다. 지나간 장면은 그대로 두고 이어서 돌린다. */
function throwProcess(burst: number): void {
  const next = injectProcess(formConfig.value, currentTick.value, endTick.value, burst);
  if (!next) return;
  formConfig.value = next;
  processRowKeys.value = [...processRowKeys.value, nextRowKey++];
  emitActivity();
  if (!playing.value) togglePlay();
}

function emitActivity(): void {
  emit("activity", {
    tick: Math.min(currentTick.value, makespan.value),
    isFinished: isFinished.value,
  });
}

function stopPlayback(): void {
  playing.value = false;
  if (rafId !== null) {
    cancelAnimationFrame(rafId);
    rafId = null;
  }
}

function tickLoop(now: number): void {
  if (!playing.value || !simulationResult.value) {
    stopPlayback();
    return;
  }
  const interval = SPEED_OPTIONS[speedIndex.value]?.intervalMs ?? 450;
  if (now - lastFrameTime >= interval) {
    lastFrameTime = now;
    if (!isFinished.value) {
      currentTick.value += 1;
      emitActivity();
    }
    if (isFinished.value) {
      stopPlayback();
      return;
    }
  }
  rafId = requestAnimationFrame(tickLoop);
}

function togglePlay(): void {
  if (!simulationResult.value) return;
  if (playing.value) {
    stopPlayback();
    return;
  }
  if (isFinished.value) currentTick.value = 0;
  playing.value = true;
  lastFrameTime = performance.now();
  rafId = requestAnimationFrame(tickLoop);
}

function stepForward(): void {
  if (!simulationResult.value) return;
  stopPlayback();
  if (!isFinished.value) {
    currentTick.value += 1;
    emitActivity();
  }
}

function runToEnd(): void {
  if (!simulationResult.value) return;
  stopPlayback();
  currentTick.value = endTick.value;
  emitActivity();
}

function resetPlayback(): void {
  stopPlayback();
  currentTick.value = 0;
  emitActivity();
}

/** 대결은 두 줄을 처음부터 나란히 돌려야 견줄 수 있다. */
function toggleDuel(algo: CpuAlgorithm): void {
  compareAlgorithm.value = compareAlgorithm.value === algo ? null : algo;
  if (!compareAlgorithm.value) return;
  resetPlayback();
  togglePlay();
}

function selectAlgorithm(algo: CpuAlgorithm): void {
  stopPlayback();
  formConfig.value = {
    ...formConfig.value,
    algorithm: algo,
  };
  if (compareAlgorithm.value === algo) {
    compareAlgorithm.value = null;
  }
  currentTick.value = 0;
  emitActivity();
}

function updateQuantum(event: Event): void {
  const val = Number((event.target as HTMLInputElement).value);
  stopPlayback();
  formConfig.value = {
    ...formConfig.value,
    quantum: val,
  };
  currentTick.value = 0;
  emitActivity();
}

function updateContextSwitch(event: Event): void {
  const val = Number((event.target as HTMLInputElement).value);
  stopPlayback();
  formConfig.value = {
    ...formConfig.value,
    context_switch: val,
  };
  currentTick.value = 0;
  emitActivity();
}

function updateProcessField(index: number, field: "id" | "arrival" | "burst", event: Event): void {
  const raw = (event.target as HTMLInputElement).value;
  stopPlayback();
  const nextProcesses = formConfig.value.processes.map((p, idx) => {
    if (idx !== index) return { ...p };
    if (field === "id") {
      return { ...p, id: raw };
    }
    return { ...p, [field]: Number(raw) };
  });
  formConfig.value = {
    ...formConfig.value,
    processes: nextProcesses,
  };
  currentTick.value = 0;
  emitActivity();
}

function addProcess(): void {
  if (formConfig.value.processes.length >= 8) return;
  stopPlayback();
  const existing = new Set(formConfig.value.processes.map((p) => p.id));
  let nextNo = formConfig.value.processes.length + 1;
  while (existing.has(`P${nextNo}`)) nextNo += 1;
  formConfig.value = {
    ...formConfig.value,
    processes: [
      ...formConfig.value.processes.map((p) => ({ ...p })),
      { id: `P${nextNo}`, arrival: 0, burst: 4 },
    ],
  };
  processRowKeys.value = [...processRowKeys.value, nextRowKey++];
  currentTick.value = 0;
  emitActivity();
}

function removeProcess(index: number): void {
  if (formConfig.value.processes.length <= 1) return;
  stopPlayback();
  formConfig.value = {
    ...formConfig.value,
    processes: formConfig.value.processes.filter((_, idx) => idx !== index).map((p) => ({ ...p })),
  };
  processRowKeys.value = processRowKeys.value.filter((_, idx) => idx !== index);
  currentTick.value = 0;
  emitActivity();
}

function getSimulatorState(): CpuSchedulerState | null {
  if (!simulationResult.value) return null;
  return SIMULATORS.cpu_scheduler.toSimulatorState(
    simulationResult.value,
    Math.min(currentTick.value, makespan.value),
    isFinished.value ? compareResult.value : null,
  );
}

watch(
  simulationResult,
  (res) => {
    if (!res) {
      emit("metricsChange", null);
      return;
    }
    emit("metricsChange", {
      avg_wait: res.avg_wait,
      avg_turnaround: res.avg_turnaround,
      context_switches: res.context_switches,
    });
  },
  { immediate: true },
);

watch(
  endTick,
  (end) => {
    if (end > 0 && currentTick.value > end) currentTick.value = end;
  },
  { immediate: true },
);

defineExpose({
  getSimulatorState,
});
</script>

<template>
  <div
    class="cpu-simulator sim"
    :class="{ 'reduced-motion': prefersReducedMotion }"
    :data-reduced-motion="prefersReducedMotion ? 'true' : 'false'"
    data-testid="cpu-scheduler-simulator"
  >
    <p class="visually-hidden" aria-live="polite" data-testid="cpu-live-region">
      {{ liveAnnouncement }}
    </p>

    <div class="sim-main">
      <!-- 상단 제어줄: 알고리즘 + 퀀텀/문맥교환 + 실행 제어 -->
      <div class="d-flex flex-wrap align-items-center justify-content-between gap-3">
        <div class="d-flex flex-wrap align-items-center gap-3">
          <div
            class="algo-group d-inline-flex gap-1 p-1"
            role="group"
            aria-label="스케줄링 알고리즘"
          >
            <button
              v-for="algo in CPU_ALGORITHMS"
              :key="algo"
              type="button"
              class="btn btn-sm algo-btn"
              :class="{ 'algo-btn-active': formConfig.algorithm === algo }"
              :aria-pressed="formConfig.algorithm === algo"
              :data-testid="`algo-btn-${algo}`"
              @click="selectAlgorithm(algo)"
            >
              {{ algo }}
            </button>
          </div>

          <label
            v-if="formConfig.algorithm === 'RR'"
            class="d-flex align-items-center gap-2 small text-ink mb-0"
            data-testid="quantum-control"
          >
            <span class="text-nowrap">타임 퀀텀</span>
            <input
              type="range"
              min="1"
              max="10"
              step="1"
              :value="formConfig.quantum"
              class="form-range quantum-range"
              aria-label="타임 퀀텀 슬라이더"
              @input="updateQuantum"
            />
            <input
              type="number"
              min="1"
              max="10"
              step="1"
              :value="formConfig.quantum"
              class="form-control form-control-sm num-input font-mono"
              aria-label="타임 퀀텀"
              data-testid="quantum-input"
              @input="updateQuantum"
            />
          </label>

          <label class="d-flex align-items-center gap-2 small text-ink mb-0">
            <span class="text-nowrap">문맥 교환</span>
            <input
              type="number"
              min="0"
              max="3"
              step="1"
              :value="formConfig.context_switch"
              class="form-control form-control-sm num-input font-mono"
              aria-label="문맥 교환 비용"
              data-testid="cs-input"
              @input="updateContextSwitch"
            />
          </label>
        </div>

        <div class="d-flex flex-wrap align-items-center gap-2">
          <button
            type="button"
            class="btn accent-btn"
            :disabled="validationError !== null"
            data-testid="cpu-play-btn"
            @click="togglePlay"
          >
            {{ playing ? "일시정지" : "▶ 실행" }}
          </button>

          <div class="btn-group" role="group" aria-label="재생 속도">
            <button
              v-for="(spd, idx) in SPEED_OPTIONS"
              :key="spd.label"
              type="button"
              class="btn btn-outline-light btn-sm"
              :class="{ active: speedIndex === idx }"
              :aria-pressed="speedIndex === idx"
              :data-testid="`speed-btn-${spd.label}`"
              @click="speedIndex = idx"
            >
              {{ spd.label }}
            </button>
          </div>

          <button
            type="button"
            class="btn btn-outline-light"
            :disabled="validationError !== null || isFinished"
            data-testid="cpu-step-btn"
            @click="stepForward"
          >
            한 단계
          </button>

          <button
            type="button"
            class="btn btn-outline-light"
            :disabled="validationError !== null || isFinished"
            data-testid="cpu-finish-btn"
            @click="runToEnd"
          >
            끝까지
          </button>

          <button
            type="button"
            class="btn btn-outline-light"
            :disabled="validationError !== null"
            data-testid="cpu-reset-btn"
            @click="resetPlayback"
          >
            초기화
          </button>
        </div>
      </div>

      <p
        v-if="validationError"
        role="alert"
        class="config-error p-2 px-3 small mb-0"
        data-testid="cpu-config-error"
      >
        {{ validationError }}
      </p>

      <div
        v-if="use3D && stageLanes.length > 0"
        class="stage-box sim-scene"
        :class="{ 'stage-box--duel': stageLanes.length > 1 }"
        data-testid="cpu-stage"
      >
        <CpuStage3D
          :lanes="stageLanes"
          :tick="currentTick"
          :playing="playing"
          :interval-ms="SPEED_OPTIONS[speedIndex]?.intervalMs ?? 450"
          @unavailable="stageFailed = true"
        />

        <div class="stage-left">
          <div class="stage-hud stage-hud--waits" data-testid="cpu-stage-waits">
            <span class="stage-hud__title">
              {{ isFinished ? "평균 대기 시간" : "지금까지 기다린 시간" }}
            </span>
            <div v-for="bar in waitBars" :key="bar.algorithm" class="wait-bar">
              <span class="wait-bar__name">{{ bar.algorithm }}</span>
              <span class="wait-bar__track">
                <span class="wait-bar__fill" :style="{ width: `${bar.percent}%` }" />
              </span>
              <strong class="wait-bar__value font-mono">
                {{ isFinished ? bar.average.toFixed(2) : bar.wait }}
              </strong>
              <span
                v-if="waitBars.length > 1"
                class="wait-bar__done"
                :data-testid="`cpu-done-${bar.algorithm}`"
                :data-done="bar.done"
              >
                <i v-for="n in bar.total" :key="n" :class="{ 'is-done': n <= bar.done }" />
                끝난 작업 {{ bar.done }} / {{ bar.total }}
              </span>
            </div>
            <span v-if="isFinished && simulationResult && !compareResult" class="wait-note">
              평균 반환 {{ simulationResult.avg_turnaround.toFixed(2) }} · 문맥 교환
              {{ simulationResult.context_switches }}회
            </span>
          </div>
          <Transition name="stage-pop">
            <p v-if="duelResult" class="stage-result" role="status" data-testid="cpu-duel-result">
              {{ duelResult }}
            </p>
          </Transition>
        </div>

        <div class="stage-hud stage-hud--duel">
          <span class="stage-hud__title">대결 상대</span>
          <button
            v-for="cand in compareCandidates"
            :key="cand"
            type="button"
            class="stage-chip"
            :class="{ 'stage-chip--on': compareAlgorithm === cand }"
            :aria-pressed="compareAlgorithm === cand"
            :data-testid="`duel-btn-${cand}`"
            @click="toggleDuel(cand)"
          >
            {{ cand }}
          </button>
        </div>
      </div>

      <!-- 장면: 준비 큐(컨베이어) → CPU 코어 + 시각/문맥 교환 -->
      <div v-else-if="simulationResult" class="scene-box sim-scene p-4" data-testid="cpu-scene">
        <div class="cpu-stage row g-3 align-items-center">
          <div class="col-12 col-lg-6">
            <div class="small text-ink-muted mb-2">준비 큐 (컨베이어)</div>
            <div
              class="conveyor-track p-3 d-flex flex-wrap align-items-center gap-2"
              data-testid="cpu-ready-queue"
            >
              <template v-if="currentFrame && currentFrame.ready_queue.length > 0">
                <div
                  v-for="pid in currentFrame.ready_queue"
                  :key="pid"
                  class="proc-block px-3 py-2"
                  :style="{ '--proc-color': colorForPid(pid) }"
                  :data-testid="`queue-proc-${pid}`"
                >
                  <strong class="font-mono d-block">{{ pid }}</strong>
                  <span class="small">남은 {{ currentFrame.remaining[pid] ?? 0 }}</span>
                </div>
              </template>
              <span v-else class="small text-ink-subtle">준비 큐 비어 있음</span>
            </div>
          </div>

          <div class="col-12 col-md-7 col-lg-4">
            <div
              class="cpu-core-box p-3 d-flex flex-column align-items-center justify-content-center gap-2"
              data-testid="cpu-core"
            >
              <span class="core-title font-mono small">CPU CORE</span>

              <div
                v-if="currentFrame?.running"
                class="proc-block proc-block-running px-4 py-2 text-center"
                :style="{ '--proc-color': colorForPid(currentFrame.running) }"
                data-testid="cpu-running-proc"
              >
                <strong class="font-mono d-block">{{ currentFrame.running }}</strong>
                <span v-if="quantumStep !== null" class="small" data-testid="cpu-quantum-progress">
                  퀀텀 {{ quantumStep }}/{{ formConfig.quantum }}
                </span>
                <span v-else class="small">
                  남은 {{ currentFrame.remaining[currentFrame.running] ?? 0 }}
                </span>
              </div>

              <div
                v-else-if="currentFrame?.switching_to"
                class="core-status-pill px-3 py-2 text-center"
                data-testid="cpu-switching"
              >
                <strong class="font-mono d-block">CS → {{ currentFrame.switching_to }}</strong>
                <span class="small text-ink-muted">문맥 교환 중</span>
              </div>

              <div v-else class="core-status-pill px-3 py-2 text-center" data-testid="cpu-idle">
                <strong class="d-block">{{ isFinished ? "완료" : "대기 중" }}</strong>
              </div>

              <span v-if="formConfig.algorithm === 'RR'" class="small text-ink-subtle">
                퀀텀이 끝나면 큐 뒤로 이동해요
              </span>
            </div>
          </div>

          <div
            class="col-12 col-md-5 col-lg-2 d-flex flex-row flex-lg-column justify-content-around gap-2"
          >
            <div>
              <span class="small text-ink-subtle d-block">현재 시각</span>
              <strong class="font-mono fs-4 text-ink-strong" data-testid="cpu-tick">
                t = {{ currentTick }}
              </strong>
            </div>
            <div>
              <span class="small text-ink-subtle d-block">문맥 교환</span>
              <strong class="font-mono fs-5 text-ink-strong" data-testid="cpu-cs-count">
                {{ displayedSwitches }}회
              </strong>
            </div>
          </div>
        </div>
      </div>

      <!-- 간트 차트 -->
      <div
        v-if="simulationResult && !(use3D && compareResult)"
        class="d-flex flex-column gap-2"
        data-testid="cpu-gantt"
      >
        <span class="small text-ink-muted">간트 차트</span>
        <div
          class="gantt-bar d-flex"
          role="img"
          :aria-label="`시각 ${currentTick}까지의 간트 차트`"
        >
          <div
            v-for="seg in visibleGantt"
            :key="seg.key"
            class="gantt-seg d-flex align-items-center justify-content-center font-mono small"
            :class="{
              'gantt-seg-run': seg.kind === 'run',
              'gantt-seg-switch': seg.kind === 'switch',
              'gantt-seg-idle': seg.kind === 'idle',
            }"
            :style="{
              flexGrow: seg.duration,
              ...(seg.pid ? { '--proc-color': colorForPid(seg.pid) } : {}),
            }"
            :title="`${seg.label} [${seg.start}, ${seg.end})`"
          >
            {{ seg.label }}
          </div>
          <div
            v-if="remainingMakespan > 0"
            class="gantt-seg gantt-seg-pending d-flex align-items-center justify-content-center small text-ink-subtle"
            :style="{ flexGrow: remainingMakespan }"
          >
            {{ currentTick === 0 ? "실행 전" : "진행 중…" }}
          </div>
        </div>
        <div class="d-flex justify-content-between font-mono small text-ink-subtle">
          <span v-for="tick in timeTicks" :key="tick">{{ tick }}</span>
        </div>
      </div>

      <!-- 요약 카드 + 비교 대상. 3D 무대에서는 같은 내용을 무대 위에서 보여 준다. -->
      <div v-if="simulationResult && !use3D" class="row g-3">
        <div class="col-12 col-md-4">
          <div class="summary-card p-3 h-100">
            <span class="small text-ink-muted d-block mb-1">평균 대기 시간</span>
            <strong
              v-if="isFinished"
              class="font-mono fs-4 text-ink-strong"
              data-testid="cpu-avg-wait"
            >
              {{ simulationResult.avg_wait.toFixed(2) }}
            </strong>
            <span v-else class="text-ink-subtle" data-testid="cpu-avg-wait-pending">
              <span class="font-mono">—</span> 실행 완료 후 표시
            </span>
            <span
              v-if="isFinished"
              class="small text-ink-subtle d-block mt-1"
              data-testid="cpu-avg-turnaround"
            >
              평균 반환 {{ simulationResult.avg_turnaround.toFixed(2) }}
            </span>
          </div>
        </div>

        <div class="col-12 col-md-8">
          <div
            class="summary-card p-3 h-100 d-flex flex-column gap-2"
            data-testid="cpu-compare-box"
          >
            <span class="small text-ink-muted">같은 조합을 다른 알고리즘으로 돌려보기</span>
            <div class="d-flex flex-wrap gap-2">
              <button
                v-for="cand in compareCandidates"
                :key="cand"
                type="button"
                class="btn btn-outline-light btn-sm"
                :class="{ active: compareAlgorithm === cand }"
                :data-testid="`compare-btn-${cand}`"
                @click="compareAlgorithm = compareAlgorithm === cand ? null : cand"
              >
                {{ cand }} 비교
              </button>
            </div>
            <div v-if="compareResult" class="small text-ink pt-1" data-testid="cpu-compare-result">
              <strong class="font-mono">{{ formConfig.algorithm }}</strong> 평균 대기
              <strong class="font-mono">{{ simulationResult.avg_wait.toFixed(2) }}</strong>
              vs
              <strong class="font-mono">{{ compareAlgorithm }}</strong> 평균 대기
              <strong class="font-mono">{{ compareResult.avg_wait.toFixed(2) }}</strong>
              (평균 반환 {{ compareResult.avg_turnaround.toFixed(2) }}, 문맥 교환
              {{ compareResult.context_switches }}회)
            </div>
          </div>
        </div>
      </div>

      <!-- 완료 시 프로세스별 결과 표 -->
      <div
        v-if="simulationResult && isFinished && !use3D"
        class="table-responsive"
        data-testid="cpu-result-table"
      >
        <table class="table table-dark table-sm align-middle mb-0 small result-table">
          <thead>
            <tr>
              <th scope="col">프로세스</th>
              <th scope="col">도착</th>
              <th scope="col">실행</th>
              <th scope="col">시작</th>
              <th scope="col">완료</th>
              <th scope="col">대기</th>
              <th scope="col">반환</th>
            </tr>
          </thead>
          <tbody class="font-mono">
            <tr v-for="proc in simulationResult.processes" :key="proc.id">
              <td>{{ proc.id }}</td>
              <td>{{ proc.arrival }}</td>
              <td>{{ proc.burst }}</td>
              <td>{{ proc.start }}</td>
              <td>{{ proc.finish }}</td>
              <td>{{ proc.wait }}</td>
              <td>{{ proc.turnaround }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="sim-side">
      <template v-if="use3D">
        <section class="lab-tools" aria-labelledby="cpu-scenario-title">
          <h3 id="cpu-scenario-title" class="lab-tools__title">상황 고르기</h3>
          <div class="lab-tools__grid">
            <button
              v-for="scenario in SCENARIOS"
              :key="scenario.key"
              type="button"
              class="scenario-btn"
              :data-testid="`scenario-${scenario.key}`"
              @click="applyScenario(scenario.jobs)"
            >
              <span class="scenario-btn__bars" aria-hidden="true">
                <span
                  v-for="([, burst], idx) in scenario.jobs"
                  :key="idx"
                  :style="{ height: `${burst * 7}%`, backgroundColor: processColorVar(idx) }"
                />
              </span>
              {{ scenario.label }}
            </button>
          </div>
        </section>

        <section class="lab-tools" aria-labelledby="cpu-throw-title">
          <h3 id="cpu-throw-title" class="lab-tools__title">작업 던져 넣기</h3>
          <div class="lab-tools__grid">
            <button
              v-for="size in THROW_SIZES"
              :key="size.burst"
              type="button"
              class="scenario-btn"
              :disabled="!canThrow"
              :aria-label="`${size.label} 넣기 (실행 시간 ${size.burst})`"
              :data-testid="`throw-btn-${size.burst}`"
              @click="throwProcess(size.burst)"
            >
              <span class="throw-stack" aria-hidden="true">
                <span class="throw-stack__work" :style="{ height: `${size.burst * 0.17}rem` }" />
              </span>
              {{ size.label }}
            </button>
          </div>
        </section>

        <section class="lab-tools" aria-labelledby="cpu-jobs-title">
          <h3 id="cpu-jobs-title" class="lab-tools__title">작업 길이 바꾸기</h3>
          <ul class="job-list">
            <li
              v-for="(proc, idx) in formConfig.processes"
              :key="processRowKeys[idx]"
              class="job"
              :style="{ '--proc-color': processColorVar(idx) }"
            >
              <strong class="job__name font-mono">{{ proc.id }}</strong>
              <input
                type="range"
                min="1"
                max="20"
                :value="proc.burst"
                class="job__range"
                :style="{ '--fill': `${((Math.min(proc.burst, 20) - 1) / 19) * 100}%` }"
                :aria-label="`${proc.id} 실행 시간`"
                :data-testid="`job-range-${idx}`"
                @input="updateProcessField(idx, 'burst', $event)"
              />
              <span class="job__value font-mono">{{ proc.burst }}</span>
              <button
                type="button"
                class="job__remove"
                :disabled="formConfig.processes.length <= 1"
                :aria-label="`${proc.id} 빼기`"
                @click="removeProcess(idx)"
              >
                ×
              </button>
            </li>
          </ul>
        </section>
      </template>

      <component :is="use3D ? 'details' : 'div'">
        <summary v-if="use3D" class="numbers-toggle">숫자로 자세히 고치기</summary>
        <!-- 프로세스 편집 표 (데스크톱: 4열 행, 모바일 <576px: 카드형 스택) -->
        <div class="process-editor p-3 d-flex flex-column gap-2" data-testid="cpu-process-editor">
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
            <span class="small text-ink-muted">프로세스 목록 (1~8개 · 도착 0~50 · 실행 1~30)</span>
            <button
              type="button"
              class="btn btn-outline-light btn-sm"
              :disabled="formConfig.processes.length >= 8"
              data-testid="add-process-btn"
              @click="addProcess"
            >
              + 프로세스 추가
            </button>
          </div>

          <div class="proc-grid-header small text-ink-subtle" aria-hidden="true">
            <span>ID</span>
            <span>도착 시각 (0~50)</span>
            <span>실행 시간 (1~30)</span>
            <span class="text-end">관리</span>
          </div>

          <div class="d-flex flex-column gap-2">
            <div
              v-for="(proc, idx) in formConfig.processes"
              :key="processRowKeys[idx]"
              class="proc-row"
              :style="{ '--proc-color': processColorVar(idx) }"
              :data-testid="`proc-row-${idx}`"
            >
              <label class="proc-field mb-0">
                <span class="proc-field-label small text-ink-subtle">ID</span>
                <input
                  type="text"
                  :value="proc.id"
                  class="form-control form-control-sm font-mono proc-input"
                  :aria-label="`프로세스 ${proc.id} ID`"
                  :data-testid="`proc-id-${idx}`"
                  @input="updateProcessField(idx, 'id', $event)"
                />
              </label>
              <label class="proc-field mb-0">
                <span class="proc-field-label small text-ink-subtle">도착 (0~50)</span>
                <input
                  type="number"
                  min="0"
                  max="50"
                  step="1"
                  :value="proc.arrival"
                  class="form-control form-control-sm font-mono proc-input"
                  :aria-label="`프로세스 ${proc.id} 도착 (0~50)`"
                  :data-testid="`proc-arrival-${idx}`"
                  @input="updateProcessField(idx, 'arrival', $event)"
                />
              </label>
              <label class="proc-field mb-0">
                <span class="proc-field-label small text-ink-subtle">실행 (1~30)</span>
                <input
                  type="number"
                  min="1"
                  max="30"
                  step="1"
                  :value="proc.burst"
                  class="form-control form-control-sm font-mono proc-input"
                  :aria-label="`프로세스 ${proc.id} 실행 (1~30)`"
                  :data-testid="`proc-burst-${idx}`"
                  @input="updateProcessField(idx, 'burst', $event)"
                />
              </label>
              <div class="proc-action">
                <button
                  type="button"
                  class="btn btn-outline-light btn-sm proc-remove-btn"
                  :aria-label="`${proc.id} 삭제`"
                  :disabled="formConfig.processes.length <= 1"
                  :data-testid="`remove-proc-${idx}`"
                  @click="removeProcess(idx)"
                >
                  삭제
                </button>
              </div>
            </div>
          </div>
        </div>
      </component>
    </div>
  </div>
</template>

<style scoped>
.algo-group {
  background-color: var(--color-device);
  border-radius: 1.125rem;
}

.algo-btn {
  border: 0;
  background-color: transparent;
  color: var(--color-ink-muted);
}

.algo-btn-active {
  background-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-on-accent);
  font-weight: 700;
}

.quantum-range {
  width: 7rem;
  accent-color: var(--exp-accent, var(--color-building-os));
}

.quantum-range::-webkit-slider-runnable-track {
  height: 0.35rem;
  border-radius: 999px;
  background-color: var(--color-line);
}

.quantum-range::-moz-range-track {
  height: 0.35rem;
  border-radius: 999px;
  background-color: var(--color-line);
}

.quantum-range::-webkit-slider-thumb {
  background-color: var(--exp-accent, var(--color-building-os));
  border: 2px solid var(--color-ink-strong);
  margin-top: -0.325rem;
}

.quantum-range::-moz-range-thumb {
  background-color: var(--exp-accent, var(--color-building-os));
  border: 2px solid var(--color-ink-strong);
}

.quantum-range:focus-visible::-webkit-slider-thumb,
.quantum-range:focus::-webkit-slider-thumb {
  box-shadow: 0 0 0 0.2rem
    color-mix(in srgb, var(--exp-accent, var(--color-building-os)) 45%, transparent);
}

.quantum-range:focus-visible::-moz-range-thumb,
.quantum-range:focus::-moz-range-thumb {
  box-shadow: 0 0 0 0.2rem
    color-mix(in srgb, var(--exp-accent, var(--color-building-os)) 45%, transparent);
}

.result-table th,
.result-table td {
  white-space: nowrap;
}

.proc-grid-header {
  display: grid;
  grid-template-columns: minmax(4.5rem, 1fr) minmax(5rem, 1fr) minmax(5rem, 1fr) auto;
  gap: 0.5rem;
  padding: 0 0.5rem;
}

.proc-row {
  display: grid;
  grid-template-columns: minmax(4.5rem, 1fr) minmax(5rem, 1fr) minmax(5rem, 1fr) auto;
  gap: 0.5rem;
  align-items: center;
  padding: 0.25rem 0.5rem;
}

.proc-field {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}

.proc-field-label {
  display: none;
}

.proc-input {
  width: 100%;
}

.proc-action {
  display: flex;
  justify-content: flex-end;
}

@media (max-width: 575.98px) {
  .proc-grid-header {
    display: none;
  }

  .proc-row {
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.5rem;
  }

  .proc-field-label {
    display: block;
  }

  .proc-action {
    grid-column: 1 / -1;
    justify-content: flex-end;
  }

  .proc-remove-btn {
    width: 100%;
  }
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-on-accent);
  font-weight: 700;
}

.config-error {
  background-color: color-mix(in srgb, var(--color-building-lounge) 18%, transparent);
  border-radius: 1rem;
  color: var(--color-ink-strong);
}

.scene-box,
.summary-card,
.process-editor {
  background-color: var(--color-card);
  border-radius: 1.125rem;
}

.conveyor-track {
  min-height: 5.5rem;
  background-color: var(--color-device);
  border-radius: var(--panel-radius-sm);
}

.cpu-core-box {
  min-height: 9rem;
  background-color: var(--color-device);
  border-radius: 1.25rem;
}

.core-title {
  letter-spacing: 0.12em;
  color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) var(--accent-text-mix),
    var(--color-ink-strong)
  );
}

.proc-block {
  color: var(--color-on-accent);
  background: linear-gradient(
    color-mix(in srgb, var(--proc-color, var(--color-building-os)) 72%, white),
    var(--proc-color, var(--color-building-os))
  );
  border-radius: 1.125rem;
  transition:
    transform 0.2s ease,
    opacity 0.2s ease;
}

.core-status-pill {
  border-radius: var(--panel-radius-sm);
  background-color: var(--color-card);
  color: var(--color-ink);
}

.gantt-bar {
  height: 2.5rem;
  border-radius: var(--panel-radius-sm);
  overflow: hidden;
  background-color: var(--color-device);
}

.gantt-seg {
  min-width: 0;
  overflow: hidden;
  white-space: nowrap;
  transition: flex-grow 0.2s ease;
}

.gantt-seg-run {
  color: var(--color-on-accent);
  font-weight: 700;
  background-color: var(--proc-color, var(--color-building-os));
  border-right: 2px solid var(--color-card);
}

.gantt-seg-switch {
  background: repeating-linear-gradient(
    -45deg,
    var(--color-card),
    var(--color-card) 4px,
    var(--color-line) 4px,
    var(--color-line) 8px
  );
  color: var(--color-ink);
}

.gantt-seg-idle {
  background-color: var(--color-base);
  color: var(--color-ink-subtle);
}

.gantt-seg-pending {
  background-color: var(--color-device);
}

.reduced-motion .proc-block,
.reduced-motion .gantt-seg {
  transition: none;
}

@media (prefers-reduced-motion: reduce) {
  .proc-block,
  .gantt-seg {
    transition: none;
  }
}

@media (min-width: 992px) {
  .sim-scene {
    display: flex;
  }

  .cpu-stage {
    flex: 1 1 auto;
    align-items: stretch !important;
  }

  .cpu-stage > * {
    display: flex;
    flex-direction: column;
  }

  .conveyor-track,
  .cpu-core-box {
    flex: 1 0 auto;
  }

  .conveyor-track,
  .cpu-core-box {
    background-color: var(--color-card);
  }

  .proc-block {
    min-width: 6.5rem;
    padding: 1.25rem 1rem !important;
    font-size: 1.25rem;
    text-align: center;
  }

  .proc-block-running {
    min-width: 11rem;
    padding: 2.25rem 2rem !important;
    font-size: 1.75rem;
  }

  .gantt-bar {
    height: 4rem;
  }
}

@media (min-width: 1200px) {
  /* 벨트 위의 맨 오른쪽 프로세스가 다음에 CPU로 들어간다. */
  .conveyor-track {
    position: relative;
    flex-direction: row-reverse;
    justify-content: flex-start;
  }

  .conveyor-track::after {
    position: absolute;
    top: calc(50% + 3.5rem);
    right: 0;
    left: 0;
    height: 1.25rem;
    background: repeating-linear-gradient(
      90deg,
      var(--color-line) 0 2.5rem,
      color-mix(in srgb, var(--color-line) 55%, var(--color-card)) 2.5rem 2.75rem
    );
    content: "";
  }

  .cpu-stage > :last-child {
    justify-content: center !important;
    gap: 2rem !important;
  }
}
.stage-box {
  position: relative;
  min-height: 18rem;
  overflow: hidden;
  border-radius: 1.5rem;
  background: radial-gradient(
    120% 90% at 50% 20%,
    color-mix(in srgb, var(--color-building-os) 10%, var(--color-card)),
    color-mix(in srgb, var(--color-building-os) 26%, var(--color-device))
  );
}

.stage-hud {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  padding: 0.625rem 0.75rem;
  background-color: color-mix(in srgb, var(--color-card) 82%, transparent);
  border-radius: 1.125rem;
  backdrop-filter: blur(10px);
}

.stage-hud__title {
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--color-ink-muted);
}

/* 기다린 시간과 대결 결과를 왼쪽에 쌓는다. 가운데에 두면 뒷줄 기계의 화면을 가린다. */
.stage-left {
  position: absolute;
  top: 0.875rem;
  left: 0.875rem;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  align-items: flex-start;
  width: min(17rem, 40%);
}

.stage-hud--waits {
  flex-direction: column;
  align-items: stretch;
  align-self: stretch;
}

.stage-hud--duel {
  position: absolute;
  top: 0.875rem;
  z-index: 1;
  right: 0.875rem;
}

.wait-bar {
  display: grid;
  grid-template-columns: 3rem minmax(0, 1fr) minmax(1.75rem, auto);
  gap: 0.5rem;
  align-items: center;
  font-size: 0.875rem;
  font-weight: 700;
}

.wait-bar__track {
  height: 0.75rem;
  overflow: hidden;
  background-color: var(--color-line);
  border-radius: 999px;
}

.wait-bar__fill {
  display: block;
  height: 100%;
  background-color: var(--color-building-lounge);
  border-radius: inherit;
  transition: width 0.3s ease;
}

.wait-bar__value {
  text-align: right;
}

/* 둘 다 같은 때 모두 끝나므로, 짧은 작업이 언제 끝났는지를 따로 보여 준다. */
.wait-bar__done {
  display: flex;
  grid-column: 2 / -1;
  gap: 0.25rem;
  align-items: center;
  margin-top: -0.25rem;
  color: var(--color-ink-muted);
}

.wait-bar__done i {
  width: 0.75rem;
  height: 0.75rem;
  background-color: var(--color-line);
  border-radius: 0.25rem;
  transition: background-color 0.3s ease;
}

.wait-bar__done i.is-done {
  background-color: var(--logo-green);
}

.wait-bar__done i:last-of-type {
  margin-right: 0.25rem;
}

.wait-note {
  font-size: 0.8125rem;
  color: var(--color-ink-muted);
}

.stage-chip {
  min-height: 2.5rem;
  padding: 0 0.875rem;
  font-weight: 700;
  color: var(--color-ink-strong);
  white-space: nowrap;
  background-color: var(--color-card);
  border: 0;
  border-radius: 0.875rem;
}

.stage-chip--on {
  color: var(--color-on-accent);
  background-color: var(--color-building-os);
}

.lab-tools {
  padding: 1rem;
}

.lab-tools__title {
  margin-bottom: 0.625rem;
  font-size: 1rem;
  font-weight: 700;
}

.lab-tools__grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.5rem;
}

.scenario-btn {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  align-items: center;
  justify-content: flex-end;
  padding: 0.75rem 0.25rem;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--color-ink-strong);
  word-break: keep-all;
  background-color: color-mix(in srgb, var(--color-building-os) 12%, var(--color-card));
  border: 0;
  border-radius: 1rem;
  transition: transform 0.15s ease;
}

.scenario-btn:hover:not(:disabled) {
  transform: translateY(-3px);
}

.scenario-btn:disabled {
  opacity: 0.45;
}

.scenario-btn__bars {
  display: flex;
  gap: 0.2rem;
  align-items: flex-end;
  height: 2.5rem;
}

.scenario-btn__bars > span {
  width: 0.55rem;
  min-height: 0.25rem;
  border-radius: 0.2rem;
}

/* 작업의 길이를 글자 대신 쌓인 높이로 보인다. 머리는 3D 무대의 캐릭터와 같은 모양이다. */
.throw-stack {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  height: 3rem;
}

.throw-stack::before {
  width: 1.5rem;
  height: 0.95rem;
  content: "";
  background:
    radial-gradient(circle at 33% 48%, var(--color-on-accent) 0 0.09rem, transparent 0.11rem),
    radial-gradient(circle at 67% 48%, var(--color-on-accent) 0 0.09rem, transparent 0.11rem),
    var(--color-building-os);
  border-radius: 0.35rem;
}

.throw-stack__work {
  width: 1.4rem;
  background: repeating-linear-gradient(
    0deg,
    color-mix(in srgb, var(--color-building-os) 55%, white) 0 0.14rem,
    var(--color-card) 0.14rem 0.17rem
  );
}

.job-list {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  padding: 0;
  margin: 0;
  list-style: none;
}

.job {
  display: grid;
  grid-template-columns: 2rem minmax(0, 1fr) 1.5rem 2.25rem;
  gap: 0.5rem;
  align-items: center;
}

.job__range {
  width: 100%;
  height: 1.25rem;
  appearance: none;
  background: linear-gradient(90deg, var(--proc-color) var(--fill), var(--color-line) var(--fill));
  border-radius: 999px;
}

.job__range::-webkit-slider-thumb {
  width: 1.5rem;
  height: 1.5rem;
  appearance: none;
  background-color: white;
  border: 0.3rem solid var(--proc-color);
  border-radius: 0.5rem;
}

.job__range::-moz-range-thumb {
  width: 1rem;
  height: 1rem;
  background-color: white;
  border: 0.3rem solid var(--proc-color);
  border-radius: 0.5rem;
}

.job__value {
  font-weight: 700;
  text-align: right;
}

.job__remove {
  height: 2.25rem;
  font-size: 1.25rem;
  color: var(--color-ink-muted);
  background: none;
  border: 0;
}

.numbers-toggle {
  padding: 0.75rem 1rem;
  font-weight: 600;
  color: var(--color-ink-muted);
  cursor: pointer;
}

.stage-result {
  padding: 0.75rem 1.25rem;
  margin: 0;
  font-size: 1.125rem;
  font-weight: 800;
  color: var(--color-on-accent);
  white-space: nowrap;
  background-color: var(--color-building-hall);
  border-radius: 999px;
  box-shadow: var(--card-shadow);
  transform-origin: left center;
}

.stage-pop-enter-active {
  transition:
    transform 0.45s cubic-bezier(0.2, 1.6, 0.4, 1),
    opacity 0.2s ease;
}

.stage-pop-enter-from {
  opacity: 0;
  transform: scale(0.6);
}

.proc-row {
  border-left: 0.35rem solid var(--proc-color);
  border-radius: 0.5rem;
}
</style>
