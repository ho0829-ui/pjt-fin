<script setup lang="ts">
import AppIcon from "@/components/AppIcon.vue";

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
  <div class="state-message" data-testid="empty-state">
    <span class="tile tile--lg mb-2"><AppIcon name="flask" /></span>
    <p class="state-message__title fw-bold text-ink-strong mb-0">{{ title }}</p>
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
