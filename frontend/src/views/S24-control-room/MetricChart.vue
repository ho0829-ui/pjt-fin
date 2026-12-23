<script setup lang="ts">
import { computed, ref } from "vue";

import Panel from "@/components/Panel.vue";

import { UNKNOWN } from "./metricFormat";
import {
  lineSegments,
  niceMax,
  timeDomain,
  timeRatio,
  type ChartPoint,
  type OffSpan,
} from "./metricHistory";

const props = defineProps<{
  title: string;
  points: readonly ChartPoint[];
  offSpans: readonly OffSpan[];
  format: (value: number | null) => string;
  /** 세로축 눈금의 글자. 값과 표기가 다를 때만 쓴다. */
  formatAxis?: (value: number) => string;
  /** 세로축 위쪽 끝의 최솟값 */
  minTop: number;
  /** 세로축 위쪽 끝을 이 값으로 고정한다(비율). */
  fixedTop?: number;
}>();

const timeFormat = new Intl.DateTimeFormat("ko-KR", { timeStyle: "medium" });

const domain = computed(() => timeDomain(props.points));
const top = computed(
  () =>
    props.fixedTop ??
    niceMax(
      props.points.map((point) => point.value),
      props.minTop,
    ),
);
const latest = computed(() => props.points[props.points.length - 1]?.value ?? null);

function x(t: number): number {
  return timeRatio(t, domain.value) * 100;
}
function y(value: number): number {
  return 100 - (Math.min(value, top.value) / top.value) * 100;
}

const lines = computed(() =>
  lineSegments(props.points).map((segment) => {
    // 이어질 점이 없는 값도 둥근 선 끝으로 점처럼 보이게 한다.
    const path = segment.map(({ t, value }) => `${x(t)} ${y(value)}`);
    if (path.length === 1) path.push(path[0]!);
    const from = x(segment[0]!.t);
    const to = x(segment[segment.length - 1]!.t);
    return { line: `M${path.join("L")}`, area: `M${from} 100L${path.join("L")}L${to} 100Z` };
  }),
);

const bands = computed(() => {
  const [from, to] = domain.value;
  return props.offSpans
    .filter((span) => span.from < to && (span.to === null || span.to > from))
    .map((span) => ({ left: x(span.from), right: 100 - x(span.to ?? to) }));
});

/** 점이 하나뿐이면 지금 높이에 점선을 그어 빈 칸으로 보이지 않게 한다. */
const guideY = computed(() =>
  props.points.length < 2 && latest.value !== null ? y(latest.value) : null,
);

const startLabel = computed(() => {
  if (props.points.length < 2) return "방금";
  const seconds = Math.round((domain.value[1] - domain.value[0]) / 1000);
  return seconds < 60 ? `${seconds}초 전` : `${Math.round(seconds / 60)}분 전`;
});

const summary = computed(() => {
  const values = props.points.flatMap((point) => (point.value === null ? [] : [point.value]));
  const now = `${props.title} 그래프. 지금 ${props.format(latest.value)}`;
  if (values.length < 2) return `${now}.`;
  return `${now}, 가장 낮을 때 ${props.format(Math.min(...values))}, 가장 높을 때 ${props.format(Math.max(...values))}.`;
});

const hovered = ref<{ point: ChartPoint; left: number } | null>(null);

function onPointerMove(event: PointerEvent): void {
  const box = (event.currentTarget as HTMLElement).getBoundingClientRect();
  if (box.width === 0) return;
  const at = ((event.clientX - box.left) / box.width) * 100;
  const point = props.points.reduce<ChartPoint | null>(
    (best, item) =>
      best === null || Math.abs(x(item.t) - at) < Math.abs(x(best.t) - at) ? item : best,
    null,
  );
  hovered.value = point && { point, left: x(point.t) };
}
</script>

