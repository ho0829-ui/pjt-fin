<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { SIMULATORS, type SimulatorConfigInput } from "@/simulators";
import type {
  CpuAlgorithm,
  CpuSchedulerConfig,
  CpuSchedulerResult,
  CpuSchedulerState,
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

const props = withDefaults(
  defineProps<{
    initialConfig?: SimulatorConfigInput<"cpu_scheduler">;
    initialTick?: number;
    predictionSummary?: string | null;
  }>(),
  {
    initialConfig: undefined,
    initialTick: 0,
    predictionSummary: null,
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
const isFinished = computed(
  () => simulationResult.value !== null && currentTick.value >= simulationResult.value.makespan,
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

function emitActivity(): void {
  emit("activity", {
    tick: currentTick.value,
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
    if (currentTick.value < simulationResult.value.makespan) {
      currentTick.value += 1;
      emitActivity();
    }
    if (currentTick.value >= simulationResult.value.makespan) {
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
  if (currentTick.value >= simulationResult.value.makespan) {
    currentTick.value = 0;
  }
  playing.value = true;
  lastFrameTime = performance.now();
  rafId = requestAnimationFrame(tickLoop);
}

function stepForward(): void {
  if (!simulationResult.value) return;
  stopPlayback();
  if (currentTick.value < simulationResult.value.makespan) {
    currentTick.value += 1;
    emitActivity();
  }
}

function runToEnd(): void {
  if (!simulationResult.value) return;
  stopPlayback();
  currentTick.value = simulationResult.value.makespan;
  emitActivity();
}

function resetPlayback(): void {
  stopPlayback();
  currentTick.value = 0;
  emitActivity();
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
  return SIMULATORS.cpu_scheduler.toSimulatorState(simulationResult.value, currentTick.value);
}

watch(
  simulationResult,
  (res) => {
    if (!res) {
      emit("metricsChange", null);
      return;
    }
    if (currentTick.value > res.makespan) {
      currentTick.value = res.makespan;
    }
    emit("metricsChange", {
      avg_wait: res.avg_wait,
      avg_turnaround: res.avg_turnaround,
      context_switches: res.context_switches,
    });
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

      <!-- 장면: 준비 큐(컨베이어) → CPU 코어 + 시각/문맥 교환 -->
      <div v-if="simulationResult" class="scene-box sim-scene p-4" data-testid="cpu-scene">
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
      <div v-if="simulationResult" class="d-flex flex-column gap-2" data-testid="cpu-gantt">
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

      <!-- 요약 카드 + 비교 대상 -->
      <div v-if="simulationResult" class="row g-3">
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

        <div v-if="predictionSummary" class="col-12 col-md-4">
          <div class="summary-card p-3 h-100">
            <span class="small text-ink-muted d-block mb-1">내 예측 (② 단계)</span>
            <strong class="text-ink-strong">{{ predictionSummary }}</strong>
          </div>
        </div>

        <div :class="predictionSummary ? 'col-12 col-md-4' : 'col-12 col-md-8'">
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
        v-if="simulationResult && isFinished"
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
</style>
