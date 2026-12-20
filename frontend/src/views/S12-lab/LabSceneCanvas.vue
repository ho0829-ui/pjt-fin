<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { MAX_BENCH_SLOTS } from "@/three/layout";
import type {
  ActiveQualityTier,
  LabBenchInput,
  LabSceneHandle,
  LabSceneStats,
} from "@/three/types";

const props = defineProps<{
  buildingName: string;
  theme?: string | null;
  benches: LabBenchInput[];
  highlightedSlug: string | null;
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
  contextLost: [];
  frame: [nowMs: number, stats: LabSceneStats];
  initError: [];
}>();

const canvasRef = ref<HTMLCanvasElement | null>(null);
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
    sceneHandle = createLabScene(canvas, {
      theme: props.theme,
      quality: props.quality,
      benches: props.benches,
      highlightedSlug: props.highlightedSlug,
      prefersReducedMotion: prefersReducedMotion(),
      onSelect: (slug) => emit("select", slug),
      onHover: (slug) => emit("hover", slug),
      onContextLost: () => emit("contextLost"),
      onFrame: (nowMs, stats) => {
        syncCanvasStats(nowMs, stats);
        emit("frame", nowMs, stats);
      },
    });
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
  </div>
</template>

<style scoped>
.lab-canvas-wrap {
  width: 100%;
  height: clamp(360px, 56vh, 560px);
  background-color: var(--color-device);
  border: 1px solid
    color-mix(in srgb, var(--lab-accent, var(--color-building-os)) 40%, var(--color-line));
  border-radius: var(--panel-radius);
  overflow: hidden;
}

.lab-canvas {
  touch-action: pan-y;
}
</style>
