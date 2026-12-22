<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { getBuilding } from "@/api/buildings";
import type { ExperimentDetail } from "@/api/experiments";
import { useThemeStore } from "@/stores/theme";
import { hasLabModel } from "@/three/assets";
import { assignModelNodes } from "@/three/layout";
import { createFpsMonitor, detectDeviceQuality, type FpsMonitor } from "@/three/quality";
import { ROOM_STAGE_COUNT, ROOM_STAGES } from "@/three/roomStageData";
import type {
  ActiveQualityTier,
  LabBenchInput,
  LabSceneSpot,
  LabSceneSpotPosition,
} from "@/three/types";
import { isMobileViewport, readSavedViewMode } from "@/views/S12-lab/labHelpers";

/**
 * 실험 화면의 왼쪽 장면. 방금 들어온 연구실에서 이 실험의 실험대로 다가간다.
 * 실험대를 누르면 다음 단계로, 로봇을 누르면 조교로, 개념 이름표를 누르면 그 설명으로 간다.
 * 3D를 쓸 수 없거나 사용자가 2D를 골랐으면 캠퍼스 그림 위에 같은 버튼을 둔다.
 */
const LabSceneCanvas = defineAsyncComponent(() => import("@/views/S12-lab/LabSceneCanvas.vue"));

const props = defineProps<{
  experiment: ExperimentDetail;
  /** 3D 연구실을 띄울지. 좁은 화면에서는 데이터를 아끼려고 그림만 보인다. */
  live: boolean;
  /** 실험대를 누르면 할 일. 없으면(설명 단계가 아니면) 실험대와 개념 이름표를 누를 수 없다. */
  startLabel?: string | null;
  /** 학습 진도에 맞는 방의 단계. 물건이 이만큼 들어와 있다. */
  roomStage: number;
  /** 전체 화면으로 학습하는 동안에는 장면이 가려져 있다. */
  covered?: boolean;
}>();

/** 화면에 보여 준 단계. 장면이 사라졌다 다시 떠도 그 뒤에 들어온 것만 새로 보여 준다. */
const shownStage = defineModel<number>("shownStage", { required: true });

const emit = defineEmits<{
  start: [];
  ask: [];
  concept: [name: string];
}>();

const themeStore = useThemeStore();
const quality = ref<ActiveQualityTier | null>(null);
const theme = ref<string | null>(null);
const benches = ref<LabBenchInput[]>([]);
let monitor: FpsMonitor | null = null;
let unmounted = false;

const spots = computed<LabSceneSpot[]>(() => [
  ...(props.startLabel ? [{ id: "start", benchSlug: props.experiment.slug }] : []),
  { id: "ask", node: "AiNpc" },
]);
const positions = ref<LabSceneSpotPosition[]>([]);
/** 이름표나 물체를 가리키면 둘을 함께 강조한다. */
const hovered = ref<string | null>(null);

/** 두 이름표가 겹치면 위쪽 것을 더 올린다. 이름표 하나는 대략 140×44px이다. */
const LABEL_WIDTH = 150;
const LABEL_HEIGHT = 54;
const placed = computed<LabSceneSpotPosition[]>(() => {
  const [upper, lower] = [...positions.value].sort((a, b) => a.y - b.y);
  if (!upper || !lower) return positions.value;
  const overlaps =
    Math.abs(upper.x - lower.x) < LABEL_WIDTH && Math.abs(upper.y - lower.y) < LABEL_HEIGHT;
  return overlaps ? [{ ...upper, y: lower.y - LABEL_HEIGHT }, lower] : positions.value;
});

const actions = computed(() =>
  spots.value.map(({ id }) => ({
    id,
    label: id === "start" ? (props.startLabel ?? "") : "조교에게 묻기",
    position: ready.value ? (placed.value.find((item) => item.id === id) ?? null) : null,
  })),
);
const placedActions = computed(() => actions.value.filter(({ position }) => position !== null));
/** 장면에 자리가 없는 버튼은 아래 줄에 둔다. 좁은 화면에는 같은 버튼이 이미 아래에 있다. */
const looseActions = computed(() =>
  props.live ? actions.value.filter(({ position }) => position === null) : [],
);

// --- 진도에 따라 채워지는 방 ---
const stages = computed(() => (hasLabModel(theme.value) ? ROOM_STAGES[theme.value] : null));
const modelReady = ref(false);
const initialStages = computed(() =>
  stages.value ? { stages: stages.value, stage: shownStage.value } : undefined,
);
const ownNode = computed(
  () =>
    assignModelNodes(benches.value).find(({ bench }) => bench.slug === props.experiment.slug)?.node,
);
const arrival = ref("");
let arrivalTimer: ReturnType<typeof setTimeout> | null = null;

