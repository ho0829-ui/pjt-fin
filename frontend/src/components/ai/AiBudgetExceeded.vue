<script setup lang="ts">
interface Props {
  fallbackHint?: string | null;
  titleAs?: "p" | "h1" | "h2" | "h3";
}

withDefaults(defineProps<Props>(), {
  fallbackHint: null,
  titleAs: "p",
});
</script>

<template>
  <div
    role="status"
    class="d-flex flex-column align-items-start gap-3 p-4"
    data-testid="ai-budget-exceeded"
  >
    <component :is="titleAs" class="h5 fw-semibold text-ink-strong mb-0">
      오늘 AI 사용 한도에 도달했어요
    </component>

    <div
      v-if="fallbackHint"
      class="w-100 rounded border border-line bg-surface-card p-3"
      data-testid="ai-fallback-hint"
    >
      <p class="small text-ink-subtle mb-1">대신 기본 힌트를 보여 드려요</p>
      <p class="small text-ink mb-0">{{ fallbackHint }}</p>
    </div>

    <p v-else class="small text-ink-muted mb-0">
      실험의 단계별 힌트를 이용해 주세요. 내일 다시 질문할 수 있어요.
    </p>

    <div v-if="$slots.default" class="d-flex flex-wrap gap-2">
      <slot />
    </div>
  </div>
</template>