<template>
  <Panel as="article" class="chart">
    <header class="chart__head">
      <h3 class="chart__title">{{ title }}</h3>
      <strong class="chart__now" :class="{ 'chart__now--unknown': latest === null }">{{
        format(latest)
      }}</strong>
    </header>

    <div class="chart__frame">
      <div class="chart__axis font-mono" aria-hidden="true">
        <span>{{ formatAxis ? formatAxis(top) : top }}</span>
        <span>0</span>
      </div>
      <div
        class="chart__plot"
        role="img"
        :aria-label="summary"
        @pointermove="onPointerMove"
        @pointerleave="hovered = null"
      >
        <span
          v-for="(band, index) in bands"
          :key="index"
          class="chart__off"
          :style="{ left: `${band.left}%`, right: `${band.right}%` }"
          data-testid="s24-off-band"
        />
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <line class="chart__grid" x1="0" x2="100" y1="50" y2="50" />
          <line
            v-if="guideY !== null"
            class="chart__guide"
            x1="0"
            x2="100"
            :y1="guideY"
            :y2="guideY"
          />
          <template v-for="(segment, index) in lines" :key="index">
            <path class="chart__area" :d="segment.area" />
            <path class="chart__line" :d="segment.line" data-testid="s24-line" />
          </template>
          <path
            v-if="latest !== null"
            class="chart__dot"
            :d="`M100 ${y(latest)}L100 ${y(latest)}`"
          />
        </svg>
        <template v-if="hovered">
          <span class="chart__cursor" :style="{ left: `${hovered.left}%` }" />
          <span
            class="chart__tip"
            :style="{ left: `${hovered.left}%`, translate: `${-hovered.left}% 0` }"
          >
            <strong>{{ format(hovered.point.value) }}</strong>
            <span>{{ timeFormat.format(hovered.point.t) }}</span>
          </span>
        </template>
        <p v-if="points.length > 0 && lines.length === 0" class="chart__empty">
          아직 {{ UNKNOWN }}
        </p>
      </div>
      <div class="chart__time" aria-hidden="true">
        <span>{{ startLabel }}</span>
        <span>지금</span>
      </div>
    </div>
  </Panel>
</template>

<style scoped>
.chart {
  --line-color: color-mix(
    in srgb,
    var(--accent) max(var(--accent-text-mix), 60%),
    var(--color-ink-strong)
  );

  display: flex;
  flex-direction: column;
  gap: 1rem;
  min-width: 0;
  padding: 1.25rem !important;
}

.chart__head {
  display: flex;
  flex-wrap: wrap;
  gap: 0 0.75rem;
  align-items: baseline;
  justify-content: space-between;
}

.chart__title {
  margin: 0;
  color: var(--color-ink-muted);
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
}

.chart__now {
  color: var(--color-ink-strong);
  font-size: 1.125rem;
}

.chart__now--unknown {
  color: var(--color-ink-muted);
}

.chart__frame {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.375rem 0.5rem;
}

.chart__axis,
.chart__time {
  display: flex;
  justify-content: space-between;
  color: var(--color-ink-subtle);
  font-size: 0.75rem;
  line-height: 1;
}

.chart__axis {
  flex-direction: column;
  min-width: 2.25rem;
  text-align: right;
}

.chart__time {
  grid-column: 2;
}

.chart__plot {
  position: relative;
  height: 8.5rem;
  border-bottom: 1px solid var(--color-line);
  touch-action: pan-y;
}

.chart__plot svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.chart__plot svg * {
  vector-effect: non-scaling-stroke;
}

.chart__grid {
  stroke: var(--color-line);
  stroke-width: 1;
  opacity: 0.6;
}

.chart__guide {
  stroke: var(--line-color);
  stroke-width: 2;
  stroke-dasharray: 2 6;
  stroke-linecap: round;
  opacity: 0.6;
}

.chart__area {
  fill: var(--line-color);
  opacity: 0.12;
}

.chart__line {
  fill: none;
  stroke: var(--line-color);
  stroke-width: 2.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.chart__dot {
  stroke: var(--line-color);
  stroke-width: 9;
  stroke-linecap: round;
}

.chart__off {
  position: absolute;
  top: 0;
  bottom: 0;
}

.chart__cursor {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 1px;
  background-color: var(--color-ink-subtle);
}

.chart__tip {
  position: absolute;
  bottom: calc(100% + 0.25rem);
  z-index: 1;
  display: flex;
  gap: 0.5rem;
  padding: 0.25rem 0.625rem;
  color: var(--color-ink);
  font-size: 0.75rem;
  white-space: nowrap;
  pointer-events: none;
  background-color: color-mix(in srgb, var(--color-ink-strong) 12%, var(--color-card));
  border-radius: 0.625rem;
}

.chart__empty {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  margin: 0;
  color: var(--color-ink-muted);
  font-size: 0.875rem;
}
</style>
