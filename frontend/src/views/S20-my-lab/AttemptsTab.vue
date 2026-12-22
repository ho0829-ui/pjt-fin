<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { getMyAttemptsPage, type MyAttemptItem } from "@/api/myLab";
import AppIcon from "@/components/AppIcon.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";

import LoadMore from "./LoadMore.vue";
import { formatKst } from "./tabs";
import { useCursorList } from "./useCursorList";

type ResultFilter = "all" | "correct" | "wrong";

const FILTERS: { key: ResultFilter; label: string }[] = [
  { key: "all", label: "전체" },
  { key: "correct", label: "맞음" },
  { key: "wrong", label: "틀림" },
];

const filter = ref<ResultFilter>("all");

function isCorrectParam(): boolean | null {
  if (filter.value === "correct") return true;
  if (filter.value === "wrong") return false;
  return null;
}

const list = useCursorList<MyAttemptItem>(
  (cursor) => getMyAttemptsPage({ cursor, isCorrect: isCorrectParam() }),
  (it) => it.id,
);
const { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore } = list;

function setFilter(next: ResultFilter): void {
  if (filter.value === next) return;
  filter.value = next;
  void reload();
}

onMounted(() => void reload());
</script>

<template>
  <div data-testid="s20-attempts">
    <div class="segment segment--sub mb-2" role="group" aria-label="풀이 결과 필터">
      <button
        v-for="f in FILTERS"
        :key="f.key"
        type="button"
        :class="filter === f.key ? 'is-active' : ''"
        :aria-pressed="filter === f.key"
        :data-testid="`s20-attempts-filter-${f.key}`"
        @click="setFilter(f.key)"
      >
        {{ f.label }}
      </button>
    </div>

    <LoadingState v-if="loading" label="풀이 기록을 불러오는 중…" variant="skeleton" />
    <ErrorState
      v-else-if="error"
      :error="error"
      title="풀이 기록을 불러오지 못했어요"
      @retry="reload"
    />
    <EmptyState
      v-else-if="items.length === 0"
      :title="filter === 'all' ? '아직 푼 문제가 없어요' : '조건에 맞는 풀이가 없어요'"
      description="실험을 마치고 퀴즈를 풀면 기록이 쌓여요."
    >
      <template #action>
        <RouterLink to="/campus" class="btn btn-outline-light btn-sm" data-testid="s20-attempts-go">
          실험 하러 가기
        </RouterLink>
      </template>
    </EmptyState>
    <template v-else>
      <ul class="feed">
        <li v-for="a in items" :key="a.id" :data-testid="`s20-attempt-${a.id}`">
          <div class="feed__row">
            <span class="tile" :class="a.is_correct ? 'is-correct' : 'is-wrong'" aria-hidden="true">
              <AppIcon :name="a.is_correct ? 'check' : 'cross'" />
            </span>
            <div class="feed__text">
              <p class="feed__title">{{ a.question_body }}</p>
              <div class="feed__meta">
                <span class="tag" :class="a.is_correct ? 'tag--good' : 'tag--bad'">
                  {{ a.is_correct ? "맞음" : "틀림" }}
                </span>
                <RouterLink
                  :to="`/experiments/${a.experiment_slug}`"
                  class="stretched-link text-ink fw-semibold text-decoration-none"
                >
                  {{ a.experiment_title }}
                </RouterLink>
                <span>{{ a.hint_level ? `힌트 ${a.hint_level}단계` : "힌트 없음" }}</span>
                <span>{{ formatKst(a.created_at) }}</span>
              </div>
            </div>
            <span class="feed__chevron" aria-hidden="true" />
          </div>
        </li>
      </ul>
      <LoadMore
        :has-more="nextCursor !== null"
        :loading="loadingMore"
        :error="moreError"
        testid="s20-attempts"
        @more="loadMore"
      />
    </template>
  </div>
</template>

<style scoped>
.is-correct {
  --tile: var(--color-live);
}

.is-wrong {
  --tile: var(--color-building-lounge);
}
</style>
