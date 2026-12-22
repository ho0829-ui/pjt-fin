<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref } from "vue";

import { getBuilding } from "@/api/buildings";
import type { ExperimentDetail } from "@/api/experiments";
import { useThemeStore } from "@/stores/theme";
import { createFpsMonitor, detectDeviceQuality, type FpsMonitor } from "@/three/quality";
import type { ActiveQualityTier, LabBenchInput } from "@/three/types";
import { isMobileViewport, readSavedViewMode } from "@/views/S12-lab/labHelpers";

/**
 * 실험 화면의 왼쪽 장면. 방금 들어온 연구실에서 이 실험의 실험대로 다가간다.
 * 3D를 쓸 수 없거나 사용자가 2D를 골랐으면 캠퍼스 그림을 보인다.
 */
const LabSceneCanvas = defineAsyncComponent(() => import("@/views/S12-lab/LabSceneCanvas.vue"));

const props = defineProps<{
  experiment: ExperimentDetail;
  /** 3D 연구실을 띄울지. 좁은 화면에서는 데이터를 아끼려고 그림만 보인다. */
  live: boolean;
}>();

const themeStore = useThemeStore();
const quality = ref<ActiveQualityTier | null>(null);
const theme = ref<string | null>(null);
const benches = ref<LabBenchInput[]>([]);
let monitor: FpsMonitor | null = null;
let unmounted = false;

const ready = computed(() => quality.value !== null && benches.value.length > 0);

function showPoster(): void {
  quality.value = null;
  monitor = null;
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
      onSuggest2D: showPoster,
    });
    quality.value = detected.quality;
  } catch {
    // 장면은 꾸밈이다. 불러오지 못하면 캠퍼스 그림을 그대로 둔다.
    showPoster();
  }
});

onBeforeUnmount(() => {
  unmounted = true;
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
      :highlighted-slug="null"
      :focus-slug="experiment.slug"
      :quality="quality"
      @frame="(now: number) => monitor?.recordFrame(now)"
      @context-lost="showPoster"
      @init-error="showPoster"
    />
    <ul
      v-if="experiment.concepts.length > 0"
      class="experiment-scene__pins list-unstyled mb-0"
      aria-label="이 실험에서 배우는 개념"
    >
      <li
        v-for="concept in experiment.concepts"
        :key="concept.id"
        class="experiment-scene__pin"
        data-testid="concept-chip"
      >
        {{ concept.name }}
      </li>
    </ul>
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

.experiment-scene__pins {
  position: absolute;
  right: 1.5rem;
  bottom: 1.5rem;
  left: 1.5rem;
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  pointer-events: none;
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
  border-radius: 999px;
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

  .experiment-scene__pins {
    position: static;
  }

  .experiment-scene__pin {
    min-height: 0;
    font-size: 0.875rem;
  }
}
</style>
