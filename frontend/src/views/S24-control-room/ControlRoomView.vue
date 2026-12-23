<script setup lang="ts">
import { computed } from "vue";

import BuildingScene from "@/components/BuildingScene.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";

import CacheLab from "./CacheLab.vue";
import MetricChart from "./MetricChart.vue";
import { UNKNOWN, formatCount, formatP95, formatPercent, formatRps } from "./metricFormat";
import type { HistoryPoint } from "./metricHistory";
import { useControlRoom } from "./useControlRoom";

const auth = useAuthStore();
const {
  metrics,
  error,
  disconnected,
  points,
  offSpans,
  cacheEnabled,
  offLeftSec,
  refresh,
  applyToggle,
} = useControlRoom();

const canToggle = computed(
  () => auth.me?.role === "admin" && metrics.value?.cache.toggle_available === true,
);

const traffic = computed(() => {
  const now = metrics.value;
  if (!now) return [];
  // 접속자 수(`realtime.campus_online`)는 넣지 않는다. 지도가 아직 `/ws/campus/`에 연결하지 않아 언제나 0이다.
  return [
    { label: "요청 수", value: formatCount(now.traffic.requests, "번") },
    { label: "초당 요청", value: formatRps(now.traffic.rps) },
    { label: "응답 시간 p95", value: formatP95(now.traffic.p95_ms) },
    { label: "오류율", value: formatPercent(now.traffic.error_rate) },
  ];
});

const cacheText = computed(() => {
  if (cacheEnabled.value === null) return UNKNOWN;
  return cacheEnabled.value ? "켜짐" : "꺼짐";
});

const groups = computed(() => {
  const now = metrics.value;
  if (!now) return [];
  const { mode, tokens_today: tokens, budget_tokens: budget } = now.ai;
  return [
    {
      title: "서버",
      rows: [
        { label: "웹 (ASGI)", value: formatCount(now.servers.asgi, "대") },
        { label: "작업 (Celery)", value: formatCount(now.servers.celery_workers, "대") },
      ],
    },
    {
      title: "캐시",
      rows: [
        { label: "상태", value: cacheText.value },
        { label: "적중률", value: formatPercent(now.cache.hit_rate) },
      ],
    },
    {
      title: "AI",
      rows: [
        { label: "모드", value: mode === "live" ? "실제 AI" : "목업" },
        {
          label: "오늘 토큰",
          value:
            tokens === null || budget === null
              ? formatCount(tokens)
              : `${formatCount(tokens)} / ${formatCount(budget)}`,
        },
      ],
    },
    {
      title: "작업",
      rows: [
        { label: "대기", value: formatCount(now.queues?.pending ?? null, "개") },
        { label: "실패 (DLQ)", value: formatCount(now.queues?.dlq_total ?? null, "개") },
      ],
    },
  ];
});

function series(key: "p95" | "rps" | "hitRate") {
  return points.value.map((point: HistoryPoint) => ({ t: point.t, value: point[key] }));
}
const p95Points = computed(() => series("p95"));
const rpsPoints = computed(() => series("rps"));
const hitPoints = computed(() => series("hitRate"));

const hasOffBand = computed(() => {
  const first = points.value[0];
  return (
    first !== undefined && offSpans.value.some((span) => span.to === null || span.to > first.t)
  );
});
</script>

