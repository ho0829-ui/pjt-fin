<script setup lang="ts">
defineEmits<{
  resume: [];
  restart: [];
}>();
</script>

<template>
  <div
    class="resume-banner p-3 mb-3 d-flex flex-wrap align-items-center justify-content-between gap-2"
    role="region"
    aria-label="이어하기 선택"
    data-testid="resume-banner"
  >
    <span class="small text-ink">
      이전에 진행하던 기록이 있어요. 이어서 할까요? 이어서 하지 않으면 새 기록으로 바뀌어요.
    </span>
    <div class="d-flex gap-2">
      <button
        type="button"
        class="btn btn-sm accent-btn"
        data-testid="resume-continue-btn"
        @click="$emit('resume')"
      >
        이어서 하기
      </button>
      <button
        type="button"
        class="btn btn-outline-light btn-sm"
        data-testid="resume-restart-btn"
        @click="$emit('restart')"
      >
        처음부터
      </button>
    </div>
  </div>
</template>

<style scoped>
.resume-banner {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}
</style>
