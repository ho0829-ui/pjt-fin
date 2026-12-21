<script setup lang="ts">
import type { ApiError } from "@/api/errors";

defineProps<{
  hasMore: boolean;
  loading: boolean;
  error: ApiError | null;
  testid: string;
}>();

const emit = defineEmits<{ more: [] }>();
</script>

<template>
  <div v-if="hasMore || error" class="d-flex flex-column align-items-center gap-2 pt-3">
    <p
      v-if="error"
      class="small text-ink-muted mb-0"
      role="alert"
      :data-testid="`${testid}-more-error`"
    >
      더 불러오지 못했어요.
    </p>
    <button
      v-if="hasMore"
      type="button"
      class="btn btn-outline-light btn-sm touch-btn"
      :disabled="loading"
      :data-testid="`${testid}-more`"
      @click="emit('more')"
    >
      {{ loading ? "불러오는 중…" : error ? "다시 시도" : "더 보기" }}
    </button>
  </div>
</template>
