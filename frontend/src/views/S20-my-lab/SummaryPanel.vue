<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { MyLabSummary } from "@/api/myLab";

import { buildingColor } from "./tabs";

const props = defineProps<{ summary: MyLabSummary }>();

const RADIUS = 44;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

const overall = computed(() => props.summary.progress.overall);
const dashOffset = computed(
  () => CIRCUMFERENCE * (1 - Math.min(100, Math.max(0, overall.value.percent)) / 100),
);
</script>

<template>
  <div class="summary" data-testid="s20-summary">
    <div class="summary__top panel">
      <div class="d-flex align-items-center gap-3">
        <svg
          class="ring flex-shrink-0"
          viewBox="0 0 100 100"
          width="112"
          height="112"
          role="img"
          :aria-label="`전체 진척도 ${overall.percent}%`"
        >
          <circle class="ring-track" cx="50" cy="50" :r="RADIUS" />
          <circle
            class="ring-value"
            cx="50"
            cy="50"
            :r="RADIUS"
            :stroke-dasharray="CIRCUMFERENCE"
            :stroke-dashoffset="dashOffset"
            transform="rotate(-90 50 50)"
          />
          <text x="50" y="57" text-anchor="middle" class="ring-text">{{ overall.percent }}%</text>
        </svg>
        <div>
          <p class="text-ink-muted mb-0">전체 진척도</p>
          <p class="summary__overall mb-0" data-testid="s20-overall">
            {{ overall.completed }} / {{ overall.total }} 실험 완료
          </p>
        </div>
      </div>

      <dl class="stats mb-0">
        <div>
          <dt>오늘의 복습</dt>
          <dd>
            <RouterLink to="/campus/terminal/home" class="stat-link" data-testid="s20-due-reviews">
              {{ summary.due_reviews_count }}개
            </RouterLink>
          </dd>
        </div>
        <div>
          <dt>게시글</dt>
          <dd data-testid="s20-posts-count">{{ summary.posts_count }}</dd>
        </div>
        <div>
          <dt>팔로잉</dt>
          <dd data-testid="s20-following-count">{{ summary.following_count }}</dd>
        </div>
        <div>
          <dt>팔로워</dt>
          <dd data-testid="s20-followers-count">{{ summary.followers_count }}</dd>
        </div>
      </dl>
    </div>

    <ul class="labs" data-testid="s20-bars">
      <li v-for="b in summary.progress.buildings" :key="b.slug" :data-testid="`s20-bar-${b.slug}`">
        <RouterLink
          :to="`/labs/${encodeURIComponent(b.slug)}`"
          class="lab color-banner"
          :style="{ '--tile': buildingColor(b.slug) }"
        >
          <span class="lab__name">{{ b.name }}</span>
          <span class="lab__count">{{ b.completed }}/{{ b.total }} · {{ b.percent }}%</span>
          <span
            class="lab__track"
            role="progressbar"
            :aria-label="`${b.name} 진척도`"
            :aria-valuenow="b.percent"
            aria-valuemin="0"
            aria-valuemax="100"
          >
            <span :style="{ width: `${b.percent}%` }" />
          </span>
        </RouterLink>
      </li>
    </ul>
  </div>
</template>

<style scoped>
.summary {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.summary__top {
  display: flex;
  flex-wrap: wrap;
  gap: 1.5rem 2.5rem;
  align-items: center;
  justify-content: space-between;
  padding: 1.25rem 1.5rem;
}

.summary__overall {
  color: var(--color-ink-strong);
  font-size: 1.375rem;
  font-weight: 800;
}

.ring-track {
  fill: none;
  stroke: var(--fill-strong);
  stroke-width: 11;
}

.ring-value {
  fill: none;
  stroke: var(--color-building-my-lab);
  stroke-width: 11;
  stroke-linecap: round;
}

.ring-text {
  fill: var(--color-ink-strong);
  font-family: var(--font-body);
  font-size: 21px;
  font-weight: 800;
}

.stats {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem 2rem;
}

.stats dt {
  color: var(--color-ink-muted);
  font-size: 0.8125rem;
  font-weight: 500;
}

.stats dd {
  margin: 0;
  color: var(--color-ink-strong);
  font-size: 1.625rem;
  font-weight: 800;
  line-height: 1.3;
}

.stat-link {
  color: inherit;
  text-decoration-thickness: 2px;
  text-underline-offset: 0.2em;
}

.labs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(10rem, 1fr));
  gap: 1rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.lab {
  display: flex;
  flex-direction: column;
  padding: 1rem 1.125rem;
  text-decoration: none;
  border-radius: 1.25rem;
  transition: transform 0.15s ease;
}

.lab:hover {
  transform: translateY(-3px);
}

.lab__name {
  font-size: 0.9375rem;
  font-weight: 700;
}

.lab__track {
  height: 0.5rem;
  margin: 0.5rem 0 0.25rem;
  overflow: hidden;
  background-color: color-mix(in srgb, var(--color-on-accent) 20%, transparent);
  border-radius: 999px;
}

.lab__track > span {
  display: block;
  height: 100%;
  background-color: var(--color-on-accent);
  border-radius: inherit;
}

.lab__count {
  margin-top: 0.75rem;
  font-size: 1.5rem;
  font-weight: 800;
  line-height: 1.2;
  white-space: nowrap;
}

@media (max-width: 575.98px) {
  .labs {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.75rem;
  }
}

@media (prefers-reduced-motion: reduce) {
  .lab,
  .lab:hover {
    transform: none;
    transition: none;
  }
}
</style>
