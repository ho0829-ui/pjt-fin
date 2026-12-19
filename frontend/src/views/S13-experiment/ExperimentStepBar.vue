<script setup lang="ts">
export type ExperimentStep = 1 | 2 | 3 | 4;

interface StepDef {
  step: ExperimentStep;
  label: string;
}

const STEPS: StepDef[] = [
  { step: 1, label: "① 설명" },
  { step: 2, label: "② 예측" },
  { step: 3, label: "③ 조작" },
  { step: 4, label: "④ 결과" },
];

const props = defineProps<{
  currentStep: ExperimentStep;
  maxReachedStep: ExperimentStep;
}>();

const emit = defineEmits<{
  select: [step: ExperimentStep];
}>();

function isClickable(step: ExperimentStep): boolean {
  return step <= props.maxReachedStep && step !== props.currentStep;
}

function handleClick(step: ExperimentStep): void {
  if (isClickable(step)) {
    emit("select", step);
  }
}
</script>

<template>
  <nav aria-label="실험 단계" class="d-flex flex-wrap gap-2" data-testid="experiment-step-bar">
    <button
      v-for="item in STEPS"
      :key="item.step"
      type="button"
      class="btn btn-sm step-pill"
      :class="{
        'step-pill-active': item.step === currentStep,
        'step-pill-visited': item.step < currentStep || isClickable(item.step),
        'step-pill-locked': item.step > maxReachedStep,
      }"
      :disabled="item.step > maxReachedStep"
      :aria-current="item.step === currentStep ? 'step' : undefined"
      :data-testid="`step-btn-${item.step}`"
      @click="handleClick(item.step)"
    >
      {{ item.label }}
    </button>
  </nav>
</template>

<style scoped>
.step-pill {
  border-radius: 999px;
  padding: 0.375rem 0.9rem;
  font-size: 0.875rem;
  border: 1px solid var(--panel-border);
  background-color: var(--color-card);
  color: var(--color-ink-muted);
}

.step-pill-visited {
  color: var(--color-ink);
  border-color: var(--color-line);
}

.step-pill-visited:hover:not(:disabled) {
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-ink-strong);
}

.step-pill-active {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}

.step-pill-locked {
  opacity: 0.55;
  cursor: not-allowed;
}
</style>
