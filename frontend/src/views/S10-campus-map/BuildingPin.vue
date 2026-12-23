<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRouter } from "vue-router";

import type { CampusMapBuilding } from "@/api/campus";
import type { GbEvent } from "@/api/goldenBell";
import { placeholderCheckFor } from "@/router/readiness";

import { buildingDescription } from "./buildingInfo";
import {
  buildingStatusBadge,
  buildingStatusLabel,
  resolveBuildingColorToken,
} from "./buildingMeta";
import { buildingTarget } from "./buildingTarget";
import type { MapSlotPosition } from "./mapSlots";

interface Props {
  building: CampusMapBuilding;
  position: MapSlotPosition;
  events?: readonly GbEvent[];
  /** 3D 건물이나 목록에서 같은 건물을 가리키는 중 */
  highlighted?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
  events: () => [],
  highlighted: false,
});

const emit = defineEmits<{
  notice: [message: string];
  hover: [slot: string | null];
}>();

const isPlaceholder = placeholderCheckFor(useRouter());
const target = computed(() =>
  buildingTarget(props.building, props.events, undefined, isPlaceholder),
);
const isOpen = computed(() => props.building.status === "open");
const badgeText = computed(() => buildingStatusBadge(props.building.status));
const ariaLabel = computed(
  () => `${props.building.name}, ${buildingStatusLabel(props.building.status)}`,
);

const descriptionId = computed(() => `campus-pin-desc-${props.building.id}`);

const wrapperStyle = computed(() => ({
  left: `${props.position.x}%`,
  top: `${props.position.y}%`,
  "--pin-accent": resolveBuildingColorToken(props.building.slug),
}));

function handleNoticeClick(): void {
  if (target.value.type === "notice") {
    emit("notice", target.value.message);
  }
}
</script>

<template>
  <div
    class="campus-pin-anchor position-absolute"
    :style="wrapperStyle"
    :data-slot="building.map_slot"
    :data-slug="building.slug"
    :data-status="building.status"
    data-testid="building-pin"
    @pointerenter="emit('hover', building.map_slot)"
    @pointerleave="emit('hover', null)"
    @focusin="emit('hover', building.map_slot)"
    @focusout="emit('hover', null)"
  >
    <RouterLink
      v-if="target.type === 'link'"
      :to="target.to"
      class="campus-pin touch-target text-decoration-none"
      :class="[
        isOpen ? 'campus-pin--open' : 'campus-pin--inactive',
        { 'campus-pin--highlighted': highlighted },
      ]"
      :aria-label="ariaLabel"
      :aria-describedby="descriptionId"
      :data-enter-slot="building.map_slot"
    >
      <span class="campus-pin__dot" aria-hidden="true" />
      <span class="campus-pin__text">
        <span class="campus-pin__name">{{ building.name }}</span>
        <span v-if="badgeText" class="campus-pin__badge">{{ badgeText }}</span>
      </span>
    </RouterLink>
    <button
      v-else
      type="button"
      class="campus-pin touch-target"
      :class="[
        isOpen ? 'campus-pin--open' : 'campus-pin--inactive',
        { 'campus-pin--highlighted': highlighted },
      ]"
      :aria-label="ariaLabel"
      :aria-describedby="descriptionId"
      @click="handleNoticeClick"
    >
      <span class="campus-pin__dot" aria-hidden="true" />
      <span class="campus-pin__text">
        <span class="campus-pin__name">{{ building.name }}</span>
        <span v-if="badgeText" class="campus-pin__badge">{{ badgeText }}</span>
      </span>
    </button>
    <span :id="descriptionId" class="visually-hidden">{{ buildingDescription(building) }}</span>
  </div>
</template>

<style scoped>
.campus-pin-anchor {
  transform: translate(-50%, -50%);
  z-index: 2;
}

.campus-pin-anchor:hover,
.campus-pin-anchor:focus-within {
  z-index: 5;
}

.campus-pin {
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  min-height: var(--touch-min);
  min-width: var(--touch-min);
  padding: 0.35rem 0.7rem;
  border-radius: var(--panel-radius-sm);
  border-width: 1.5px;
  border-color: var(--pin-accent);
  background-color: var(--panel-bg);
  color: var(--color-ink-strong);
  backdrop-filter: blur(8px);
  white-space: nowrap;
  cursor: pointer;
  text-align: left;
  transition:
    transform 140ms ease,
    box-shadow 140ms ease;
}

.campus-pin--open {
  border-style: solid;
}

.campus-pin--inactive {
  border-style: dashed;
  filter: saturate(0.45);
  opacity: 0.85;
}

.campus-pin:hover,
.campus-pin--highlighted {
  transform: scale(1.06);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--pin-accent) 45%, transparent);
}

.campus-pin:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.campus-pin__dot {
  width: 0.55rem;
  height: 0.55rem;
  border-radius: 50%;
  background-color: var(--pin-accent);
  flex-shrink: 0;
}

.campus-pin__text {
  display: flex;
  flex-direction: column;
  line-height: 1.2;
}

.campus-pin__name {
  font-family: var(--font-heading);
  font-size: 0.85rem;
  font-weight: 700;
  color: var(--color-ink-strong);
}

.campus-pin--inactive .campus-pin__name {
  font-weight: 600;
  color: var(--color-ink);
}

.campus-pin__badge {
  font-size: 0.7rem;
  color: var(--color-ink-muted);
}

@media (max-width: 767.98px) {
  .campus-pin {
    padding: 0;
    gap: 0;
    width: var(--touch-min);
    height: var(--touch-min);
    justify-content: center;
    background-color: transparent;
    border-color: transparent;
    backdrop-filter: none;
  }

  .campus-pin__dot {
    width: 0.9rem;
    height: 0.9rem;
    border: 2px solid var(--color-base);
    box-shadow: 0 0 0 1.5px var(--pin-accent);
  }

  /*
   * 공사·예정 원형 마커: 흐림(opacity·saturate)을 빼고
   * 바깥 밝은 링(+ 어두운 테두리) → 안쪽 점선 건물색 링 → 가운데 건물색 점 순서로 그린다.
   * 잔디·콘크리트·어두운 바탕 어디서나 링과 점선이 보이게 한다. 터치 영역(44px)은 그대로다.
   */
  .campus-pin--inactive {
    filter: none;
    opacity: 1;
  }

  .campus-pin--inactive .campus-pin__dot {
    width: 1.125rem;
    height: 1.125rem;
    border: 2px dashed var(--pin-accent);
    background: radial-gradient(
      circle,
      var(--pin-accent) 0 30%,
      var(--color-base) calc(30% + 0.5px) 100%
    );
    box-shadow:
      0 0 0 2px var(--color-ink-strong),
      0 0 0 3px var(--color-base);
  }

  .campus-pin__text {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .campus-pin {
    transition: none;
  }

  .campus-pin:hover,
  .campus-pin--highlighted {
    transform: none;
  }
}
</style>
