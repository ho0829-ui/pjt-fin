<script setup lang="ts">
interface Props {
  title: string;
  description?: string;
  actionLabel?: string;
}

defineProps<Props>();

const emit = defineEmits<{
  action: [];
}>();
</script>

<template>
  <div class="d-flex flex-column align-items-start gap-2 p-4" data-testid="empty-state">
    <p class="fw-semibold text-ink-strong mb-0">{{ title }}</p>
    <p v-if="description" class="small text-ink-muted mb-0">{{ description }}</p>
    <div v-if="$slots.action || actionLabel" class="mt-2">
      <slot name="action">
        <button
          v-if="actionLabel"
          type="button"
          class="btn btn-outline-light btn-sm"
          @click="emit('action')"
        >
          {{ actionLabel }}
        </button>
      </slot>
    </div>
  </div>
</template>
