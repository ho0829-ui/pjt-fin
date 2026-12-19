<script setup lang="ts">
interface Props {
  label?: string;
  variant?: "spinner" | "skeleton";
}

withDefaults(defineProps<Props>(), {
  label: "불러오는 중…",
  variant: "spinner",
});
</script>

<template>
  <div
    role="status"
    aria-live="polite"
    class="d-flex flex-column gap-2 p-4 text-ink-muted"
    data-testid="loading-state"
  >
    <div v-if="variant === 'skeleton'" class="placeholder-glow w-100" aria-hidden="true">
      <span class="placeholder col-6 mb-2 d-block rounded" />
      <span class="placeholder col-10 mb-2 d-block rounded" />
      <span class="placeholder col-8 d-block rounded" />
    </div>
    <div v-else class="d-flex align-items-center gap-3">
      <span class="spinner-border spinner-border-sm text-ink-muted" aria-hidden="true" />
      <span>{{ label }}</span>
    </div>
    <span v-if="variant === 'skeleton'" class="visually-hidden">{{ label }}</span>
  </div>
</template>
