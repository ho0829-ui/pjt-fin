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
  <div class="d-flex flex-column flex-lg-row gap-4" data-testid="s20-summary">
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
        <text x="50" y="55" text-anchor="middle" class="ring-text">{{ overall.percent }}%</text>
      </svg>
      <div>
        <p class="small text-ink-muted mb-1">전체 진척도</p>
        <p class="h5 mb-0 text-ink-strong" data-testid="s20-overall">
          {{ overall.completed }} / {{ overall.total }} 실험 완료
        </p>
      </div>
    </div>

    <ul class="list-unstyled flex-grow-1 d-flex flex-column gap-2 mb-0" data-testid="s20-bars">
      <li v-for="b in summary.progress.buildings" :key="b.slug" :data-testid="`s20-bar-${b.slug}`">
        <div class="d-flex justify-content-between small">
          <span class="text-ink">{{ b.name }}</span>
          <span class="text-ink-muted">{{ b.completed }}/{{ b.total }} · {{ b.percent }}%</span>
        </div>
        <div
          class="bar"
          role="progressbar"
          :aria-label="`${b.name} 진척도`"
          :aria-valuenow="b.percent"
          aria-valuemin="0"
          aria-valuemax="100"
        >
          <div
            class="bar-fill"
            :style="{ width: `${b.percent}%`, background: buildingColor(b.slug) }"
          />
        </div>
      </li>
    </ul>

    <dl class="stats d-grid gap-2 mb-0">
      <div class="stat">
        <dt class="small text-ink-muted">오늘의 복습</dt>
        <dd class="mb-0">
          <RouterLink to="/campus/terminal/home" class="stat-link" data-testid="s20-due-reviews">
            {{ summary.due_reviews_count }}개
          </RouterLink>
        </dd>
      </div>
      <div class="stat">
        <dt class="small text-ink-muted">게시글</dt>
        <dd class="mb-0 text-ink-strong" data-testid="s20-posts-count">
          {{ summary.posts_count }}
        </dd>
      </div>
      <div class="stat">
        <dt class="small text-ink-muted">팔로잉</dt>
        <dd class="mb-0 text-ink-strong" data-testid="s20-following-count">
          {{ summary.following_count }}
        </dd>
      </div>
      <div class="stat">
        <dt class="small text-ink-muted">팔로워</dt>
        <dd class="mb-0 text-ink-strong" data-testid="s20-followers-count">
          {{ summary.followers_count }}
        </dd>
      </div>
    </dl>
  </div>
</template>

<style scoped>
.ring-track {
  fill: none;
  stroke: var(--color-line);
  stroke-width: 10;
}

.ring-value {
  fill: none;
  stroke: var(--color-building-my-lab);
  stroke-width: 10;
  stroke-linecap: round;
}

.ring-text {
  fill: var(--color-ink-strong);
  font-family: var(--font-heading);
  font-size: 20px;
  font-weight: 600;
}

.bar {
  height: 8px;
  border-radius: 999px;
  background: var(--color-line);
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  border-radius: 999px;
}

.stats {
  grid-template-columns: repeat(2, minmax(6rem, 1fr));
}

.stat dd {
  font-family: var(--font-heading);
  font-size: 1.25rem;
}

.stat-link {
  color: var(--color-ink-strong);
}
</style>
