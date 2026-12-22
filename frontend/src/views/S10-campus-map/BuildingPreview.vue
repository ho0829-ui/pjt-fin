<script setup lang="ts">
import { computed } from "vue";

import type { CampusMapBuilding } from "@/api/campus";

import { buildingDescription } from "./buildingInfo";
import { buildingStatusLabel, resolveBuildingColorToken } from "./buildingMeta";
import type { LabSummary } from "./campusGuide";
import type { MapSlotPosition } from "./mapSlots";

/** 지도에서 가리킨 건물의 설명. 같은 내용을 건물 목록에서도 읽을 수 있어 보조 기술에는 숨긴다. */
const props = defineProps<{
  building: CampusMapBuilding;
  position: MapSlotPosition;
  summary?: LabSummary;
}>();

const style = computed(() => ({
  left: `${props.position.x}%`,
  top: `${props.position.y}%`,
  "--preview-accent": resolveBuildingColorToken(props.building.slug),
}));

/** 카드가 지도 밖으로 나가지 않는 쪽으로 편다. */
const placement = computed(() => ({
  "building-preview--below": props.position.y < 50,
  "building-preview--start": props.position.x < 25,
  "building-preview--end": props.position.x > 75,
}));
</script>

<template>
  <div
    class="building-preview panel p-3"
    :class="placement"
    :style="style"
    aria-hidden="true"
    data-testid="building-preview"
  >
    <div class="d-flex justify-content-between gap-3">
      <strong class="text-ink-strong">{{ building.name }}</strong>
      <span v-if="building.status !== 'open'" class="small text-ink-muted">
        {{ buildingStatusLabel(building.status) }}
      </span>
      <span v-else-if="summary" class="small text-ink">실험 {{ summary.total }}개</span>
    </div>
    <p class="small text-ink mb-0 mt-1">{{ buildingDescription(building) }}</p>
    <div v-if="summary && summary.completed !== null" class="mt-2 small text-ink">
      {{ summary.completed }} / {{ summary.total }} 완료
      <span class="building-preview__track">
        <span :style="{ width: `${(summary.completed / summary.total) * 100}%` }"></span>
      </span>
    </div>
  </div>
</template>

<style scoped>
.building-preview {
  word-break: keep-all;
  position: absolute;
  z-index: 6;
  width: 17rem;
  pointer-events: none;
  border-color: var(--preview-accent);
  transform: translate(-50%, calc(-100% - 2rem));
}

.building-preview--start {
  transform: translate(-3rem, calc(-100% - 2rem));
}

.building-preview--end {
  transform: translate(calc(-100% + 3rem), calc(-100% - 2rem));
}

.building-preview--below {
  transform: translate(-50%, 2rem);
}

.building-preview--below.building-preview--start {
  transform: translate(-3rem, 2rem);
}

.building-preview--below.building-preview--end {
  transform: translate(calc(-100% + 3rem), 2rem);
}

.building-preview__track {
  display: block;
  height: 0.375rem;
  margin-top: 0.25rem;
  overflow: hidden;
  background-color: var(--color-line);
  border-radius: 3px;
}

.building-preview__track span {
  display: block;
  height: 100%;
  background-color: var(--preview-accent);
}

@media (max-width: 767.98px) {
  .building-preview {
    display: none;
  }
}
</style>
