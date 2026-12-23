<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";

import LabExperimentSummary from "./LabExperimentSummary.vue";
import { formatProgressSummary, sortExperimentsFlagshipFirst } from "./labHelpers";

const props = defineProps<{
  experiments: BuildingExperimentItem[];
  progressBySlug: Record<string, MyProgressItem>;
  showProgress: boolean;
}>();

const orderedExperiments = computed(() => sortExperimentsFlagshipFirst(props.experiments));

function ctaLabel(slug: string): string {
  const status = formatProgressSummary(props.progressBySlug[slug]).status;
  return props.showProgress && status === "in_progress" ? "이어서 하기" : "실험 시작";
}
</script>

<template>
  <section aria-label="연구실 2D 실험 목록" data-testid="lab-2d-list">
    <ul class="lab-2d-grid">
      <li v-for="exp in orderedExperiments" :key="exp.slug">
        <RouterLink
          :to="`/experiments/${encodeURIComponent(exp.slug)}`"
          class="lab-2d-card"
          :class="{ 'lab-2d-card--banner': exp.is_flagship }"
          :data-testid="`lab-2d-card-${exp.slug}`"
        >
          <LabExperimentSummary
            :experiment="exp"
            :progress="progressBySlug[exp.slug]"
            :show-progress="showProgress"
            :banner="Boolean(exp.is_flagship)"
            heading
            concepts
            testid="lab-2d"
            :status-testid="`lab-2d-status-${exp.slug}`"
          />
          <span v-if="!exp.is_flagship" class="lab-2d-card__cta" aria-hidden="true">
            {{ ctaLabel(exp.slug) }}
          </span>
        </RouterLink>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.lab-2d-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 20rem), 1fr));
  gap: 1rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.lab-2d-card {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  justify-content: space-between;
  height: 100%;
  padding: 1.125rem;
  color: var(--color-ink);
  text-decoration: none;
  background-color: var(--color-card);
  border-radius: 1.25rem;
  transition: transform 0.15s ease;
}

.lab-2d-card--banner {
  padding: 0;
}

.lab-2d-card:hover {
  transform: translateY(-3px);
}

.lab-2d-card:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 3px;
}

.lab-2d-card__cta {
  display: grid;
  place-items: center;
  min-height: var(--touch-min);
  color: var(--color-ink-strong);
  font-weight: 700;
  background-color: color-mix(
    in srgb,
    var(--lab-accent, var(--color-building-os)) 18%,
    transparent
  );
  border-radius: 0.875rem;
}

.lab-2d-card:hover .lab-2d-card__cta {
  color: var(--color-on-accent);
  background-color: var(--lab-accent, var(--color-building-os));
}

@media (min-width: 992px) {
  .lab-2d-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (prefers-reduced-motion: reduce) {
  .lab-2d-card {
    transition: none;
  }
}
</style>
