<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";

import { difficultyLabel, formatProgressSummary, sortExperimentsFlagshipFirst } from "./labHelpers";

const props = defineProps<{
  experiments: BuildingExperimentItem[];
  progressBySlug: Record<string, MyProgressItem>;
  showProgress: boolean;
}>();

const orderedExperiments = computed(() => sortExperimentsFlagshipFirst(props.experiments));
</script>

<template>
  <section class="lab-2d-section" aria-label="연구실 2D 실험 목록" data-testid="lab-2d-list">
    <div class="row g-3">
      <div v-for="exp in orderedExperiments" :key="exp.slug" class="col-12 col-md-6 col-lg-4">
        <RouterLink
          :to="`/experiments/${encodeURIComponent(exp.slug)}`"
          class="lab-2d-card text-decoration-none p-3 p-md-4 d-flex flex-column justify-content-between gap-3 h-100"
          :class="{ 'lab-2d-card-flagship': exp.is_flagship }"
          :data-testid="`lab-2d-card-${exp.slug}`"
        >
          <div class="d-flex flex-column gap-2">
            <div class="d-flex flex-wrap align-items-center gap-2">
              <span
                v-if="exp.is_flagship"
                class="badge lab-flagship-badge"
                data-testid="lab-2d-flagship"
              >
                대표
              </span>
              <span class="badge lab-difficulty-badge font-mono" data-testid="lab-2d-difficulty">
                {{ difficultyLabel(exp.difficulty) }}
              </span>
            </div>

            <h2 class="h6 mb-0 text-ink-strong" data-testid="lab-2d-title">
              {{ exp.title }}
            </h2>
          </div>

          <div
            class="d-flex flex-wrap align-items-center justify-content-between gap-2 pt-2 lab-card-footer"
          >
            <span
              v-if="showProgress"
              class="badge lab-status-badge"
              :class="`status-${formatProgressSummary(progressBySlug[exp.slug]).status}`"
              :data-testid="`lab-2d-status-${exp.slug}`"
            >
              <span>{{ formatProgressSummary(progressBySlug[exp.slug]).label }}</span>
              <span
                v-if="formatProgressSummary(progressBySlug[exp.slug]).scoreText"
                class="font-mono ms-1"
              >
                · {{ formatProgressSummary(progressBySlug[exp.slug]).scoreText }}
              </span>
            </span>
            <span v-else class="small text-ink-subtle">실험 바로가기</span>

            <span class="small lab-card-cta" aria-hidden="true">
              {{
                showProgress &&
                formatProgressSummary(progressBySlug[exp.slug]).status === "in_progress"
                  ? "이어서 하기 →"
                  : "실험 시작 →"
              }}
            </span>
          </div>
        </RouterLink>
      </div>
    </div>
  </section>
</template>

<style scoped>
.lab-2d-card {
  min-height: 9.5rem;
  background-color: var(--color-card);
  border: 1px solid
    color-mix(in srgb, var(--lab-accent, var(--color-building-os)) 35%, var(--color-line));
  border-top: 3px solid var(--lab-accent, var(--color-building-os));
  border-radius: var(--panel-radius-sm);
  color: var(--color-ink);
  transition:
    border-color 0.15s ease,
    transform 0.15s ease;
}

.lab-2d-card-flagship {
  border-color: var(--lab-accent, var(--color-building-os));
  background-color: color-mix(
    in srgb,
    var(--lab-accent, var(--color-building-os)) 10%,
    var(--color-card)
  );
}

.lab-2d-card:hover,
.lab-2d-card:focus-visible {
  border-color: var(--lab-accent, var(--color-building-os));
  transform: translateY(-2px);
  outline: none;
}

.lab-2d-card:focus-visible {
  box-shadow: 0 0 0 0.2rem
    color-mix(in srgb, var(--lab-accent, var(--color-building-os)) 45%, transparent);
}

.lab-flagship-badge {
  background-color: color-mix(
    in srgb,
    var(--lab-accent, var(--color-building-os)) 24%,
    transparent
  );
  border: 1px solid var(--lab-accent, var(--color-building-os));
  color: var(--color-ink-strong);
  font-weight: 700;
}

.lab-difficulty-badge {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  color: var(--color-ink-muted);
  font-weight: 500;
}

.lab-card-footer {
  border-top: 1px solid var(--color-line);
}

.lab-status-badge {
  font-weight: 600;
  border: 1px solid var(--color-line);
  background-color: var(--color-device);
  color: var(--color-ink-muted);
}

.lab-status-badge.status-completed {
  background-color: color-mix(in srgb, var(--color-live) 20%, transparent);
  border-color: var(--color-live);
  color: var(--color-ink-strong);
}

.lab-status-badge.status-in_progress {
  background-color: color-mix(
    in srgb,
    var(--lab-accent, var(--color-building-os)) 22%,
    transparent
  );
  border-color: var(--lab-accent, var(--color-building-os));
  color: var(--color-ink-strong);
}

.lab-card-cta {
  color: var(--lab-accent, var(--color-building-os));
  font-weight: 600;
}
</style>
