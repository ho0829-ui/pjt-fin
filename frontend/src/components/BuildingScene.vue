<script setup lang="ts">
import { computed } from "vue";

import dayUrl from "@/assets/campus/campus-day-v1.webp";
import nightUrl from "@/assets/campus/campus-night-v1.webp";
import { useThemeStore } from "@/stores/theme";
import type { BuildingSlug } from "@/styles/tokens";

/**
 * 캠퍼스 지도에서 한 건물 쪽을 확대한 그림. 꾸밈이므로 화면 낭독기에서는 숨긴다.
 * - scene: 넓은 화면은 왼쪽을 채우고(`.page-body--scene`과 함께 쓴다) 좁은 화면은 위쪽 띠가 된다.
 * - card·thumb: 부모 상자를 채운다. 카드 위 사진과 목록의 작은 사진에 쓴다.
 */
const props = withDefaults(
  defineProps<{ place: BuildingSlug; variant?: "scene" | "card" | "thumb" }>(),
  { variant: "scene" },
);
const themeStore = useThemeStore();

const imageStyle = computed(() => {
  const { x, y } = BUILDING_CENTERS[props.place];
  return {
    transform: `translate(${-x}%, ${-y}%)`,
    // 가운데에서 가까운 쪽 끝까지가 화면 절반보다 넓어야 띠가 비지 않는다.
    "--cover": 50 / Math.min(x, 100 - x),
  };
});
</script>

<script lang="ts">
/** campus-day-v1.webp에서 건물 가운데 위치(%). 그림을 바꾸면 다시 맞춘다. */
const BUILDING_CENTERS: Record<BuildingSlug, { x: number; y: number }> = {
  os: { x: 38, y: 30.5 },
  network: { x: 60, y: 32 },
  db: { x: 32, y: 65 },
  ds: { x: 65.8, y: 62.5 },
  arch: { x: 75, y: 33 },
  "control-room": { x: 50, y: 41 },
  hall: { x: 50, y: 64 },
  library: { x: 31.8, y: 48.5 },
  "interview-hall": { x: 77, y: 48 },
  "my-lab": { x: 42.2, y: 51 },
  lounge: { x: 57.3, y: 51 },
  conference: { x: 65.8, y: 48.5 },
};
</script>

<template>
  <div
    class="building-scene"
    :class="`building-scene--${variant}`"
    aria-hidden="true"
    data-testid="building-scene"
  >
    <img
      class="building-scene__image"
      :src="themeStore.theme === 'light' ? dayUrl : nightUrl"
      :style="imageStyle"
      alt=""
      :loading="variant === 'scene' ? 'eager' : 'lazy'"
    />
  </div>
</template>

<style scoped>
.building-scene {
  position: relative;
  flex-shrink: 0;
  overflow: hidden;
}

.building-scene--scene {
  height: clamp(8.5rem, 24vw, 14rem);
}

.building-scene--card,
.building-scene--thumb {
  width: 100%;
  height: 100%;
}

.building-scene__image {
  position: absolute;
  top: 53%;
  left: 50%;
  width: auto;
  max-width: none;
  height: 52rem;
}

.building-scene--scene .building-scene__image {
  /* 그림은 16:9 */
  width: max(calc(52rem * 16 / 9), calc(var(--cover) * 100%));
  height: auto;
}

.building-scene--card .building-scene__image {
  height: 44rem;
}

.building-scene--thumb .building-scene__image {
  height: 19rem;
}

@media (min-width: 1400px) {
  .building-scene--scene {
    position: fixed;
    /* 상단 줄 아래에서 시작한다. 스크롤하면 위에 붙는 PageBar가 그 자리를 덮는다. */
    top: 3.875rem;
    bottom: 0;
    left: 0;
    width: var(--scene-width);
    height: auto;
  }

  .building-scene--scene .building-scene__image {
    width: auto;
    height: 190%;
  }
}
</style>
