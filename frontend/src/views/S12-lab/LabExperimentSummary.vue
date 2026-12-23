<script setup lang="ts">
import { computed } from "vue";

import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";

import ExperimentPicture from "./ExperimentPicture.vue";
import { difficultyLabel, formatProgressSummary } from "./labHelpers";

/**
 * 실험 하나를 그림·이름·난이도·진행 상태로 보여 준다. 3D 옆 목록과 2D 목록, 정보 카드가 함께 쓴다.
 * `banner`는 대표 실험처럼 연구동 색으로 채운 큰 모양이다.
 */
const props = defineProps<{
  experiment: BuildingExperimentItem;
  progress?: MyProgressItem | null;
  showProgress: boolean;
  banner?: boolean;
  /** 이 실험에서 배우는 개념도 보일지 */
  concepts?: boolean;
  /** 이름을 제목 태그로 쓸 때 */
  heading?: boolean;
  /** 테스트에서 찾을 이름의 앞부분 */
  testid?: string;
  statusTestid?: string;
}>();

const level = computed(() => Math.min(3, Math.max(1, props.experiment.difficulty ?? 1)));
const levelText = computed(() => difficultyLabel(props.experiment.difficulty));
const summary = computed(() => formatProgressSummary(props.progress));
const conceptText = computed(() =>
  props.concepts ? props.experiment.concepts.map((concept) => concept.name).join(", ") : "",
);
const id = (name: string) => (props.testid ? `${props.testid}-${name}` : undefined);
</script>

<template>
  <span class="exp" :class="{ 'exp--banner': banner }">
    <span class="exp__tile"><ExperimentPicture :slug="experiment.slug" /></span>
    <span class="exp__text">
      <span v-if="experiment.is_flagship" class="exp__flag" :data-testid="id('flagship')">
        대표 실험
      </span>
      <component :is="heading ? 'h2' : 'span'" class="exp__title" :data-testid="id('title')">
        {{ experiment.title }}
      </component>
      <span v-if="conceptText" class="exp__concepts">{{ conceptText }}</span>
      <span class="exp__meta">
        <span class="exp__level" :data-testid="id('difficulty')">
          <span class="exp__bars" aria-hidden="true">
            <span v-for="n in 3" :key="n" :class="{ 'is-on': n <= level }" />
          </span>
          <span class="visually-hidden">{{ levelText }}</span>
          <span aria-hidden="true">{{ levelText.split(" · ")[1] }}</span>
        </span>
        <span
          v-if="showProgress"
          class="exp__status"
          :class="`exp__status--${summary.status}`"
          :data-testid="statusTestid"
        >
          {{ summary.label
          }}<template v-if="summary.scoreText"> · {{ summary.scoreText }}</template>
        </span>
      </span>
    </span>
  </span>
</template>

<style scoped>
.exp {
  --exp-color: var(--lab-accent, var(--color-building-os));

  display: flex;
  gap: 0.875rem;
  align-items: center;
  min-width: 0;
}

.exp__tile {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 4rem;
  height: 4rem;
  color: var(--color-on-accent);
  background: linear-gradient(color-mix(in srgb, var(--exp-color) 72%, white), var(--exp-color));
  border-radius: 1rem;
}

.exp__tile > svg {
  width: 2.75rem;
}

.exp__text {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 0.25rem;
  min-width: 0;
}

.exp__title {
  margin: 0;
  color: var(--color-ink-strong);
  font-family: var(--font-body);
  font-size: 1rem;
  font-weight: 700;
  line-height: 1.35;
  word-break: keep-all;
}

.exp__concepts {
  overflow: hidden;
  color: var(--color-ink-muted);
  font-size: 0.8125rem;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.exp__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 0.875rem;
  align-items: center;
  color: var(--color-ink-muted);
  font-size: 0.8125rem;
}

.exp__level {
  display: inline-flex;
  gap: 0.45rem;
  align-items: center;
}

/* 난이도: 계단 세 칸 */
.exp__bars {
  display: inline-flex;
  gap: 2px;
  align-items: flex-end;
}

.exp__bars > span {
  width: 5px;
  height: 5px;
  background-color: var(--color-line);
  border-radius: 1.5px;
}

.exp__bars > span:nth-child(2) {
  height: 9px;
}

.exp__bars > span:nth-child(3) {
  height: 13px;
}

.exp__bars > .is-on {
  background-color: var(--exp-color);
}

.exp__status {
  padding: 0.125rem 0.5rem;
  font-weight: 700;
  background-color: color-mix(in srgb, var(--color-line) 55%, transparent);
  border-radius: 999px;
}

.exp__status--in_progress {
  background-color: color-mix(in srgb, var(--exp-color) 18%, transparent);
  color: color-mix(in srgb, var(--exp-color) var(--accent-text-mix), var(--color-ink-strong));
}

.exp__status--completed {
  background-color: color-mix(in srgb, var(--color-live) 18%, transparent);
  color: color-mix(in srgb, var(--color-live) var(--accent-text-mix), var(--color-ink-strong));
}

.exp__status--completed::before {
  content: "✓ ";
}

.exp__flag {
  color: color-mix(in srgb, var(--exp-color) var(--accent-text-mix), var(--color-ink-strong));
  font-size: 0.8125rem;
  font-weight: 700;
}

/* 대표 실험: 연구동 색 바탕에 그림을 크게 둔다. */
.exp--banner {
  position: relative;
  align-items: stretch;
  height: 100%;
  min-height: 12rem;
  padding: 1.125rem;
  overflow: hidden;
  background: linear-gradient(
    160deg,
    color-mix(in srgb, var(--exp-color) 70%, white),
    var(--exp-color) 75%
  );
  border-radius: 1.25rem;
}

.exp--banner .exp__tile {
  position: absolute;
  top: 0.75rem;
  right: 0.75rem;
  width: 6.25rem;
  height: 6.25rem;
  background: none;
}

.exp--banner .exp__tile > svg {
  width: 100%;
}

.exp--banner .exp__text {
  position: relative;
}

.exp--banner .exp__title {
  margin-top: auto;
  font-size: 1.3125rem;
  font-weight: 800;
}

.exp--banner .exp__flag,
.exp--banner .exp__title,
.exp--banner .exp__concepts,
.exp--banner .exp__meta,
.exp--banner .exp__status {
  color: var(--color-on-accent);
}

.exp--banner .exp__status {
  background-color: color-mix(in srgb, white 55%, transparent);
}

.exp--banner .exp__bars > span {
  background-color: color-mix(in srgb, var(--color-on-accent) 28%, transparent);
}

.exp--banner .exp__bars > .is-on {
  background-color: var(--color-on-accent);
}
</style>