watch([modelReady, () => props.roomStage, () => props.covered], ([isReady, stage, covered]) => {
  // 가려져 있는 동안 들어온 것은 다시 보일 때 알린다.
  if (!isReady || covered || !stages.value || stage === shownStage.value) return;
  const names = stages.value
    .slice(shownStage.value, stage)
    // 이 실험을 맡은 물체는 처음부터 있었으므로 새로 들어왔다고 하지 않는다.
    .filter(
      ({ props: hasProps, nodes = [] }) => hasProps || nodes.some((node) => node !== ownNode.value),
    )
    .map(({ label }) => label);
  shownStage.value = stage;
  if (names.length === 0) return;
  arrival.value =
    stage >= ROOM_STAGE_COUNT
      ? "연구실을 완성했어요!"
      : `새로 들어왔어요: ${[...new Set(names)].join(", ")}`;
  if (arrivalTimer) clearTimeout(arrivalTimer);
  arrivalTimer = setTimeout(() => (arrival.value = ""), 4000);
});

function run(id: string): void {
  if (id === "start") emit("start");
  else if (id === "ask") emit("ask");
}

const ready = computed(() => quality.value !== null && benches.value.length > 0);

function showPoster(): void {
  quality.value = null;
  monitor = null;
  positions.value = [];
  modelReady.value = false;
}

function handleVisibilityChange(): void {
  if (document.hidden) monitor?.reset();
}

onMounted(async () => {
  if (!props.live) return;
  document.addEventListener("visibilitychange", handleVisibilityChange);
  try {
    const isMobile = isMobileViewport();
    const detected = await detectDeviceQuality({ isMobile, userPref: readSavedViewMode() });
    if (unmounted || detected.quality === "2d") return;
    const building = await getBuilding(props.experiment.building_slug);
    if (unmounted) return;
    theme.value = building.theme ?? null;
    benches.value = building.experiments.map((exp) => ({
      slug: exp.slug,
      title: exp.title,
      type_key: exp.type_key,
      is_flagship: Boolean(exp.is_flagship),
      status: "not_started",
    }));
    monitor = createFpsMonitor({
      isMobile,
      initialQuality: detected.quality,
      onDowngrade: (next) => {
        quality.value = next;
      },
      // 가장 낮은 품질에서도 느리면 그대로 계속 그린다. 그림으로 바꾸면 새로고침해야 돌아온다.
      onSuggest2D: () => {},
    });
    quality.value = detected.quality;
  } catch {
    // 장면은 꾸밈이다. 불러오지 못하면 캠퍼스 그림을 그대로 둔다.
    showPoster();
  }
});

onBeforeUnmount(() => {
  unmounted = true;
  if (arrivalTimer) clearTimeout(arrivalTimer);
  document.removeEventListener("visibilitychange", handleVisibilityChange);
});
</script>

<template>
  <div class="experiment-scene" :class="{ 'campus-backdrop': !ready }" data-testid="s13-scene">
    <LabSceneCanvas
      v-if="ready && quality"
      :key="themeStore.theme"
      class="experiment-scene__canvas"
      :building-name="experiment.building_name"
      :theme="theme"
      :benches="benches"
      :highlighted-slug="hovered"
      :focus-slug="experiment.slug"
      :spots="spots"
      :room-stages="initialStages"
      :room-stage="covered ? shownStage : roomStage"
      :quality="quality"
      @select="run"
      @hover="hovered = $event"
      @spots-move="positions = $event"
      @model-state="modelReady = $event === 'ready'"
      @frame="(now: number) => monitor?.recordFrame(now)"
      @context-lost="showPoster"
      @init-error="showPoster"
    />
    <div v-if="modelReady && stages" class="room-progress" data-testid="room-progress">
      <span class="room-progress__label">
        연구실 완성도 <strong>{{ roomStage }} / {{ ROOM_STAGE_COUNT }}</strong>
      </span>
      <span class="room-progress__track" aria-hidden="true">
        <span
          v-for="step in ROOM_STAGE_COUNT"
          :key="step"
          class="room-progress__step"
          :class="{ 'is-filled': step <= roomStage }"
        ></span>
      </span>
      <span class="room-progress__arrival" role="status">{{ arrival }}</span>
    </div>

    <button
      v-for="action in placedActions"
      :key="action.id"
      type="button"
      class="scene-spot"
      :class="[`scene-spot--${action.id}`, { 'is-hovered': hovered === action.id }]"
      :style="{ '--x': `${action.position?.x}px`, '--y': `${action.position?.y}px` }"
      :data-testid="`scene-spot-${action.id}`"
      @pointerenter="hovered = action.id"
      @pointerleave="hovered = null"
      @focus="hovered = action.id"
      @blur="hovered = null"
      @click="run(action.id)"
    >
      {{ action.label }}
    </button>

    <div class="experiment-scene__dock">
      <div v-if="looseActions.length > 0" class="experiment-scene__actions">
        <button
          v-for="action in looseActions"
          :key="action.id"
          type="button"
          class="btn scene-action"
          :class="`scene-action--${action.id}`"
          :data-testid="`scene-action-${action.id}`"
          @click="run(action.id)"
        >
          {{ action.label }}
        </button>
      </div>
      <ul
        v-if="experiment.concepts.length > 0"
        class="experiment-scene__pins list-unstyled mb-0"
        aria-label="이 실험에서 배우는 개념"
      >
        <li v-for="concept in experiment.concepts" :key="concept.id">
          <component
            :is="startLabel ? 'button' : 'span'"
            :type="startLabel ? 'button' : undefined"
            class="experiment-scene__pin"
            :title="startLabel ? '눌러서 설명 보기' : undefined"
            data-testid="concept-chip"
            @click="startLabel && emit('concept', concept.name)"
          >
            {{ concept.name }}
          </component>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.experiment-scene {
  position: relative;
  min-width: 0;
  overflow: hidden;
}

