<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

import dayUrl from "@/assets/campus/campus-day-v1.webp";
import nightUrl from "@/assets/campus/campus-night-v1.webp";
import type { CampusSceneHandle } from "@/three/createCampusScene";
import { createFpsMonitor, detectDeviceQuality, type FpsMonitor } from "@/three/quality";
import { isMobileViewport, readSavedViewMode } from "@/views/S12-lab/labHelpers";

import type { CampusTime } from "./campusTime";

/**
 * 캠퍼스 풍경. 같은 시점에서 뽑은 그림을 먼저 보여 주고, 성능이 되는 데스크톱에서는
 * 그 위에 3D 장면을 겹친다. 3D를 못 여는 기기에서는 그림만으로 모든 기능을 쓴다.
 */
const props = defineProps<{
  time: CampusTime;
  /** 밝게 강조할 건물의 map_slot */
  highlightedSlot: string | null;
}>();

const emit = defineEmits<{
  hover: [slot: string | null];
  select: [slot: string];
}>();

const canvasRef = ref<HTMLCanvasElement | null>(null);
const canvasEnabled = ref(true);
const sceneReady = ref(false);
/** 밤 그림은 처음 필요할 때부터 받는다. */
const nightRequested = ref(props.time === "night");

let scene: CampusSceneHandle | null = null;
let fpsMonitor: FpsMonitor | null = null;
let unmounted = false;

function dropScene(): void {
  sceneReady.value = false;
  canvasEnabled.value = false;
  fpsMonitor = null;
  scene?.dispose();
  scene = null;
  emit("hover", null);
}

async function startScene(): Promise<void> {
  if (isMobileViewport()) return;
  const userPref = readSavedViewMode();
  const { quality } = await detectDeviceQuality({ isMobile: false, userPref });
  if (unmounted || quality === "2d" || quality === "low") return;

  const [{ createCampusScene }, { loadCampusModel, loadCampusNightTextures }] = await Promise.all([
    import("@/three/createCampusScene"),
    import("@/three/assets"),
  ]);
  const canvas = canvasRef.value;
  if (unmounted || !canvas) return;

  scene = createCampusScene(canvas, {
    quality,
    night: props.time === "night",
    prefersReducedMotion: window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false,
    loadModel: loadCampusModel,
    loadNightTextures: loadCampusNightTextures,
    onReady: () => {
      sceneReady.value = true;
    },
    onError: dropScene,
    onHover: (slot) => emit("hover", slot),
    onSelect: (slot) => emit("select", slot),
    onFrame: (nowMs) => fpsMonitor?.recordFrame(nowMs),
  });
  fpsMonitor = createFpsMonitor({
    isMobile: false,
    initialQuality: quality,
    onDowngrade: (next) => scene?.setQuality(next),
    onSuggest2D: dropScene,
  });
}

function handleVisibilityChange(): void {
  if (document.hidden) fpsMonitor?.reset();
}

onMounted(() => {
  document.addEventListener("visibilitychange", handleVisibilityChange);
  startScene().catch(dropScene);
});

onBeforeUnmount(() => {
  unmounted = true;
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  scene?.dispose();
  scene = null;
});

watch(
  () => props.time,
  (time) => {
    if (time === "night") nightRequested.value = true;
    scene?.setNight(time === "night");
  },
);
watch(
  () => props.highlightedSlot,
  (slot) => scene?.setHighlight(slot),
);

defineExpose({
  /** 건물로 다가간다. 3D가 아니면 바로 끝난다. */
  async flyTo(slot: string): Promise<void> {
    if (!sceneReady.value || !scene) return;
    // 탭이 숨겨져 프레임이 멈춰도 이동이 막히지 않게 상한을 둔다.
    await Promise.race([
      scene.flyTo(slot),
      new Promise<void>((resolve) => setTimeout(resolve, 1200)),
    ]);
  },
  resetView: () => scene?.resetView(),
});
</script>

<template>
  <div
    class="campus-scene"
    :class="`campus-scene--${time}`"
    :data-mode="sceneReady ? '3d' : 'image'"
    data-testid="campus-scene"
  >
    <div class="campus-scene__posters" :class="{ 'campus-scene__posters--hidden': sceneReady }">
      <img
        :src="dayUrl"
        alt=""
        draggable="false"
        class="campus-scene__layer"
        :class="{ 'campus-scene__layer--off': time !== 'day' }"
      />
      <img
        v-if="nightRequested"
        :src="nightUrl"
        alt=""
        draggable="false"
        class="campus-scene__layer"
        :class="{ 'campus-scene__layer--off': time !== 'night' }"
      />
    </div>
    <canvas
      v-if="canvasEnabled"
      ref="canvasRef"
      class="campus-scene__layer campus-scene__canvas"
      :class="{ 'campus-scene__layer--off': !sceneReady }"
      aria-hidden="true"
      data-testid="campus-canvas"
    />
  </div>
</template>

<style scoped>
.campus-scene {
  position: absolute;
  inset: 0;
  user-select: none;
  transition: background-color 400ms ease;
}

/* 모델 바깥 바탕. 그림과 캔버스는 투명해서 이 색이 비친다. */
.campus-scene--day {
  background-color: var(--color-ink);
}

.campus-scene--night {
  background-color: var(--color-line);
}

.campus-scene__posters--hidden {
  opacity: 0;
  transition: opacity 0s 400ms;
}

.campus-scene__layer {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
  transition: opacity 400ms ease;
}

.campus-scene__layer--off {
  opacity: 0;
}

.campus-scene__canvas.campus-scene__layer--off {
  pointer-events: none;
}

@media (prefers-reduced-motion: reduce) {
  .campus-scene,
  .campus-scene__posters--hidden,
  .campus-scene__layer {
    transition: none;
  }
}
</style>
