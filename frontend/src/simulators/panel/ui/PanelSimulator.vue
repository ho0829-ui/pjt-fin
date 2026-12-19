<script setup lang="ts">
import { computed, ref, watch } from "vue";

import MarkdownView from "@/components/markdown/MarkdownView.vue";
import { EmptyState } from "@/components/states";
import type { PanelConfig } from "@/simulators/config.generated";
import type { PanelSimulatorState } from "@/simulators/simulatorState";

const props = withDefaults(
  defineProps<{
    config: PanelConfig;
    initialStep?: number;
  }>(),
  {
    initialStep: 0,
  },
);

const emit = defineEmits<{
  stateChange: [state: PanelSimulatorState];
}>();

const steps = computed(() => (Array.isArray(props.config?.steps) ? props.config.steps : []));

function clampStep(index: number): number {
  if (steps.value.length === 0) return 0;
  return Math.max(0, Math.min(Math.trunc(index), steps.value.length - 1));
}

const currentStep = ref(clampStep(props.initialStep));

const activeCard = computed(() => steps.value[currentStep.value] ?? null);

function buildState(): PanelSimulatorState {
  return {
    type: "panel",
    config: props.config,
    t: 0,
    step: currentStep.value,
  };
}

function goPrev(): void {
  if (currentStep.value <= 0) return;
  currentStep.value -= 1;
  emit("stateChange", buildState());
}

function goNext(): void {
  if (currentStep.value >= steps.value.length - 1) return;
  currentStep.value += 1;
  emit("stateChange", buildState());
}

watch(
  () => [props.config, props.initialStep] as const,
  ([, nextInitial]) => {
    currentStep.value = clampStep(nextInitial);
  },
);

defineExpose({
  getSimulatorState: buildState,
});
</script>

<template>
  <div class="d-flex flex-column gap-3" data-testid="panel-simulator">
    <EmptyState
      v-if="steps.length === 0"
      title="단계 카드가 없어요"
      description="이 실험에 등록된 단계 설명이 아직 없어요."
    />

    <template v-else-if="activeCard">
      <div class="d-flex align-items-center justify-content-between gap-2">
        <span class="badge bg-surface-card text-ink border font-mono" data-testid="panel-counter">
          {{ currentStep + 1 }} / {{ steps.length }}
        </span>
      </div>

      <article class="step-card p-4 d-flex flex-column gap-3" data-testid="panel-card">
        <h2 class="h5 text-ink-strong mb-0" data-testid="panel-card-title">
          {{ activeCard.title }}
        </h2>

        <MarkdownView :source="activeCard.body" />

        <figure v-if="activeCard.image" class="mb-0 d-flex flex-column gap-2">
          <img
            :src="activeCard.image"
            :alt="activeCard.caption || activeCard.title"
            class="img-fluid rounded border border-line"
            data-testid="panel-card-image"
          />
          <figcaption
            v-if="activeCard.caption"
            class="small text-ink-subtle"
            data-testid="panel-card-caption"
          >
            {{ activeCard.caption }}
          </figcaption>
        </figure>
      </article>

      <div class="d-flex align-items-center justify-content-between gap-2">
        <button
          type="button"
          class="btn btn-outline-light"
          :disabled="currentStep === 0"
          data-testid="panel-prev-btn"
          @click="goPrev"
        >
          ← 이전
        </button>
        <button
          type="button"
          class="btn accent-btn"
          :disabled="currentStep >= steps.length - 1"
          data-testid="panel-next-btn"
          @click="goNext"
        >
          다음 →
        </button>
      </div>
    </template>
  </div>
</template>

<style scoped>
.step-card {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}
</style>
