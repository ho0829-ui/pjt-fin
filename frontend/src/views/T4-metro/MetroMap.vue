<script setup lang="ts">
import { computed } from "vue";

import type { MetroLayout, Station, StationStatus } from "./metroGraph";

const props = defineProps<{
  layout: MetroLayout;
  color: string;
  selected: string | null;
  status: ReadonlyMap<string, StationStatus>;
}>();

defineEmits<{ select: [slug: string] }>();

const ROW = 54;
const LANE = 22;
const LEFT = 14;

const STATUS_LABEL: Record<StationStatus, string> = {
  none: "",
  in_progress: "진행 중",
  completed: "완료",
};

const x = (lane: number): number => LEFT + lane * LANE;
const y = (row: number): number => row * ROW + ROW / 2;

const mapWidth = computed(() => x(props.layout.lanes - 1) + LEFT);
const mapHeight = computed(() => props.layout.stations.length * ROW);

/** 줄기는 곧게 내려가고, 지선은 줄기에서 둥글게 갈라진다. */
function track(station: Station): string | null {
  const { parent, lane, row } = station;
  if (!parent) return null;
  if (parent.lane === lane) return `M${x(lane)} ${y(parent.row)}V${y(row)}`;
  return `M${x(parent.lane)} ${y(row) - LANE}Q${x(parent.lane)} ${y(row)} ${x(lane)} ${y(row)}`;
}

function statusOf(station: Station): StationStatus {
  return props.status.get(station.concept.slug) ?? "none";
}

function transferText(station: Station): string {
  const [first, ...rest] = station.transfers;
  if (first === undefined) return "";
  return rest.length > 0 ? `환승: ${first} 외 ${rest.length}개` : `환승: ${first}`;
}
</script>

<template>
  <div class="metro" :style="{ '--line': color, '--map-width': `${mapWidth}px` }">
    <svg
      class="metro__tracks"
      :width="mapWidth"
      :height="mapHeight"
      :viewBox="`0 0 ${mapWidth} ${mapHeight}`"
      aria-hidden="true"
    >
      <template v-for="station in layout.stations" :key="station.concept.slug">
        <path v-if="track(station)" class="metro__track" :d="track(station) ?? ''" />
      </template>
      <g
        v-for="station in layout.stations"
        :key="station.concept.slug"
        :transform="`translate(${x(station.lane)} ${y(station.row)})`"
      >
        <circle
          v-if="station.concept.slug === selected"
          class="metro__halo"
          :r="station.transfers.length > 0 ? 14 : 12.5"
        />
        <circle
          class="metro__stop"
          :class="`metro__stop--${statusOf(station)}`"
          :r="station.transfers.length > 0 ? 9 : 7.5"
        />
        <path
          v-if="statusOf(station) === 'completed'"
          class="metro__check"
          d="m-3.200.2 2.200 2.300 4.200-4.700"
        />
        <circle v-else-if="statusOf(station) === 'in_progress'" class="metro__dot" r="3.500" />
      </g>
    </svg>

    <ol class="metro__stations">
      <li v-for="station in layout.stations" :key="station.concept.slug">
        <button
          type="button"
          class="metro__station"
          :class="{ 'metro__station--selected': station.concept.slug === selected }"
          :style="{ height: `${ROW}px`, paddingLeft: `${x(station.lane) + 20}px` }"
          :aria-pressed="station.concept.slug === selected"
          :data-station="station.concept.slug"
          :data-testid="`t4-station-${station.concept.slug}`"
          @click="$emit('select', station.concept.slug)"
        >
          <span class="metro__text">
            <span class="metro__name">{{ station.concept.name }}</span>
            <span v-if="transferText(station)" class="metro__sub">{{ transferText(station) }}</span>
          </span>
          <span v-if="statusOf(station) !== 'none'" class="metro__status">
            {{ STATUS_LABEL[statusOf(station)] }}
          </span>
        </button>
      </li>
    </ol>
  </div>
</template>

<style scoped>
.metro {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  background-color: var(--ios-card);
  border-radius: var(--ios-radius);
}

.metro__tracks {
  position: absolute;
  top: 0;
  left: 0;
  z-index: 1;
  pointer-events: none;
}

.metro__track {
  fill: none;
  stroke: var(--line);
  stroke-width: 6;
}

.metro__stop {
  fill: var(--ios-card);
  stroke: var(--line);
  stroke-width: 3.5;
}

.metro__stop--completed,
.metro__dot {
  fill: var(--line);
}

.metro__check {
  fill: none;
  stroke: var(--color-on-accent);
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.metro__halo {
  fill: var(--ios-tint);
}

.metro__stations {
  margin: 0;
  padding: 0;
  list-style: none;
}

.metro__station {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  width: 100%;
  padding-right: 0.9rem;
  color: var(--ios-label);
  text-align: left;
  background: none;
  border: 0;
  scroll-margin-top: 8rem;
}

.metro__station--selected {
  background-color: color-mix(in srgb, var(--ios-tint) 14%, transparent);
}

.metro__station:focus-visible {
  outline-offset: -3px;
}

.metro__text {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
}

.metro__name,
.metro__sub {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.metro__name {
  font-weight: 600;
  line-height: 1.3;
}

.metro__sub,
.metro__status {
  color: var(--ios-label-2);
  font-size: 0.75rem;
}

.metro__status {
  flex-shrink: 0;
}
</style>
