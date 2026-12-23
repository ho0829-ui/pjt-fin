<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRouter } from "vue-router";

import type { CampusMapBuilding } from "@/api/campus";
import type { GbEvent } from "@/api/goldenBell";
import BuildingScene from "@/components/BuildingScene.vue";
import { placeholderCheckFor } from "@/router/readiness";

import { BUILDING_SLUGS, type BuildingSlug } from "@/styles/tokens";

import { buildingDescription } from "./buildingInfo";
import { buildingStatusLabel, resolveBuildingColorToken } from "./buildingMeta";
import { buildingTarget } from "./buildingTarget";
import type { LabSummary } from "./campusGuide";

interface Props {
  buildings: readonly CampusMapBuilding[];
  events?: readonly GbEvent[];
  labSummaries?: Readonly<Record<string, LabSummary>>;
}

const props = withDefaults(defineProps<Props>(), {
  events: () => [],
  labSummaries: () => ({}),
});

const emit = defineEmits<{
  notice: [message: string];
  /** 목록에서 가리킨 건물의 map_slot (지도에서 함께 강조) */
  hover: [slot: string | null];
}>();

const isPlaceholder = placeholderCheckFor(useRouter());

/** 상태 칸에는 알아야 할 것만 쓴다: 닫혀 있으면 상태, 연구동이면 실험 수나 진행도 */
function metaLabel(building: CampusMapBuilding, summary: LabSummary | undefined): string | null {
  if (building.status !== "open") return buildingStatusLabel(building.status);
  if (!summary) return null;
  return summary.completed === null
    ? `실험 ${summary.total}개`
    : `${summary.completed} / ${summary.total} 완료`;
}

/** 지도 그림에 있는 건물이면 사진을, 아니면 건물 색만 보인다. */
function photoPlace(slug: string): BuildingSlug | null {
  return (BUILDING_SLUGS as readonly string[]).includes(slug) ? (slug as BuildingSlug) : null;
}

const groups = computed(() => {
  const items = props.buildings.map((building) => {
    const target = buildingTarget(building, props.events, undefined, isPlaceholder);
    return {
      building,
      target,
      linkProps: target.type === "link" ? { to: target.to } : { type: "button" },
      isOpen: building.status === "open",
      description: buildingDescription(building),
      meta: metaLabel(building, props.labSummaries[building.slug]),
      place: photoPlace(building.slug),
      accent: resolveBuildingColorToken(building.slug),
    };
  });
  return [
    { id: "lab", title: "연구동", lead: "실험하며 배우는 곳", kind: "lab" },
    { id: "facility", title: "시설", lead: "함께하고 기록하는 곳", kind: "facility" },
  ]
    .map((group) => ({
      ...group,
      items: items.filter((item) => (item.building.kind === "lab") === (group.kind === "lab")),
    }))
    .filter((group) => group.items.length > 0);
});

function handleClick(item: (typeof groups.value)[number]["items"][number]): void {
  if (item.target.type === "notice") emit("notice", item.target.message);
}
</script>

<template>
  <section
    class="building-directory w-100 px-3 px-md-4 py-4"
    aria-label="캠퍼스 건물 목록"
    data-testid="building-directory"
  >
    <div v-for="group in groups" :key="group.id" class="building-directory__group">
      <h2 class="section-title mb-3">
        {{ group.title }}
        <span class="small fw-normal text-ink-muted ms-1">{{ group.lead }}</span>
      </h2>
      <ul class="building-directory__grid list-unstyled mb-0">
        <li v-for="item in group.items" :key="item.building.id" data-testid="building-item">
          <component
            :is="item.target.type === 'link' ? RouterLink : 'button'"
            v-bind="item.linkProps"
            class="building-row touch-target w-100 h-100 text-decoration-none"
            :class="item.isOpen ? 'building-row--open' : 'building-row--inactive'"
            :style="{ '--row-accent': item.accent }"
            :data-enter-slot="item.target.type === 'link' ? item.building.map_slot : null"
            @click="handleClick(item)"
            @pointerenter="emit('hover', item.building.map_slot)"
            @pointerleave="emit('hover', null)"
            @focus="emit('hover', item.building.map_slot)"
            @blur="emit('hover', null)"
          >
            <span class="building-row__photo" aria-hidden="true">
              <BuildingScene v-if="item.place" :place="item.place" variant="thumb" />
            </span>
            <span class="feed__text">
              <span class="feed__title">{{ item.building.name }}</span>
              <span class="building-row__description small text-ink-muted">
                {{ item.description }}
              </span>
              <span v-if="item.meta" class="building-row__meta">{{ item.meta }}</span>
            </span>
          </component>
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.building-directory {
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
  max-width: 90rem;
}

.building-directory__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(18rem, 100%), 1fr));
  gap: 0.875rem;
}

.building-row {
  display: flex;
  gap: 1rem;
  align-items: center;
  justify-content: flex-start;
  padding: 0.75rem;
  color: var(--color-ink-strong);
  text-align: left;
  background-color: var(--color-card);
  border: 0;
  border-radius: 1.25rem;
  box-shadow: var(--card-shadow);
  transition: transform 140ms ease;
}

.building-row:hover {
  transform: translateY(-2px);
}

.building-row__photo {
  flex-shrink: 0;
  width: 5.5rem;
  height: 5.5rem;
  overflow: hidden;
  background-color: var(--row-accent);
  border-radius: 1rem;
}

.building-row--inactive .building-row__photo {
  filter: grayscale(0.8);
  opacity: 0.75;
}

.building-row__description {
  word-break: keep-all;
}

.building-row__meta {
  color: color-mix(in srgb, var(--row-accent) var(--accent-text-mix), var(--color-ink-strong));
  font-size: 0.8125rem;
  font-weight: 700;
}

.building-row:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

@media (prefers-reduced-motion: reduce) {
  .building-row {
    transition: none;
  }
}
</style>
