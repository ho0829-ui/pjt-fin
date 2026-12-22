<script setup lang="ts" generic="T extends string">
defineProps<{
  name: string;
  label: string;
  options: { value: T; label: string }[];
}>();

const model = defineModel<T | null>({ required: true });
</script>

<template>
  <div class="d-flex flex-column gap-2" role="radiogroup" :aria-label="label">
    <label
      v-for="opt in options"
      :key="opt.value"
      class="choice d-flex align-items-center gap-3 px-3 py-2"
      :class="model === opt.value ? 'is-selected' : ''"
      :data-testid="`${name}-${opt.value}`"
    >
      <input
        type="radio"
        class="form-check-input mt-0"
        :name="name"
        :value="opt.value"
        :checked="model === opt.value"
        @change="model = opt.value"
      />
      <span class="flex-grow-1 text-ink">{{ opt.label }}</span>
      <span v-if="model === opt.value" class="small text-ink-strong">
        <span aria-hidden="true">✓ </span>선택됨
      </span>
    </label>
  </div>
</template>

<style scoped>
.choice {
  min-height: var(--touch-min);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
  background-color: var(--color-card);
  cursor: pointer;
}

.choice.is-selected {
  border-color: var(--color-live);
  box-shadow: inset 0 0 0 1px var(--color-live);
}

.choice:focus-within {
  outline: 2px solid var(--color-live);
  outline-offset: 2px;
}
</style>
