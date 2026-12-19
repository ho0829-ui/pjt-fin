<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import {
  clampRecommendationLimit,
  getRecommendations,
  recordRecommendationClick,
  type RecommendationContext,
  type RecommendationItem,
} from "@/api/recommendations";
import { EmptyState, ErrorState } from "@/components/states";
import { BUILDING_SLUGS, buildingColorVar, type BuildingSlug } from "@/styles/tokens";

const props = withDefaults(
  defineProps<{
    context: RecommendationContext;
    experiment?: string;
    post?: number;
    limit?: number;
    title?: string;
  }>(),
  {
    experiment: undefined,
    post: undefined,
    limit: 6,
    title: "다음 실험 추천",
  },
);

const router = useRouter();

const loading = ref(true);
const error = ref<ApiError | null>(null);
const items = ref<RecommendationItem[]>([]);

let fetchSeq = 0;
let lastQueryKey: string | null = null;

const normalizedLimit = computed(() => clampRecommendationLimit(props.limit));

const queryKey = computed(() =>
  JSON.stringify({
    context: props.context,
    experiment: props.experiment ?? "",
    post: props.post ?? null,
    limit: normalizedLimit.value,
  }),
);

function accentColorFor(buildingSlug: string): string {
  if ((BUILDING_SLUGS as readonly string[]).includes(buildingSlug)) {
    return buildingColorVar(buildingSlug as BuildingSlug);
  }
  return buildingColorVar("os");
}

function difficultyLabel(level: number): string {
  if (level <= 1) return "난이도 1 · 입문";
  if (level === 2) return "난이도 2 · 중급";
  return "난이도 3 · 심화";
}

async function fetchRecommendations(force = false): Promise<void> {
  const currentKey = queryKey.value;
  if (!force && lastQueryKey === currentKey) return;
  lastQueryKey = currentKey;

  const mySeq = ++fetchSeq;
  loading.value = true;
  error.value = null;

  try {
    const list = await getRecommendations({
      context: props.context,
      experiment: props.experiment,
      post: props.post,
      limit: normalizedLimit.value,
    });
    if (mySeq !== fetchSeq) return;
    items.value = list;
  } catch (err: unknown) {
    if (mySeq !== fetchSeq) return;
    error.value = normalizeApiError(err);
    items.value = [];
  } finally {
    if (mySeq === fetchSeq) {
      loading.value = false;
    }
  }
}

function handleSelect(item: RecommendationItem): void {
  void recordRecommendationClick(item.log_id).catch(() => {
    // 클릭 기록 실패가 다음 실험 이동을 막지 않는다.
  });
  void router.push(`/experiments/${encodeURIComponent(item.experiment.slug)}`);
}

watch(
  queryKey,
  () => {
    void fetchRecommendations(false);
  },
  { immediate: true },
);
</script>

<template>
  <section
    class="recommendation-section d-flex flex-column gap-3"
    :aria-label="title"
    data-testid="recommendation-list"
  >
    <div class="d-flex align-items-center justify-content-between gap-2">
      <h2 class="h5 mb-0 text-ink-strong">{{ title }}</h2>
    </div>

    <div
      v-if="loading"
      class="row g-3"
      role="status"
      aria-busy="true"
      aria-label="추천 실험을 불러오는 중"
      data-testid="rec-loading"
    >
      <div v-for="n in 3" :key="n" class="col-12 col-md-6 col-lg-4">
        <div class="rec-card rec-skeleton p-3 d-flex flex-column gap-2" aria-hidden="true">
          <div class="skeleton-bar skeleton-bar-sm" />
          <div class="skeleton-bar skeleton-bar-lg" />
          <div class="skeleton-bar skeleton-bar-md" />
        </div>
      </div>
    </div>

    <div v-else-if="error" class="rec-state-box" data-testid="rec-error">
      <ErrorState
        :error="error"
        title="추천 실험을 불러오지 못했어요"
        @retry="fetchRecommendations(true)"
      />
    </div>

    <div v-else-if="items.length === 0" class="rec-state-box" data-testid="rec-empty">
      <EmptyState
        title="추천할 실험이 아직 없어요"
        description="캠퍼스 지도에서 관심 있는 연구동의 실험을 직접 둘러보세요."
      >
        <template #action>
          <RouterLink
            to="/campus"
            class="btn btn-outline-light btn-sm"
            data-testid="rec-campus-btn"
          >
            캠퍼스 지도
          </RouterLink>
        </template>
      </EmptyState>
    </div>

    <div v-else class="row g-3" data-testid="rec-grid">
      <div
        v-for="item in items"
        :key="`${item.log_id}-${item.experiment.slug}`"
        class="col-12 col-md-6 col-lg-4"
      >
        <button
          type="button"
          class="rec-card w-100 h-100 text-start p-3 d-flex flex-column justify-content-between gap-3"
          :style="{ '--rec-accent': accentColorFor(item.experiment.building_slug) }"
          :data-testid="`rec-card-${item.experiment.slug}`"
          @click="handleSelect(item)"
          @keydown.enter.prevent="handleSelect(item)"
        >
          <span class="d-flex flex-column gap-2">
            <span class="d-flex flex-wrap align-items-center gap-2">
              <span class="rec-dot" aria-hidden="true" />
              <span class="badge rec-badge font-mono" data-testid="rec-difficulty">
                {{ difficultyLabel(item.experiment.difficulty) }}
              </span>
              <span
                v-if="item.experiment.is_flagship"
                class="badge rec-flagship-badge"
                data-testid="rec-flagship"
              >
                대표 실험
              </span>
            </span>
            <span class="h6 mb-0 text-ink-strong d-block" data-testid="rec-title">
              {{ item.experiment.title }}
            </span>
            <span class="small text-ink-muted mb-0 d-block" data-testid="rec-reason">
              {{ item.reason }}
            </span>
          </span>

          <span class="small rec-cta" aria-hidden="true">실험 시작하기 →</span>
        </button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.rec-state-box {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.rec-card {
  min-height: 9.5rem;
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-top: 3px solid var(--rec-accent, var(--color-building-os));
  border-radius: var(--panel-radius-sm);
  color: var(--color-ink);
  transition:
    border-color 0.15s ease,
    transform 0.15s ease;
}

.rec-card:hover,
.rec-card:focus-visible {
  border-color: var(--rec-accent, var(--color-building-os));
  transform: translateY(-2px);
  outline: none;
}

.rec-card:focus-visible {
  box-shadow: 0 0 0 0.2rem
    color-mix(in srgb, var(--rec-accent, var(--color-building-os)) 45%, transparent);
}

.rec-dot {
  width: 0.55rem;
  height: 0.55rem;
  border-radius: 999px;
  background-color: var(--rec-accent, var(--color-building-os));
  flex-shrink: 0;
}

.rec-badge {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  color: var(--color-ink-muted);
  font-weight: 500;
}

.rec-flagship-badge {
  background-color: color-mix(
    in srgb,
    var(--rec-accent, var(--color-building-os)) 20%,
    transparent
  );
  border: 1px solid var(--rec-accent, var(--color-building-os));
  color: var(--color-ink-strong);
  font-weight: 600;
}

.rec-cta {
  color: var(--rec-accent, var(--color-building-os));
  font-weight: 600;
}

.rec-skeleton {
  border-top-color: var(--color-line);
}

.skeleton-bar {
  height: 0.9rem;
  border-radius: 4px;
  background-color: var(--color-device);
}

.skeleton-bar-sm {
  width: 45%;
}

.skeleton-bar-lg {
  width: 85%;
  height: 1.2rem;
}

.skeleton-bar-md {
  width: 70%;
}
</style>
