<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { getMyAttemptsPage, type MyAttemptItem } from "@/api/myLab";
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
    <div class="d-flex flex-wrap gap-2 mb-3" role="group" aria-label="풀이 결과 필터">
      <button
        v-for="f in FILTERS"
        :key="f.key"
        type="button"
        class="btn btn-sm touch-btn chip"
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
      <ul class="list-unstyled d-flex flex-column gap-2 mb-0">
        <li v-for="a in items" :key="a.id" class="item" :data-testid="`s20-attempt-${a.id}`">
          <div class="d-flex flex-wrap justify-content-between gap-2">
            <RouterLink :to="`/experiments/${a.experiment_slug}`" class="text-ink-strong">
              {{ a.experiment_title }}
            </RouterLink>
            <span class="small text-ink-muted">{{ formatKst(a.created_at) }}</span>
          </div>
          <p class="small text-ink mb-1 text-truncate">{{ a.question_body }}</p>
          <div class="d-flex flex-wrap gap-2 small">
            <span class="badge result" :class="a.is_correct ? 'is-correct' : 'is-wrong'">
              {{ a.is_correct ? "맞음" : "틀림" }}
            </span>
            <span class="text-ink-muted">
              {{ a.hint_level ? `힌트 ${a.hint_level}단계` : "힌트 없음" }}
            </span>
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
.item {
  padding: 0.75rem 1rem;
  border: 1px solid var(--panel-border);
  border-radius: var(--panel-radius-sm);
}

.chip {
  color: var(--color-ink);
  border: 1px solid var(--color-line);
}

.chip.is-active {
  color: var(--color-ink-strong);
  border-color: var(--color-building-my-lab);
  box-shadow: inset 0 0 0 1px var(--color-building-my-lab);
}

.result {
  border: 1px solid currentcolor;
  background: transparent;
}

.result.is-correct {
  color: var(--color-live);
}

.result.is-wrong {
  color: var(--color-building-lounge);
}
</style>
