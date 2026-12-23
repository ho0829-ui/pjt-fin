<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";

import {
  type CpuAlgorithm,
  type CpuSchedulerConfig,
  run,
  toSimulatorState,
} from "@/simulators/cpu_scheduler";
import {
  CPU_ALGORITHMS,
  ganttUpTo,
  processColorVar,
} from "@/simulators/cpu_scheduler/ui/cpuHelpers";
import { SHARED_SETUP_KEY } from "@/views/S13-experiment/sharedSetup";

const CpuStage3D = defineAsyncComponent(
  () => import("@/simulators/cpu_scheduler/ui/CpuStage3D.vue"),
);

/** 글에 첨부한 CPU 실험. 글 안에서 바로 돌아가고, 바꾸면 글쓴이의 설정과 나란히 견준다. */
const props = defineProps<{ config: CpuSchedulerConfig; slug: string }>();

const TICK_MS = 260;
const QUANTUM_MAX = 10;

const router = useRouter();
const rootRef = ref<HTMLElement | null>(null);
const algorithm = ref<CpuAlgorithm>(props.config.algorithm);
const quantum = ref(props.config.quantum);
const tick = ref(0);
const playing = ref(false);
const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
/** 3D를 못 쓰거나 폭이 좁으면 간트 막대만 보인다. */
const stage3D = ref(
  !reducedMotion &&
    typeof ResizeObserver !== "undefined" &&
    (window.matchMedia?.("(min-width: 768px)").matches ?? false),
);

const original = computed(() => run(props.config));
const mine = computed(() =>
  run({ ...props.config, algorithm: algorithm.value, quantum: quantum.value }),
);
const changed = computed(
  () =>
    algorithm.value !== props.config.algorithm ||
    (algorithm.value === "RR" && quantum.value !== props.config.quantum),
);
const nameOf = ({ algorithm: name, quantum: q }: CpuSchedulerConfig) =>
  name === "RR" ? `RR · 퀀텀 ${q}` : name;

/** 바꾸기 전에는 글쓴이의 줄 하나, 바꾸면 내 줄이 앞에 선다. */
const lanes = computed(() => {
  const theirs = { who: "글쓴이", result: original.value };
  return changed.value ? [{ who: "나", result: mine.value }, theirs] : [theirs];
});
const results = computed(() => lanes.value.map(({ result }) => result));
const signs = computed(() =>
  lanes.value.map(({ who, result }) => (changed.value ? who : result.config.algorithm)),
);
const end = computed(() => Math.max(...results.value.map(({ makespan }) => makespan)));
const finished = computed(() => tick.value >= end.value);
/** 무대에서 위에 보이는 줄부터 적는다. */
const rows = computed(() =>
  [...lanes.value].reverse().map(({ who, result }) => ({
    who,
    name: nameOf(result.config),
    average: result.avg_wait,
    switches: result.context_switches,
    segments: ganttUpTo(result, tick.value).map((segment) => ({
      key: `${segment.kind}-${segment.start}`,
      left: `${(segment.start / end.value) * 100}%`,
      width: `${((segment.end - segment.start) / end.value) * 100}%`,
      label: segment.kind === "run" ? segment.pid : "",
      color:
        segment.kind === "run"
          ? processColorVar(props.config.processes.findIndex(({ id }) => id === segment.pid))
          : null,
    })),
  })),
);
const verdict = computed(() => {
  if (!finished.value || !changed.value) return null;
  const gap = original.value.avg_wait - mine.value.avg_wait;
  if (Math.abs(gap) < 0.005) return "평균 대기 시간이 글쓴이와 같아요";
  return gap > 0
    ? `글쓴이보다 평균 ${gap.toFixed(2)}만큼 덜 기다렸어요!`
    : `글쓴이보다 평균 ${(-gap).toFixed(2)}만큼 더 기다렸어요`;
});

let timer: ReturnType<typeof setInterval> | null = null;

function stop(): void {
  playing.value = false;
  if (timer) clearInterval(timer);
  timer = null;
}

function play(): void {
  stop();
  if (reducedMotion) {
    tick.value = end.value;
    return;
  }
  if (finished.value) tick.value = 0;
  playing.value = true;
  timer = setInterval(() => {
    tick.value += 1;
    if (finished.value) stop();
  }, TICK_MS);
}

function replay(): void {
  tick.value = 0;
  play();
}

function reset(): void {
  algorithm.value = props.config.algorithm;
  quantum.value = props.config.quantum;
}

watch([algorithm, quantum], replay);

/** 글을 읽다가 실험이 보이면 저절로 한 번 돌아간다. */
let observer: IntersectionObserver | null = null;
onMounted(() => {
  if (typeof IntersectionObserver === "undefined" || !rootRef.value) return;
  observer = new IntersectionObserver(
    ([entry]) => {
      if (!entry?.isIntersecting) return;
      observer?.disconnect();
      play();
    },
    { threshold: 0.4 },
  );
  observer.observe(rootRef.value);
});
onBeforeUnmount(() => {
  stop();
  observer?.disconnect();
});

/** 지금 보고 있는 설정을 들고 실험실로 간다. */
function openInLab(): void {
  void router.push({
    path: `/experiments/${encodeURIComponent(props.slug)}`,
    state: { [SHARED_SETUP_KEY]: JSON.stringify(toSimulatorState(mine.value, 0)) },
  });
}
</script>