<template>
  <div class="page-shell control-room" data-testid="view-s24">
    <PageBar
      title="관제실"
      eyebrow="서비스가 지금 어떻게 돌아가는지 지켜보는 곳이에요."
      accent="var(--color-building-control-room)"
    />

    <BuildingScene place="control-room" />
    <div class="page-body page-body--scene d-flex flex-column gap-3">
      <Panel v-if="!metrics && error" data-testid="s24-error">
        <ErrorState :error="error" title="지표를 불러오지 못했어요" @retry="refresh" />
      </Panel>
      <Panel v-else-if="!metrics" data-testid="s24-loading">
        <LoadingState label="지표를 불러오는 중…" variant="skeleton" />
      </Panel>

      <template v-else>
        <div
          v-if="disconnected"
          class="alert alert-warning d-flex flex-wrap gap-2 align-items-center mb-0"
          role="status"
          data-testid="s24-disconnected"
        >
          <span class="flex-grow-1">
            <strong>연결이 끊겼어요.</strong> 마지막으로 받은 값이에요. 다시 연결되면 저절로
            이어져요.
          </span>
          <button type="button" class="btn btn-outline-light btn-sm" @click="refresh">
            지금 다시 시도
          </button>
        </div>

        <div class="monitor" :class="{ 'is-stale': disconnected }" data-testid="s24-metrics">
          <Panel as="section" aria-labelledby="s24-now-title" class="d-flex flex-column gap-3">
            <div class="d-flex flex-wrap gap-2 align-items-baseline justify-content-between">
              <h2 id="s24-now-title" class="section-title">지금 서비스</h2>
              <p class="monitor__note small text-ink-muted mb-0">
                최근 60초를 모은 값이에요. p95는 100번 중 95번이 이 시간 안에 끝났다는 뜻이에요.
              </p>
            </div>
            <dl class="metric-grid mb-0">
              <div v-for="item in traffic" :key="item.label" class="metric soft-box">
                <dt class="metric__label">{{ item.label }}</dt>
                <dd class="metric__value mb-0" :class="{ 'is-unknown': item.value === UNKNOWN }">
                  {{ item.value }}
                </dd>
              </div>
            </dl>
          </Panel>

          <div class="groups">
            <Panel v-for="group in groups" :key="group.title" as="section" class="group">
              <h3 class="group__title">{{ group.title }}</h3>
              <dl class="mb-0">
                <div v-for="row in group.rows" :key="row.label" class="group__row">
                  <dt>{{ row.label }}</dt>
                  <dd :class="{ 'is-unknown': row.value === UNKNOWN }">{{ row.value }}</dd>
                </div>
              </dl>
            </Panel>
          </div>
        </div>

        <CacheLab
          :cache-enabled="cacheEnabled"
          :off-left-sec="offLeftSec"
          :can-toggle="canToggle"
          :refresh="refresh"
          @toggled="applyToggle"
        />

        <section
          class="monitor"
          :class="{ 'is-stale': disconnected }"
          aria-labelledby="s24-charts-title"
        >
          <div class="d-flex flex-wrap gap-2 align-items-baseline justify-content-between">
            <h2 id="s24-charts-title" class="section-title">화면을 연 뒤의 변화</h2>
            <p v-if="hasOffBand" class="legend small mb-0" data-testid="s24-legend">
              <span class="legend__swatch" aria-hidden="true" />
              캐시를 끈 동안이에요. 60초를 모은 값이라 그래프는 조금 늦게 따라와요.
            </p>
          </div>
          <div class="charts">
            <MetricChart
              title="응답 시간 p95 (ms)"
              :points="p95Points"
              :off-spans="offSpans"
              :format="formatP95"
              :min-top="50"
            />
            <MetricChart
              title="캐시 적중률"
              :points="hitPoints"
              :off-spans="offSpans"
              :format="formatPercent"
              :format-axis="formatPercent"
              :min-top="1"
              :fixed-top="1"
            />
            <MetricChart
              title="초당 요청"
              :points="rpsPoints"
              :off-spans="offSpans"
              :format="formatRps"
              :min-top="1"
            />
          </div>
        </section>
      </template>
    </div>
  </div>
</template>

<style scoped>
.control-room {
  --accent: var(--color-building-control-room);
  /* 캐시를 끈 구간. 색을 못 가려도 빗금으로 알아본다. */
  --off-hatch: repeating-linear-gradient(
    -45deg,
    color-mix(in srgb, var(--color-building-hall) 45%, transparent) 0 2px,
    color-mix(in srgb, var(--color-building-hall) 14%, transparent) 2px 8px
  );
}

.control-room :deep(.chart__off),
.control-room :deep(.lab__swatch),
.legend__swatch {
  background: var(--off-hatch);
}

.monitor {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  transition: opacity 0.2s ease;
}

.monitor__note {
  word-break: keep-all;
}

.monitor.is-stale {
  opacity: 0.5;
}

.groups {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 13rem), 1fr));
  gap: 1rem;
}

.group {
  padding: 1rem 1.25rem !important;
}

.group__title {
  margin: 0 0 0.25rem;
  color: var(--color-ink-strong);
  font-family: var(--font-body);
  font-size: 1rem;
  font-weight: 800;
}

.group__row {
  display: flex;
  flex-wrap: wrap;
  gap: 0 0.75rem;
  justify-content: space-between;
  padding-block: 0.25rem;
}

.group__row > dt {
  color: var(--color-ink-muted);
  font-size: 0.875rem;
  font-weight: 600;
}

.group__row > dd {
  margin: 0;
  color: var(--color-ink-strong);
  font-weight: 700;
}

.group__row > dd.is-unknown {
  color: var(--color-ink-muted);
  font-weight: 600;
}

/* 좁은 화면에서도 두 칸씩 놓는다. */
.metric-grid {
  grid-template-columns: repeat(auto-fit, minmax(7.75rem, 1fr));
}

.metric__value {
  font-size: 1.5rem;
  white-space: nowrap;
}

.metric__value.is-unknown {
  color: var(--color-ink-muted);
  font-size: 1.125rem;
  line-height: 1.95rem;
}

.charts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 17rem), 1fr));
  gap: 1rem;
}

.legend {
  display: flex;
  gap: 0.5rem;
  align-items: center;
  color: var(--color-ink-muted);
  word-break: keep-all;
}

.legend__swatch {
  flex-shrink: 0;
  width: 1.25rem;
  height: 0.875rem;
  border-radius: 0.25rem;
}

@media (max-width: 575.98px) {
  .metric {
    padding: 0.75rem 1rem;
  }

  .metric__value {
    font-size: 1.25rem;
  }
}

@media (prefers-reduced-motion: reduce) {
  .monitor {
    transition: none;
  }
}
</style>
