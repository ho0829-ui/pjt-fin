<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import { recordRecommendationClick } from "@/api/recommendations";

import { resolveBuildingColorToken } from "./buildingMeta";
import type { CampusGuide } from "./campusGuide";

const props = defineProps<{ guide: CampusGuide }>();

const STEPS = ["연구동 고르기", "결과 예측하기", "직접 조작하기"];

const copy = computed(() => {
  switch (props.guide.kind) {
    case "first":
      return { eyebrow: "처음이라면 이 실험부터", action: "첫 실험 시작" };
    case "continue":
      return { eyebrow: "하던 실험이 있어요", action: "이어서 하기" };
    case "next":
      return { eyebrow: "다음 실험", action: "실험 시작" };
    case "done":
      return { eyebrow: "모든 실험을 마쳤어요", action: "학회장 둘러보기" };
  }
  return null;
});

const target = computed(() =>
  props.guide.experiment
    ? `/experiments/${encodeURIComponent(props.guide.experiment.slug)}`
    : "/conference",
);
const accent = computed(() => resolveBuildingColorToken(props.guide.experiment?.labSlug ?? "hall"));

function recordClick(): void {
  const logId = props.guide.recommendationLogId;
  // 클릭 기록 실패가 이동을 막지 않는다.
  if (logId !== null) void recordRecommendationClick(logId).catch(() => {});
}

const percent = computed(() => (props.guide.completed / props.guide.total) * 100);
</script>

<template>
  <section
    v-if="copy"
    class="start-guide px-3 px-md-4 py-3"
    :style="{ '--guide-accent': accent }"
    aria-label="다음에 할 일"
    data-testid="campus-start-guide"
    :data-kind="guide.kind"
  >
    <div class="start-guide__main">
      <p class="small text-ink-muted mb-0">{{ copy.eyebrow }}</p>
      <p class="start-guide__title mb-0">
        <template v-if="guide.experiment">
          {{ guide.experiment.title }}
          <span class="small fw-normal text-ink">{{ guide.experiment.labName }}</span>
        </template>
        <template v-else>이제 다른 연구원의 실험을 구경해 보세요</template>
      </p>
    </div>

    <ol
      v-if="guide.kind === 'first'"
      class="start-guide__steps list-unstyled mb-0 small text-ink"
      aria-label="실험 순서"
    >
      <li v-for="(step, index) in STEPS" :key="step">
        <span class="start-guide__step-no" aria-hidden="true">{{ index + 1 }}</span>
        {{ step }}
      </li>
    </ol>
    <div v-else class="start-guide__progress small text-ink">
      <span>전체 {{ guide.total }}개 중 {{ guide.completed }}개 완료</span>
      <span class="start-guide__track" aria-hidden="true">
        <span :style="{ width: `${percent}%` }"></span>
      </span>
    </div>

    <RouterLink
      :to="target"
      class="btn start-guide__action"
      data-testid="campus-guide-action"
      @click="recordClick"
    >
      {{ copy.action }}
    </RouterLink>
  </section>
</template>

<style scoped>
.start-guide {
  display: flex;
  align-items: center;
  gap: 0.75rem 2rem;
  background-color: var(--color-card);
  border-bottom: 1px solid var(--color-line);
}

.start-guide__main {
  min-width: 0;
}

.start-guide__title {
  color: var(--color-ink-strong);
  font-size: 1.0625rem;
  font-weight: 700;
}

.start-guide__steps {
  display: flex;
  gap: 1.25rem;
  margin-left: auto;
}

.start-guide__step-no {
  display: inline-grid;
  place-items: center;
  width: 1.375rem;
  height: 1.375rem;
  margin-right: 0.25rem;
  color: var(--color-ink-strong);
  font-weight: 700;
  border: 1px solid var(--guide-accent);
  border-radius: 50%;
}

.start-guide__progress {
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
  margin-left: auto;
}

.start-guide__track {
  width: 11rem;
  height: 0.375rem;
  overflow: hidden;
  background-color: var(--color-line);
  border-radius: 3px;
}

.start-guide__track span {
  display: block;
  height: 100%;
  background-color: var(--guide-accent);
}

.start-guide__action {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  min-height: var(--touch-min);
  padding-inline: 1.25rem;
  color: var(--color-on-accent);
  font-weight: 700;
  background-color: var(--guide-accent);
  border-radius: var(--panel-radius-sm);
}

.start-guide__action:hover {
  color: var(--color-on-accent);
  background-color: color-mix(in srgb, var(--guide-accent) 85%, var(--color-ink-strong));
}

.start-guide__action:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

@media (max-width: 991.98px) {
  .start-guide__steps {
    display: none;
  }

  .start-guide__action {
    margin-left: auto;
  }

  .start-guide__progress + .start-guide__action {
    margin-left: 0;
  }
}

@media (max-width: 767.98px) {
  .start-guide {
    flex-direction: column;
    align-items: stretch;
  }

  .start-guide__progress {
    margin-left: 0;
  }

  .start-guide__track {
    width: 100%;
  }

  .start-guide__action {
    margin-left: 0;
  }
}
</style>
