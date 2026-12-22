<script setup lang="ts">
import { computed } from "vue";

import type { ApiError } from "@/api/errors";
import AppIcon from "@/components/AppIcon.vue";

interface Props {
  error: ApiError;
  title?: string;
  retryLabel?: string;
  showRetry?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
  title: "문제가 생겼어요",
  retryLabel: "다시 시도",
  showRetry: true,
});

const emit = defineEmits<{
  retry: [];
}>();

const description = computed(() => {
  switch (props.error.code) {
    case "NETWORK_ERROR":
      return "서버에 연결하지 못했어요. 네트워크 상태를 확인한 뒤 다시 시도해 주세요.";
    case "INTERNAL_ERROR":
      return "서버에서 오류가 발생했어요. 잠시 후 다시 시도해 주세요.";
    case "SERVICE_UNAVAILABLE":
      return "서비스가 일시적으로 혼잡하거나 점검 중이에요. 잠시 후 다시 시도해 주세요.";
    case "RATE_LIMITED":
      return props.error.retryAfter != null
        ? `요청이 너무 많아요. ${props.error.retryAfter}초 후 다시 시도해 주세요.`
        : "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.";
    case "NOT_FOUND":
      return "요청한 내용을 찾을 수 없어요.";
    case "FORBIDDEN":
      return "이 작업을 수행할 권한이 없어요.";
    case "AUTH_REQUIRED":
      return "로그인이 필요해요.";
    default:
      return props.error.message || "잠시 후 다시 시도해 주세요.";
  }
});
</script>

<template>
  <div
    v-if="error.code !== 'CANCELED'"
    role="alert"
    class="state-message state-message--error"
    data-testid="error-state"
  >
    <span class="tile tile--lg mb-2"><AppIcon name="alert" /></span>
    <p class="state-message__title fw-bold text-ink-strong mb-0">{{ title }}</p>
    <p class="small text-ink-muted mb-0">{{ description }}</p>
    <p v-if="error.traceId" class="font-mono small text-ink-subtle mb-0" data-testid="error-trace">
      {{ error.code }} · {{ error.traceId }}
    </p>
    <div v-if="$slots.action || showRetry" class="mt-2 d-flex gap-2">
      <slot name="action">
        <button
          v-if="showRetry"
          type="button"
          class="btn btn-outline-light btn-sm"
          data-testid="error-retry"
          @click="emit('retry')"
        >
          {{ retryLabel }}
        </button>
      </slot>
    </div>
  </div>
</template>
