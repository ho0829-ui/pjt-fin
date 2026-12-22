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
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";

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
      <h2 class="section-title">{{ title }}</h2>
    </div>

    <div
      v-if="loading"
      class="pic-grid"
      role="status"
      aria-busy="true"
      aria-label="추천 실험을 불러오는 중"
      data-testid="rec-loading"
    >
      <div v-for="n in 3" :key="n">
        <div class="pic-card rec-skeleton p-3 d-flex flex-column gap-2" aria-hidden="true">
          <div class="skeleton-bar skeleton-bar-sm" />
          <div class="skeleton-bar skeleton-bar-lg" />
          <div class="skeleton-bar skeleton-bar-md" />
        </div>
      </div>
    </div>

    <div v-else-if="error" class="panel" data-testid="rec-error">
      <ErrorState
        :error="error"
        title="추천 실험을 불러오지 못했어요"
        @retry="fetchRecommendations(true)"
      />
    </div>

    <div v-else-if="items.length === 0" class="panel" data-testid="rec-empty">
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

    <div v-else class="pic-grid" data-testid="rec-grid">
      <div v-for="item in items" :key="`${item.log_id}-${item.experiment.slug}`">
        <button
          type="button"
          class="pic-card"
          :style="{ '--tile': accentColorFor(item.experiment.building_slug) }"
          :data-testid="`rec-card-${item.experiment.slug}`"
          @click="handleSelect(item)"
          @keydown.enter.prevent="handleSelect(item)"
        >
          <span class="color-banner pic-card__banner">
            <span class="pic-card__label">
              <span class="d-block" data-testid="rec-difficulty">
                {{ difficultyLabel(item.experiment.difficulty) }}
              </span>
              <span v-if="item.experiment.is_flagship" data-testid="rec-flagship">대표 실험</span>
            </span>
            <ExperimentPicture :slug="item.experiment.slug" />
          </span>
          <span class="pic-card__body">
            <span class="feed__title" data-testid="rec-title">{{ item.experiment.title }}</span>
            <span class="small text-ink-muted flex-grow-1" data-testid="rec-reason">
              {{ item.reason }}
            </span>
            <span class="rec-cta" aria-hidden="true">실험 시작하기</span>
          </span>
        </button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.rec-cta {
  display: grid;
  place-items: center;
  min-height: var(--touch-min);
  margin-top: 0.625rem;
  color: var(--color-ink-strong);
  font-weight: 700;
  background-color: color-mix(in srgb, var(--tile) 18%, transparent);
  border-radius: 0.875rem;
}

.pic-card:hover .rec-cta {
  color: var(--color-on-accent);
  background-color: var(--tile);
}

.rec-skeleton {
  min-height: 15rem;
}

.skeleton-bar {
  height: 0.9rem;
  background-color: var(--fill-strong);
  border-radius: 999px;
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
