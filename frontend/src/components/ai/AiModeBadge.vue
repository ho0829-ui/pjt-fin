<script setup lang="ts">
interface Props {
  aiMode?: "mock" | "live" | string | null;
}

defineProps<Props>();
</script>

<template>
  <span
    v-if="aiMode === 'mock'"
    class="badge rounded-pill border border-line text-ink-muted font-mono fw-normal"
    title="GMS 연결 전이라 실제 모델 대신 정해진 답을 보여줘요"
    data-testid="ai-mode-badge"
  >
    목업 모드
  </span>
</template>