.experiment-scene :deep(.experiment-scene__canvas) {
  height: 100%;
  border: 0;
  border-radius: 0;
}

.experiment-scene__dock {
  position: absolute;
  right: 1.5rem;
  bottom: 1.5rem;
  left: 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  /* 이름표 사이로는 장면을 끌어 돌릴 수 있게 둔다. */
  pointer-events: none;
}

.experiment-scene__pins,
.experiment-scene__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.room-progress {
  position: absolute;
  top: 1rem;
  left: 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  min-width: 13rem;
  padding: 0.75rem 1rem;
  color: var(--color-ink);
  font-size: 0.875rem;
  background-color: var(--color-card);
  border-radius: 1rem;
  pointer-events: none;
}

.room-progress__label {
  display: flex;
  justify-content: space-between;
}

.room-progress__label strong {
  color: var(--color-ink-strong);
}

.room-progress__track {
  display: flex;
  gap: 0.25rem;
}

.room-progress__step {
  flex: 1 1 0;
  height: 0.375rem;
  background-color: var(--color-line);
  border-radius: 999px;
  transition: background-color 400ms ease;
}

.room-progress__step.is-filled {
  background-color: var(--exp-accent);
}

.room-progress__arrival {
  color: var(--color-ink-strong);
  font-weight: 700;
}

.room-progress__arrival:empty {
  display: none;
}

/* 누를 수 있는 물체 위에 뜨는 이름표. 가장자리에서 잘리지 않게 안쪽으로 민다. */
.scene-spot {
  position: absolute;
  top: clamp(3.75rem, var(--y), 100%);
  left: clamp(6rem, var(--x), 100% - 6rem);
  min-height: var(--touch-min);
  padding: 0.4rem 1rem;
  color: var(--color-ink-strong);
  font-size: 0.9375rem;
  font-weight: 700;
  white-space: nowrap;
  background-color: var(--color-card);
  border: 2px solid var(--exp-accent);
  border-radius: 999px;
  box-shadow: 0 6px 18px color-mix(in srgb, black 35%, transparent);
  transform: translate(-50%, calc(-100% - 0.625rem));
  transition: background-color 120ms ease;
}

.scene-spot::after {
  position: absolute;
  bottom: -0.5rem;
  left: 50%;
  width: 0.75rem;
  height: 0.75rem;
  background-color: inherit;
  border: solid var(--exp-accent);
  border-width: 0 2px 2px 0;
  transform: translateX(-50%) rotate(45deg);
  content: "";
}

.scene-spot--start,
.scene-action--start {
  color: var(--color-on-accent);
  background-color: var(--exp-accent);
}

.scene-spot.is-hovered,
.scene-spot:hover {
  background-color: color-mix(in srgb, var(--exp-accent) 30%, var(--color-card));
}

.scene-spot--start.is-hovered,
.scene-spot--start:hover,
.scene-action--start:hover {
  background-color: color-mix(in srgb, var(--exp-accent) 82%, var(--color-ink-strong));
}

.scene-action {
  font-weight: 700;
  pointer-events: auto;
}

.scene-action--ask {
  color: var(--color-ink-strong);
  background-color: var(--color-card);
  border: 2px solid var(--exp-accent);
}

/* 캠퍼스 지도의 건물 이름표와 같은 모양 */
.experiment-scene__pin {
  display: inline-flex;
  gap: 0.45rem;
  align-items: center;
  min-height: var(--touch-min);
  padding: 0.35rem 0.8rem;
  color: var(--color-ink-strong);
  font-size: 0.9375rem;
  font-weight: 700;
  background-color: var(--color-card);
  border: 0;
  border-radius: 999px;
}

button.experiment-scene__pin {
  pointer-events: auto;
}

button.experiment-scene__pin:hover {
  background-color: color-mix(in srgb, var(--exp-accent) 25%, var(--color-card));
}

.experiment-scene__pin::before {
  width: 0.55rem;
  height: 0.55rem;
  background-color: var(--exp-accent);
  border-radius: 50%;
  content: "";
}

@media (max-width: 991.98px) {
  .experiment-scene {
    display: flex;
    align-items: flex-end;
    min-height: 11rem;
    padding: 1rem;
  }

  .experiment-scene__dock {
    position: static;
  }

  .experiment-scene__pin {
    min-height: 0;
    font-size: 0.875rem;
  }
}
</style>
