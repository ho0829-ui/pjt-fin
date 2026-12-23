<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import { getMyLabSummary, type MyLabSummary } from "@/api/myLab";
import { ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";
import { buildingColor, formatKst } from "@/views/S20-my-lab/tabs";

/** T5 내 연구실 요약. 자세한 기록은 S20(/my-lab)에서 본다. */
const RING_OUTER = 68;
const RING_STEP = 15;

const STATUS_LABEL: Record<string, string> = {
  not_started: "시작 전",
  in_progress: "진행 중",
  completed: "완료",
};

const auth = useAuthStore();
const summary = ref<MyLabSummary | null>(null);
const error = ref<ApiError | null>(null);
let seq = 0;

const loginTo = "/login?redirect=/campus/terminal/my-lab";

const overall = computed(() => summary.value?.progress.overall);

/** 연구동마다 고리 하나. 바깥부터 지도 순서대로 놓는다. */
const rings = computed(() =>
  (summary.value?.progress.buildings ?? []).slice(0, 4).map((building, index) => {
    const radius = RING_OUTER - index * RING_STEP;
    const length = 2 * Math.PI * radius;
    const ratio = Math.min(100, Math.max(0, building.percent)) / 100;
    return {
      slug: building.slug,
      radius,
      length,
      filled: length * ratio,
      color: buildingColor(building.slug),
    };
  }),
);

const counts = computed(() => {
  const data = summary.value;
  if (!data) return [];
  return [
    {
      key: "reviews",
      label: "오늘의 복습",
      count: data.due_reviews_count,
      to: "/campus/terminal/assignments",
    },
    { key: "posts", label: "내 게시글", count: data.posts_count, to: "/my-lab?tab=posts" },
    { key: "following", label: "팔로잉", count: data.following_count, to: "/my-lab?tab=follow" },
    { key: "followers", label: "팔로워", count: data.followers_count, to: "/my-lab?tab=follow" },
  ];
});

async function load(): Promise<void> {
  const current = ++seq;
  summary.value = null;
  error.value = null;
  try {
    const data = await getMyLabSummary();
    if (current === seq) summary.value = data;
  } catch (err) {
    if (current === seq) error.value = normalizeApiError(err);
  }
}

watch(
  () => auth.me?.id ?? null,
  (id) => {
    seq += 1;
    summary.value = null;
    error.value = null;
    if (id !== null) void load();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  seq += 1;
});
</script>

<template>
  <div class="d-flex flex-column gap-4" data-testid="view-t5">
    <h2 class="ios-title">{{ auth.me ? `${auth.me.nickname}의 연구실` : "내 연구실" }}</h2>

    <LoadingState v-if="!auth.initialized" label="로그인 상태를 확인하는 중…" />
    <section
      v-else-if="!auth.isAuthenticated"
      class="t5-card d-flex flex-column gap-2"
      data-testid="t5-login-required"
    >
      <h3 class="h6 mb-0">로그인이 필요해요</h3>
      <p class="small mb-1">로그인하면 연구동별 진행도와 최근 실험, 약점 개념을 볼 수 있어요.</p>
      <RouterLink
        :to="loginTo"
        class="btn btn-light align-self-start touch-btn"
        data-testid="t5-login"
        >로그인하기</RouterLink
      >
    </section>
    <div v-else-if="error" class="t5-card p-0" data-testid="t5-error">
      <ErrorState :error="error" title="요약을 불러오지 못했어요" @retry="load" />
    </div>
    <LoadingState v-else-if="!summary" label="요약을 불러오는 중…" variant="skeleton" />

    <template v-else>
      <section class="t5-card" aria-label="진행도">
        <div class="d-flex align-items-center gap-3">
          <svg
            class="t5-rings"
            viewBox="0 0 150 150"
            role="img"
            :aria-label="`전체 진행도 ${overall?.percent}%`"
          >
            <g transform="rotate(-90 75 75)">
              <template v-for="ring in rings" :key="ring.slug">
                <circle
                  class="t5-ring t5-ring--track"
                  cx="75"
                  cy="75"
                  :r="ring.radius"
                  :stroke="ring.color"
                />
                <circle
                  v-if="ring.filled > 0"
                  class="t5-ring"
                  cx="75"
                  cy="75"
                  :r="ring.radius"
                  :stroke="ring.color"
                  :stroke-dasharray="`${ring.filled} ${ring.length}`"
                />
              </template>
            </g>
          </svg>
          <div data-testid="t5-overall">
            <p class="small text-ink-muted mb-0">마친 실험</p>
            <p class="t5-total mb-0">
              {{ overall?.completed }}<span class="t5-of"> / {{ overall?.total }}</span>
            </p>
            <p class="small mb-0">전체의 {{ overall?.percent }}%</p>
          </div>
        </div>
        <ul class="t5-legend">
          <li v-for="b in summary.progress.buildings" :key="b.slug">
            <span class="t5-dot" :style="{ background: buildingColor(b.slug) }" />
            {{ b.name.replace(/ 연구동$/, "") }}
            <span class="ms-auto text-ink-muted">{{ b.completed }}/{{ b.total }}</span>
          </li>
        </ul>
      </section>

      <ul class="t5-counts">
        <li v-for="item in counts" :key="item.key">
          <RouterLink :to="item.to" class="t5-count" :data-testid="`t5-count-${item.key}`">
            <span class="small text-ink-muted">{{ item.label }}</span>
            <strong>{{ item.count }}</strong>
          </RouterLink>
        </li>
      </ul>

      <section>
        <h3 class="ios-heading">최근 실험</h3>
        <ul class="ios-group">
          <li v-for="e in summary.recent_experiments" :key="e.slug">
            <RouterLink
              :to="`/experiments/${e.slug}`"
              class="ios-row"
              :data-testid="`t5-recent-${e.slug}`"
            >
              <span class="t5-dot" :style="{ background: buildingColor(e.building_slug) }" />
              <span class="d-flex flex-column">
                {{ e.title }}
                <span class="small text-ink-muted">
                  {{ STATUS_LABEL[e.status] ?? e.status }}
                  <template v-if="e.best_score !== null"> · 최고 {{ e.best_score }}점</template>
                  · {{ formatKst(e.last_visited_at) }}
                </span>
              </span>
            </RouterLink>
          </li>
          <li v-if="summary.recent_experiments.length === 0" data-testid="t5-recent-empty">
            <RouterLink to="/campus" class="ios-row">지도에서 첫 실험 고르기</RouterLink>
          </li>
        </ul>
      </section>

      <section>
        <h3 class="ios-heading">자주 틀린 개념 (최근 30일)</h3>
        <ul v-if="summary.weak_concepts.length > 0" class="ios-group">
          <li v-for="c in summary.weak_concepts" :key="c.slug">
            <RouterLink
              :to="{ path: '/campus/terminal/metro', query: { focus: c.slug } }"
              class="ios-row"
              :data-testid="`t5-weak-${c.slug}`"
            >
              {{ c.name }}
              <span class="ios-row__value">{{ c.wrong_count }}번</span>
            </RouterLink>
          </li>
        </ul>
        <p v-else class="ios-group ios-row text-ink-muted" data-testid="t5-weak-empty">
          최근에 틀린 개념이 없어요.
        </p>
      </section>

      <div class="ios-group">
        <RouterLink to="/my-lab" class="ios-row" data-testid="t5-open-lab">
          내 연구실 전체 보기
        </RouterLink>
      </div>
    </template>
  </div>
</template>

<style scoped>
.t5-card {
  padding: 1rem;
  background-color: var(--ios-card);
  border-radius: var(--ios-radius);
}

.touch-btn {
  display: inline-flex;
  align-items: center;
  min-height: var(--touch-min);
}

.t5-rings {
  flex-shrink: 0;
  width: 9.5rem;
}

.t5-ring {
  fill: none;
  stroke-width: 12;
  stroke-linecap: round;
}

.t5-ring--track {
  opacity: 0.22;
}

.t5-total {
  font-size: 2.5rem;
  font-weight: 800;
  line-height: 1.15;
}

.t5-of {
  color: var(--ios-label-2);
  font-size: 1.25rem;
}

.t5-legend {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.5rem 1.25rem;
  margin: 1rem 0 0;
  padding: 0;
  font-size: 0.875rem;
  list-style: none;
}

.t5-legend li {
  display: flex;
  gap: 0.45rem;
  align-items: center;
}

.t5-dot {
  flex-shrink: 0;
  width: 0.65rem;
  height: 0.65rem;
  border-radius: 50%;
}

.t5-counts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.t5-count {
  display: flex;
  flex-direction: column;
  padding: 0.75rem 1rem;
  color: var(--ios-label);
  text-decoration: none;
  background-color: var(--ios-card);
  border-radius: var(--ios-radius);
}

.t5-count strong {
  font-size: 1.5rem;
  line-height: 1.25;
}
</style>
