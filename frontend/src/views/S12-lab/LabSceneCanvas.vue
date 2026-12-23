<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { LoadingState } from "@/components/states";
import { hasLabModel, loadLabModel } from "@/three/assets";
import { MAX_BENCH_SLOTS } from "@/three/layout";
import type {
  ActiveQualityTier,
  LabBenchInput,
  LabModelState,
  LabSceneHandle,
  LabSceneOptions,
  LabSceneSpot,
  LabSceneSpotPosition,
  LabSceneStats,
} from "@/three/types";

const props = defineProps<{
  buildingName: string;
  theme?: string | null;
  benches: LabBenchInput[];
  highlightedSlug: string | null;
  /** 처음에 다가갈 실험대 */
  focusSlug?: string | null;
  /** 정하면 이 물체들만 누를 수 있고 select·hover가 spot id를 알린다 */
  spots?: LabSceneSpot[];
  /** 정하면 방의 물건이 이 순서대로 들어온다. stage는 처음에 이미 들어와 있는 수다. */
  roomStages?: LabSceneOptions["roomStages"];
  /** 지금 들어와 있어야 하는 수 */
  roomStage?: number;
  quality: ActiveQualityTier;
  loadSceneModule?: () => Promise<typeof import("@/three/createLabScene")>;
}>();

const placedBenchCount = computed(() => Math.min(props.benches.length, MAX_BENCH_SLOTS));
const canvasAriaLabel = computed(() => {
  if (props.benches.length > MAX_BENCH_SLOTS) {
    return `${props.buildingName} 3D 연구실, 실험대 ${placedBenchCount.value}개 (목록에는 ${props.benches.length}개)`;
  }
  return `${props.buildingName} 3D 연구실, 실험대 ${placedBenchCount.value}개`;
});

const emit = defineEmits<{
  select: [slug: string];
  hover: [slug: string | null];
  spotsMove: [positions: LabSceneSpotPosition[]];
  modelState: [state: LabModelState];
  contextLost: [];
  frame: [nowMs: number, stats: LabSceneStats];
  initError: [];
}>();

const canvasRef = ref<HTMLCanvasElement | null>(null);
const modelState = ref<LabModelState | null>(null);
let sceneHandle: LabSceneHandle | null = null;
let unmounted = false;
let lastDatasetUpdate = 0;

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function syncCanvasStats(nowMs: number, stats: LabSceneStats): void {
  const el = canvasRef.value;
  if (!el || nowMs - lastDatasetUpdate < 500) return;
  lastDatasetUpdate = nowMs;
  el.dataset.renderCalls = String(stats.calls);
  el.dataset.geometries = String(stats.geometries);
  el.dataset.textures = String(stats.textures);
  el.dataset.fps = String(stats.fps);
}

onMounted(async () => {
  const canvas = canvasRef.value;
  if (!canvas) return;
  try {
    // Three.js는 S12 3D 진입 시점에만 동적 import하여 첫 화면 번들에서 분리한다.
    const loadModule = props.loadSceneModule ?? (() => import("@/three/createLabScene"));
    const { createLabScene } = await loadModule();
    if (unmounted) return;
    const theme = props.theme;
    sceneHandle = createLabScene(canvas, {
      theme,
      quality: props.quality,
      benches: props.benches,
      highlightedSlug: props.highlightedSlug,
      focusSlug: props.focusSlug,
      spots: props.spots,
      roomStages: props.roomStages,
      onSpotsMove: (positions) => emit("spotsMove", positions),
      prefersReducedMotion: prefersReducedMotion(),
      loadModel: hasLabModel(theme) ? (renderer) => loadLabModel(theme, renderer) : undefined,
      onModelState: (state) => {
        modelState.value = state;
        emit("modelState", state);
      },
      onSelect: (slug) => emit("select", slug),
      onHover: (slug) => emit("hover", slug),
      onContextLost: () => emit("contextLost"),
      onFrame: (nowMs, stats) => {
        syncCanvasStats(nowMs, stats);
        emit("frame", nowMs, stats);
      },
    });
    if (props.roomStage !== undefined) sceneHandle.setRoomStage(props.roomStage);
  } catch {
    if (!unmounted) {
      emit("initError");
    }
  }
});

watch(
  () => props.benches,
  (next) => {
    sceneHandle?.setBenches(next);
  },
);

watch(
  () => props.highlightedSlug,
  (next) => {
    sceneHandle?.setHighlight(next);
  },
);

watch(
  () => props.spots,
  (next) => {
    if (next) sceneHandle?.setSpots(next);
  },
);

watch(
  () => props.roomStage,
  (next) => {
    if (next !== undefined) sceneHandle?.setRoomStage(next);
  },
);

watch(
  () => props.quality,
  (next) => {
    sceneHandle?.setQuality(next);
  },
);

onBeforeUnmount(() => {
  unmounted = true;
  if (sceneHandle) {
    sceneHandle.dispose();
    sceneHandle = null;
  }
});
</script>

<template>
  <div class="lab-canvas-wrap position-relative" data-testid="lab-3d-canvas-wrap">
    <canvas
      ref="canvasRef"
      class="lab-canvas d-block w-100 h-100"
      role="img"
      :aria-label="canvasAriaLabel"
      data-testid="lab-3d-canvas"
    />
    <LoadingState
      v-if="modelState === 'loading'"
      class="lab-canvas-loading position-absolute top-50 start-50 translate-middle"
      label="연구실 모델을 불러오는 중…"
      data-testid="lab-model-loading"
    />
  </div>
</template>

<style scoped>
.lab-canvas-wrap {
  width: 100%;
  height: clamp(260px, 75vw, 560px);
  background-color: var(--color-device);
  border-radius: 1.5rem;
  overflow: hidden;
}

.lab-canvas-loading {
  pointer-events: none;
}

.lab-canvas {
  touch-action: pan-y;
}
</style>
