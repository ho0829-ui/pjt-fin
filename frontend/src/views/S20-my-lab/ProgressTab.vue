<script setup lang="ts">
import { RouterLink } from "vue-router";

import type { MyLabSummary } from "@/api/myLab";
import { EmptyState } from "@/components/states";

import { buildingColor, formatKst } from "./tabs";

defineProps<{ summary: MyLabSummary }>();

const STATUS_LABEL: Record<string, string> = {
  not_started: "시작 전",
  in_progress: "진행 중",
  completed: "완료",
};
</script>

<template>
  <div class="row g-4" data-testid="s20-progress">
    <section class="col-12 col-lg-6" aria-labelledby="s20-recent-title">
      <h3 id="s20-recent-title" class="h6 text-ink-strong">최근 실험</h3>
      <EmptyState
        v-if="summary.recent_experiments.length === 0"
        title="아직 해 본 실험이 없어요"
        description="캠퍼스에서 연구동에 들어가 첫 실험을 시작해 보세요."
      >
        <template #action>
          <RouterLink
            to="/campus"
            class="btn btn-outline-light btn-sm"
            data-testid="s20-go-experiment"
          >
            실험 하러 가기
          </RouterLink>
        </template>
      </EmptyState>
      <ul v-else class="list-unstyled d-flex flex-column gap-2 mb-0">
        <li v-for="e in summary.recent_experiments" :key="e.slug">
          <RouterLink
            :to="`/experiments/${e.slug}`"
            class="item d-flex align-items-center gap-3"
            :data-testid="`s20-recent-${e.slug}`"
          >
            <span
              class="dot"
              :style="{ background: buildingColor(e.building_slug) }"
              aria-hidden="true"
            />
            <span class="flex-grow-1">
              <span class="d-block text-ink-strong">{{ e.title }}</span>
              <span class="small text-ink-muted">
                {{ STATUS_LABEL[e.status] ?? e.status }}
                <template v-if="e.best_score !== null"> · 최고 {{ e.best_score }}점</template>
                · {{ formatKst(e.last_visited_at) }}
              </span>
            </span>
            <span class="small text-ink">이어하기 →</span>
          </RouterLink>
        </li>
      </ul>
    </section>

    <section class="col-12 col-lg-6" aria-labelledby="s20-weak-title">
      <h3 id="s20-weak-title" class="h6 text-ink-strong">
        약점 개념 <span class="small text-ink-muted">(최근 30일)</span>
      </h3>
      <EmptyState
        v-if="summary.weak_concepts.length === 0"
        title="최근 틀린 개념이 없어요"
        description="실험 퀴즈를 풀면 자주 틀리는 개념을 여기서 알려 드려요."
      />
      <ul v-else class="list-unstyled d-flex flex-column gap-2 mb-0">
        <li v-for="c in summary.weak_concepts" :key="c.slug">
          <RouterLink
            :to="{ path: '/campus/terminal/metro', query: { focus: c.slug } }"
            class="item d-flex align-items-center justify-content-between gap-3"
            :data-testid="`s20-weak-${c.slug}`"
          >
            <span class="text-ink-strong">{{ c.name }}</span>
            <span class="small text-ink-muted">{{ c.wrong_count }}번 틀림 · 노선도에서 보기 →</span>
          </RouterLink>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.item {
  padding: 0.75rem 1rem;
  border: 1px solid var(--panel-border);
  border-radius: var(--panel-radius-sm);
  text-decoration: none;
  min-height: 44px;
}

.item:hover,
.item:focus-visible {
  border-color: var(--color-ink-subtle);
}

.dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}
</style>
