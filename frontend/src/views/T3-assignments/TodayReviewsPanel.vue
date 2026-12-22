<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { getTodayReviews, type TodayReviewsResponse } from "@/api/advisor";
import { normalizeApiError } from "@/api/errors";

import { TODAY_REVIEWS_PREVIEW } from "./assignmentHelpers";

/**
 * "오늘 복습할 개념" 작은 영역. 실패해도 과제 목록을 막지 않도록 자기 상태만 가진다.
 */
const loading = ref(true);
const failed = ref(false);
const data = ref<TodayReviewsResponse | null>(null);

let abort: AbortController | null = null;

const topReviews = computed(() => (data.value?.reviews ?? []).slice(0, TODAY_REVIEWS_PREVIEW));
const total = computed(() => data.value?.total ?? 0);

async function load(): Promise<void> {
  abort?.abort();
  abort = new AbortController();
  loading.value = true;
  failed.value = false;
  try {
    data.value = await getTodayReviews(abort.signal);
  } catch (err) {
    if (normalizeApiError(err).code === "CANCELED") return;
    data.value = null;
    failed.value = true;
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void load();
});

onBeforeUnmount(() => {
  abort?.abort();
});
</script>

<template>
  <section class="t3-reviews p-3" aria-labelledby="t3-reviews-title" data-testid="t3-reviews">
    <div class="d-flex align-items-center justify-content-between gap-2 mb-2">
      <h3 id="t3-reviews-title" class="h6 mb-0 text-ink-strong">오늘 복습할 개념</h3>
      <span
        v-if="!loading && !failed"
        class="badge t3-reviews__count font-mono"
        data-testid="t3-reviews-total"
      >
        {{ total }}개
      </span>
    </div>

    <p
      v-if="loading"
      class="small text-ink-muted mb-0"
      role="status"
      data-testid="t3-reviews-loading"
    >
      복습 일정을 불러오는 중…
    </p>

    <div
      v-else-if="failed"
      class="d-flex align-items-center justify-content-between gap-2"
      data-testid="t3-reviews-error"
    >
      <p class="small text-ink-muted mb-0" role="status">복습 일정을 불러오지 못했어요.</p>
      <button
        type="button"
        class="btn btn-link btn-sm p-0 text-ink-strong"
        data-testid="t3-reviews-retry"
        @click="load"
      >
        다시 시도
      </button>
    </div>

    <p v-else-if="total === 0" class="small text-ink-muted mb-0" data-testid="t3-reviews-empty">
      오늘 복습할 개념이 없어요. 퀴즈를 풀면 지도교수가 복습 일정을 잡아 줘요.
    </p>

    <ul v-else class="list-unstyled mb-0 d-flex flex-column gap-1" data-testid="t3-reviews-list">
      <li
        v-for="review in topReviews"
        :key="review.concept_id"
        class="d-flex align-items-center justify-content-between gap-2 small"
        :data-testid="`t3-review-${review.concept_slug}`"
      >
        <span class="text-ink-strong text-truncate">
          {{ review.concept_name }}
          <span v-if="review.overdue" class="t3-reviews__overdue ms-1">밀림</span>
        </span>
        <RouterLink
          v-if="review.experiments[0]"
          :to="`/experiments/${encodeURIComponent(review.experiments[0].slug)}`"
          class="t3-reviews__link flex-shrink-0"
          :aria-label="`${review.concept_name} 복습: ${review.experiments[0].title} 실험으로`"
          :data-testid="`t3-review-link-${review.concept_slug}`"
        >
          실험하기 →
        </RouterLink>
      </li>
      <li v-if="total > topReviews.length" class="small text-ink-subtle">
        외 {{ total - topReviews.length }}개
      </li>
    </ul>
  </section>
</template>

<style scoped>
.t3-reviews {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.t3-reviews__count {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  color: var(--color-ink-strong);
}

.t3-reviews__overdue {
  color: var(--color-building-hall);
  font-weight: 600;
}

.t3-reviews__link {
  color: var(--color-ink-strong);
  min-height: var(--touch-min);
  display: inline-flex;
  align-items: center;
}
</style>
