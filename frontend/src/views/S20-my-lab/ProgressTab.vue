<script setup lang="ts">
import { RouterLink } from "vue-router";

import type { MyLabSummary } from "@/api/myLab";
import { EmptyState } from "@/components/states";
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";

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
      <h3 id="s20-recent-title" class="section-title mb-2">최근 실험</h3>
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
      <ul v-else class="feed">
        <li v-for="e in summary.recent_experiments" :key="e.slug">
          <RouterLink
            :to="`/experiments/${e.slug}`"
            class="feed__row"
            :data-testid="`s20-recent-${e.slug}`"
          >
            <span class="tile" :style="{ '--tile': buildingColor(e.building_slug) }">
              <ExperimentPicture :slug="e.slug" />
            </span>
            <span class="feed__text">
              <span class="feed__title">{{ e.title }}</span>
              <span class="feed__meta">
                <span class="tag" :class="e.status === 'completed' ? 'tag--good' : 'tag--wait'">{{
                  STATUS_LABEL[e.status] ?? e.status
                }}</span>
                <span v-if="e.best_score !== null">최고 {{ e.best_score }}점</span>
                <span>{{ formatKst(e.last_visited_at) }}</span>
              </span>
            </span>
            <span class="feed__chevron" aria-hidden="true" />
          </RouterLink>
        </li>
      </ul>
    </section>

    <section class="col-12 col-lg-6" aria-labelledby="s20-weak-title">
      <h3 id="s20-weak-title" class="section-title mb-2">
        약점 개념 <span class="small fw-normal text-ink-muted">최근 30일</span>
      </h3>
      <EmptyState
        v-if="summary.weak_concepts.length === 0"
        title="최근 틀린 개념이 없어요"
        description="실험 퀴즈를 풀면 자주 틀리는 개념을 여기서 알려 드려요."
      />
      <ul v-else class="feed">
        <li v-for="c in summary.weak_concepts" :key="c.slug">
          <RouterLink
            :to="{ path: '/campus/terminal/metro', query: { focus: c.slug } }"
            class="feed__row"
            :data-testid="`s20-weak-${c.slug}`"
          >
            <span class="tile weak-count" aria-hidden="true">{{ c.wrong_count }}</span>
            <span class="feed__text">
              <span class="feed__title">{{ c.name }}</span>
              <span class="feed__meta">{{ c.wrong_count }}번 틀림 · 노선도에서 보기</span>
            </span>
            <span class="feed__chevron" aria-hidden="true" />
          </RouterLink>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.weak-count {
  --tile: var(--color-building-lounge);

  font-size: 1.375rem;
}
</style>