<template>
  <section ref="rootRef" class="shared" aria-label="글에 첨부한 실험" data-testid="shared-cpu">
    <div v-if="stage3D" class="shared__stage" :class="{ 'shared__stage--two': changed }">
      <CpuStage3D
        :lanes="results"
        :signs="signs"
        :tick="tick"
        :playing="playing"
        :interval-ms="TICK_MS"
        @unavailable="stage3D = false"
      />
      <Transition name="shared-pop">
        <p v-if="verdict" class="shared__verdict" role="status" data-testid="shared-verdict">
          {{ verdict }}
        </p>
      </Transition>
    </div>

    <div class="shared__body">
      <div v-for="row in rows" :key="row.who" class="shared__row" data-testid="shared-row">
        <span class="shared__who">
          <strong>{{ row.who }}</strong> {{ row.name }}
        </span>
        <span class="shared__gantt" aria-hidden="true">
          <i
            v-for="segment in row.segments"
            :key="segment.key"
            :class="{ 'is-gap': !segment.color }"
            :style="{
              left: segment.left,
              width: segment.width,
              backgroundColor: segment.color ?? undefined,
            }"
            >{{ segment.label }}</i
          >
        </span>
        <span class="shared__score">
          평균 대기 <strong>{{ finished ? row.average.toFixed(2) : "…" }}</strong>
          <small>교환 {{ row.switches }}회</small>
        </span>
      </div>
      <p v-if="!stage3D && verdict" class="fw-bold mb-0" role="status">{{ verdict }}</p>

      <div class="shared__controls">
        <span class="fw-bold">바꿔 보기</span>
        <div class="segment" role="group" aria-label="알고리즘">
          <button
            v-for="name in CPU_ALGORITHMS"
            :key="name"
            type="button"
            :class="{ 'is-active': algorithm === name }"
            :aria-pressed="algorithm === name"
            :data-testid="`shared-algo-${name}`"
            @click="algorithm = name"
          >
            {{ name }}
          </button>
        </div>
        <label v-if="algorithm === 'RR'" class="shared__quantum">
          퀀텀
          <input
            v-model.number="quantum"
            type="range"
            min="1"
            :max="Math.max(QUANTUM_MAX, config.quantum)"
            data-testid="shared-quantum"
          />
          <strong>{{ quantum }}</strong>
        </label>
        <span v-if="config.context_switch > 0" class="small text-ink-muted">
          작업을 바꿀 때마다 {{ config.context_switch }}칸
        </span>
        <span class="shared__actions">
          <button
            v-if="changed"
            type="button"
            class="btn btn-outline-light btn-sm touch-btn"
            data-testid="shared-reset"
            @click="reset"
          >
            처음대로
          </button>
          <button
            type="button"
            class="btn btn-outline-light btn-sm touch-btn"
            data-testid="shared-replay"
            @click="replay"
          >
            다시 보기
          </button>
          <button
            type="button"
            class="btn btn-light btn-sm touch-btn"
            data-testid="shared-open"
            @click="openInLab"
          >
            실험실에서 이어 하기
          </button>
        </span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.shared {
  overflow: hidden;
  background-color: var(--fill);
  border-radius: 1.5rem;
}

.shared__stage {
  position: relative;
  height: clamp(13rem, 30vh, 19rem);
  background: radial-gradient(
    120% 90% at 50% 20%,
    color-mix(in srgb, var(--color-building-os) 10%, var(--color-card)),
    color-mix(in srgb, var(--color-building-os) 26%, var(--color-device))
  );
}

.shared__stage--two {
  height: clamp(18rem, 44vh, 27rem);
}

.shared__verdict {
  position: absolute;
  top: 1rem;
  left: 1rem;
  padding: 0.625rem 1.25rem;
  margin: 0;
  color: var(--color-on-accent);
  font-size: 1.125rem;
  font-weight: 800;
  white-space: nowrap;
  background-color: var(--color-building-os);
  border-radius: 999px;
}

.shared__body {
  display: grid;
  gap: 0.75rem;
  padding: 1rem 1.25rem 1.25rem;
}

.shared__row {
  display: grid;
  grid-template-columns: 11rem 1fr 11rem;
  gap: 0.75rem;
  align-items: center;
}

.shared__gantt {
  position: relative;
  height: 1.75rem;
  overflow: hidden;
  background-color: color-mix(in srgb, var(--color-ink-strong) 8%, transparent);
  border-radius: 0.5rem;
}

.shared__gantt i {
  position: absolute;
  top: 0;
  bottom: 0;
  display: grid;
  place-items: center;
  overflow: hidden;
  color: var(--color-on-accent);
  font-size: 0.75rem;
  font-style: normal;
  font-weight: 700;
}

.shared__gantt .is-gap {
  background: repeating-linear-gradient(
    45deg,
    transparent 0 3px,
    color-mix(in srgb, var(--color-ink-strong) 35%, transparent) 3px 5px
  );
}

.shared__score {
  text-align: right;
}

.shared__score small {
  margin-left: 0.5rem;
  color: var(--color-ink-muted);
}

.shared__controls {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem 1rem;
  align-items: center;
}

.shared__quantum {
  display: inline-flex;
  gap: 0.5rem;
  align-items: center;
}

.shared__quantum input {
  accent-color: var(--color-building-os);
}

.shared__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-left: auto;
}

@media (max-width: 767.98px) {
  .shared__row {
    grid-template-columns: 1fr auto;
  }

  .shared__gantt {
    grid-row: 2;
    grid-column: 1 / -1;
  }

  .shared__actions {
    margin-left: 0;
  }
}

.shared-pop-enter-active {
  transition:
    opacity 300ms ease,
    transform 400ms cubic-bezier(0.2, 1.4, 0.4, 1);
}

.shared-pop-enter-from {
  opacity: 0;
  transform: translateY(1rem);
}
</style>
