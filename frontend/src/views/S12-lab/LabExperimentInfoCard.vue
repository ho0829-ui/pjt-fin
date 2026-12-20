<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";

import { difficultyLabel, formatProgressSummary } from "./labHelpers";

const props = defineProps<{
  experiment: BuildingExperimentItem;
  progress?: MyProgressItem | null;
  showProgress: boolean;
}>();

const emit = defineEmits<{
  close: [];
}>();

const summary = computed(() => formatProgressSummary(props.progress));

const ctaLabel = computed(() =>
  props.showProgress && summary.value.status === "in_progress" ? "이어서 하기" : "실험 시작",
);
</script>

<template>
  <aside
    class="info-card p-3 p-md-4 d-flex flex-column gap-3"
    aria-label="선택한 실험대 정보"
    aria-live="polite"
    aria-atomic="true"
    data-testid="lab-info-card"
  >
    <div class="d-flex align-items-start justify-content-between gap-2">
      <div class="d-flex flex-column gap-2">
        <div class="d-flex flex-wrap align-items-center gap-2">
          <span
            v-if="experiment.is_flagship"
            class="badge info-flagship-badge"
            data-testid="lab-info-flagship"
          >
            대표 실험
          </span>
          <span class="badge info-meta-badge font-mono" data-testid="lab-info-difficulty">
            {{ difficultyLabel(experiment.difficulty) }}
          </span>
          <span
            v-if="showProgress"
            class="badge info-status-badge"
            :class="`status-${summary.status}`"
            data-testid="lab-info-status"
          >
            <span>{{ summary.label }}</span>
            <span v-if="summary.scoreText" class="font-mono ms-1">· {{ summary.scoreText }}</span>
          </span>
        </div>

        <h2 class="h5 mb-0 text-ink-strong" data-testid="lab-info-title">
          {{ experiment.title }}
        </h2>
      </div>

      <button
        type="button"
        class="btn btn-outline-light btn-sm info-close-btn"
        aria-label="정보 카드 닫기"
        data-testid="lab-info-close"
        @click="emit('close')"
      >
        닫기
      </button>
    </div>

    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
      <span class="small text-ink-muted font-mono" data-testid="lab-info-type">
        {{ experiment.type_key }}
      </span>
      <RouterLink
        :to="`/experiments/${encodeURIComponent(experiment.slug)}`"
        class="btn info-start-btn"
        data-testid="lab-info-start"
      >
        {{ ctaLabel }} →
      </RouterLink>
    </div>
  </aside>
</template>

<style scoped>
.info-card {
  background-color: var(--panel-bg);
  border: 1px solid var(--lab-accent, var(--color-building-os));
  border-radius: var(--panel-radius);
  backdrop-filter: blur(8px);
}

.info-flagship-badge {
  background-color: color-mix(
    in srgb,
    var(--lab-accent, var(--color-building-os)) 24%,
    transparent
  );
  border: 1px solid var(--lab-accent, var(--color-building-os));
  color: var(--color-ink-strong);
  font-weight: 700;
}

.info-meta-badge,
.info-status-badge {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  color: var(--color-ink-muted);
  font-weight: 500;
}

.info-status-badge.status-completed {
  background-color: color-mix(in srgb, var(--color-live) 20%, transparent);
  border-color: var(--color-live);
  color: var(--color-ink-strong);
}

.info-status-badge.status-in_progress {
  background-color: color-mix(
    in srgb,
    var(--lab-accent, var(--color-building-os)) 22%,
    transparent
  );
  border-color: var(--lab-accent, var(--color-building-os));
  color: var(--color-ink-strong);
}

.info-close-btn,
.info-start-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
}

.info-start-btn {
  background-color: var(--lab-accent, var(--color-building-os));
  border-color: var(--lab-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
  padding: 0 1.25rem;
}
</style>
