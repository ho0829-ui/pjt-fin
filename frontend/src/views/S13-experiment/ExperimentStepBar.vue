<script setup lang="ts">
export type ExperimentStep = 1 | 2 | 3 | 4;

interface StepDef {
  step: ExperimentStep;
  label: string;
  /** 아직 열리지 않았을 때 마우스를 올리면 보이는 안내 */
  lockedHint?: string;
}

const STEPS: StepDef[] = [
  { step: 1, label: "설명" },
  { step: 2, label: "실험", lockedHint: "① 설명에서 아래 버튼을 누르면 열려요" },
  { step: 3, label: "문제", lockedHint: "② 실험에서 아래 버튼을 누르면 열려요" },
  { step: 4, label: "결과", lockedHint: "③ 문제를 모두 고르고 아래 버튼을 누르면 열려요" },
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
      :title="item.step > maxReachedStep ? item.lockedHint : undefined"
      :aria-current="item.step === currentStep ? 'step' : undefined"
      :data-testid="`step-btn-${item.step}`"
      @click="handleClick(item.step)"
    >
      <span class="step-pill__no" aria-hidden="true">{{ item.step }}</span>
      {{ item.label }}
    </button>
  </nav>
</template>

<style scoped>
/* 캠퍼스 지도 안내 줄의 순서 표시와 같은 모양 */
.step-pill {
  gap: 0.375rem;
  padding: 0.375rem 0.75rem;
  color: var(--color-ink);
  font-size: 0.875rem;
  background-color: transparent;
  border: 1px solid transparent;
}

.step-pill__no {
  display: inline-grid;
  place-items: center;
  width: 1.375rem;
  height: 1.375rem;
  color: var(--color-ink-strong);
  font-weight: 700;
  border: 1px solid var(--exp-accent, var(--color-building-os));
  border-radius: 50%;
}

.step-pill-visited:hover:not(:disabled) {
  color: var(--color-ink-strong);
  border-color: var(--color-line);
}

.step-pill-active {
  color: var(--color-ink-strong);
  font-weight: 700;
}

.step-pill-active .step-pill__no {
  color: var(--color-on-accent);
  background-color: var(--exp-accent, var(--color-building-os));
}

.step-pill-locked {
  cursor: not-allowed;
  opacity: 0.55;
}

.step-pill-locked .step-pill__no {
  border-color: var(--color-ink-subtle);
}

@media (max-width: 767.98px) {
  .step-pill {
    padding-inline: 0.25rem;
  }
}
</style>
