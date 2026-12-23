<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";

import LabExperimentSummary from "./LabExperimentSummary.vue";
import { formatProgressSummary } from "./labHelpers";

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
    class="info-card"
    aria-label="선택한 실험대 정보"
    aria-live="polite"
    aria-atomic="true"
    data-testid="lab-info-card"
  >
    <LabExperimentSummary
      class="info-card__summary"
      :experiment="experiment"
      :progress="progress"
      :show-progress="showProgress"
      heading
      concepts
      testid="lab-info"
      status-testid="lab-info-status"
    />
    <div class="d-flex gap-2">
      <button
        type="button"
        class="btn info-close-btn"
        aria-label="정보 카드 닫기"
        data-testid="lab-info-close"
        @click="emit('close')"
      >
        닫기
      </button>
      <RouterLink
        :to="`/experiments/${encodeURIComponent(experiment.slug)}`"
        class="btn info-start-btn"
        data-testid="lab-info-start"
      >
        {{ ctaLabel }}
      </RouterLink>
    </div>
  </aside>
</template>

<style scoped>
.info-card {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  padding: 1.125rem;
  background-color: var(--panel-bg);
  border-radius: 1.5rem;
  box-shadow: 0 12px 32px color-mix(in srgb, black 20%, transparent);
  backdrop-filter: blur(12px);
}

.info-close-btn,
.info-start-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: var(--touch-min);
  font-weight: 700;
  border: 0;
  border-radius: 0.875rem;
}

.info-close-btn {
  color: var(--color-ink-strong);
  background-color: color-mix(in srgb, var(--color-ink-strong) 10%, transparent);
}

.info-start-btn {
  flex: 1 1 auto;
  color: var(--color-on-accent);
  background-color: var(--lab-accent, var(--color-building-os));
}

.info-start-btn:hover {
  color: var(--color-on-accent);
  background-color: color-mix(in srgb, var(--lab-accent, var(--color-building-os)) 82%, white);
}
</style>
