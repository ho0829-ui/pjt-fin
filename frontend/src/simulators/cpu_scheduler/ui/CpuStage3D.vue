<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

import type { CpuSchedulerResult } from "@/simulators/cpu_scheduler";
import { detectDeviceQuality } from "@/three/quality";
import { readSavedViewMode } from "@/views/S12-lab/labHelpers";

import { type CpuStageHandle, createCpuStage } from "./createCpuStage";

/** 3D 스케줄링 무대의 캔버스. 3D를 못 쓰면 `unavailable`을 알려 평면 그림으로 돌아가게 한다. */
const props = defineProps<{
  lanes: readonly CpuSchedulerResult[];
  /** 간판에 적을 이름. 없으면 알고리즘 이름 */
  signs?: readonly string[];
  tick: number;
  playing: boolean;
  intervalMs: number;
}>();

const emit = defineEmits<{ unavailable: [] }>();

const canvasRef = ref<HTMLCanvasElement | null>(null);
let stage: CpuStageHandle | null = null;
let unmounted = false;

function push(): void {
  stage?.update({
    lanes: props.lanes,
    signs: props.signs,
    tick: props.tick,
    playing: props.playing,
    intervalMs: props.intervalMs,
  });
}

onMounted(async () => {
  try {
    const { quality } = await detectDeviceQuality({
      isMobile: false,
      userPref: readSavedViewMode(),
    });
    const canvas = canvasRef.value;
    if (unmounted || !canvas) return;
    if (quality === "2d") {
      emit("unavailable");
      return;
    }
    stage = createCpuStage(canvas, { quality, onLost: () => emit("unavailable") });
    push();
  } catch {
    if (!unmounted) emit("unavailable");
  }
});

watch(() => [props.lanes, props.signs, props.tick, props.playing, props.intervalMs], push, {
  flush: "sync",
});

onBeforeUnmount(() => {
  unmounted = true;
  stage?.dispose();
  stage = null;
});
</script>

<template>
  <canvas ref="canvasRef" class="cpu-canvas" aria-hidden="true" data-testid="cpu-canvas" />
</template>

<style scoped>
.cpu-canvas {
  position: absolute;
  inset: 0;
  display: block;
  width: 100%;
  height: 100%;
}
</style>
