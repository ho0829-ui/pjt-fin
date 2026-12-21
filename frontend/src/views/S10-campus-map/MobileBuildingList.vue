<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRouter } from "vue-router";

import type { CampusMapBuilding } from "@/api/campus";
import type { GbEvent } from "@/api/goldenBell";
import { placeholderCheckFor } from "@/router/readiness";

import { buildingStatusLabel, resolveBuildingColorToken } from "./buildingMeta";
import { buildingTarget } from "./buildingTarget";

interface Props {
  buildings: readonly CampusMapBuilding[];
  events?: readonly GbEvent[];
}

const props = withDefaults(defineProps<Props>(), {
  events: () => [],
});

const emit = defineEmits<{
  notice: [message: string];
}>();

const isPlaceholder = placeholderCheckFor(useRouter());

const items = computed(() =>
  props.buildings.map((building) => ({
    building,
    target: buildingTarget(building, props.events, undefined, isPlaceholder),
    statusLabel: buildingStatusLabel(building.status),
    isOpen: building.status === "open",
    accent: resolveBuildingColorToken(building.slug),
  })),
);

function handleNotice(message: string): void {
  emit("notice", message);
}
</script>

<template>
  <section
    class="mobile-building-list d-md-none w-100 px-3 pt-3 pb-3"
    aria-label="캠퍼스 건물 목록"
    data-testid="mobile-building-list"
  >
    <h2 class="h6 fw-semibold text-ink-muted mb-2">캠퍼스 건물 목록</h2>
    <ul class="list-unstyled d-flex flex-column gap-2 mb-0">
      <li v-for="item in items" :key="item.building.id" data-testid="mobile-building-item">
        <RouterLink
          v-if="item.target.type === 'link'"
          :to="item.target.to"
          class="mobile-building-row touch-target w-100 text-decoration-none justify-content-between px-3 py-2"
          :class="item.isOpen ? 'mobile-building-row--open' : 'mobile-building-row--inactive'"
          :style="{ '--row-accent': item.accent }"
          :aria-label="`${item.building.name}, ${item.statusLabel}`"
        >
          <span class="d-flex align-items-center gap-2">
            <span class="mobile-building-row__dot" aria-hidden="true" />
            <span class="fw-semibold text-ink-strong">{{ item.building.name }}</span>
          </span>
          <span class="small text-ink-muted">{{ item.statusLabel }}</span>
        </RouterLink>
        <button
          v-else
          type="button"
          class="mobile-building-row touch-target w-100 justify-content-between px-3 py-2"
          :class="item.isOpen ? 'mobile-building-row--open' : 'mobile-building-row--inactive'"
          :style="{ '--row-accent': item.accent }"
          :aria-label="`${item.building.name}, ${item.statusLabel}`"
          @click="handleNotice(item.target.message)"
        >
          <span class="d-flex align-items-center gap-2">
            <span class="mobile-building-row__dot" aria-hidden="true" />
            <span class="fw-semibold text-ink-strong">{{ item.building.name }}</span>
          </span>
          <span class="small text-ink-muted">{{ item.statusLabel }}</span>
        </button>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.mobile-building-row {
  background-color: var(--color-card);
  border-width: 1px;
  border-color: var(--row-accent);
  border-radius: var(--panel-radius-sm);
  color: var(--color-ink-strong);
  text-align: left;
}

.mobile-building-row--open {
  border-style: solid;
}

.mobile-building-row--inactive {
  border-style: dashed;
  opacity: 0.82;
}

.mobile-building-row__dot {
  width: 0.55rem;
  height: 0.55rem;
  border-radius: 50%;
  background-color: var(--row-accent);
  flex-shrink: 0;
}
</style>
