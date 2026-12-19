<script setup lang="ts">
import { computed } from "vue";

import { evaluatePasswordStrength } from "./policy";

interface Props {
  password: string;
  hintId?: string;
}

const props = defineProps<Props>();

const strength = computed(() => evaluatePasswordStrength(props.password));

const barClass = computed(() => {
  switch (strength.value.level) {
    case "strong":
      return "bg-success";
    case "medium":
      return "bg-warning";
    default:
      return "bg-danger";
  }
});
</script>

<template>
  <div class="mt-2" data-testid="password-strength">
    <div class="d-flex justify-content-between align-items-center mb-1">
      <span class="small text-ink-subtle">비밀번호 강도</span>
      <span class="small fw-semibold text-ink" aria-live="polite" data-testid="strength-label">
        {{ password ? strength.label : "미입력" }}
      </span>
    </div>
    <div
      class="progress auth-strength-track"
      role="progressbar"
      aria-label="비밀번호 강도"
      :aria-valuenow="strength.percent"
      aria-valuemin="0"
      aria-valuemax="100"
    >
      <div class="progress-bar" :class="barClass" :style="{ width: `${strength.percent}%` }" />
    </div>
    <p
      v-if="password && strength.hint"
      :id="hintId"
      class="small text-ink-muted mt-1 mb-0"
      data-testid="strength-hint"
    >
      {{ strength.hint }}
    </p>
  </div>
</template>

<style scoped>
.auth-strength-track {
  height: 6px;
  background-color: var(--color-card);
}
</style>
