<script setup lang="ts">
import { SPEED_OPTIONS } from "./useFramePlayback";

defineProps<{
  /** data-testid 접두사 (예: "db" → db-play-btn) */
  testPrefix: string;
  playing: boolean;
  canPlay: boolean;
  isFinished: boolean;
}>();

const speedIndex = defineModel<number>("speedIndex", { required: true });

defineEmits<{ toggle: []; step: []; finish: []; reset: [] }>();
</script>

<template>
  <div class="d-flex flex-wrap align-items-center gap-2">
    <button
      type="button"
      class="btn accent-btn"
      :disabled="!canPlay"
      :data-testid="`${testPrefix}-play-btn`"
      @click="$emit('toggle')"
    >
      {{ playing ? "일시정지" : isFinished && canPlay ? "↻ 다시 실행" : "▶ 실행" }}
    </button>

    <div class="btn-group" role="group" aria-label="재생 속도">
      <button
        v-for="(speed, idx) in SPEED_OPTIONS"
        :key="speed.label"
        type="button"
        class="btn btn-outline-light btn-sm"
        :class="{ active: speedIndex === idx }"
        :aria-pressed="speedIndex === idx"
        @click="speedIndex = idx"
      >
        {{ speed.label }}
      </button>
    </div>

    <button
      type="button"
      class="btn btn-outline-light"
      :disabled="!canPlay || isFinished"
      :data-testid="`${testPrefix}-step-btn`"
      @click="$emit('step')"
    >
      한 단계
    </button>
    <button
      type="button"
      class="btn btn-outline-light"
      :disabled="!canPlay || isFinished"
      :data-testid="`${testPrefix}-finish-btn`"
      @click="$emit('finish')"
    >
      끝까지
    </button>
    <button
      type="button"
      class="btn btn-outline-light"
      :disabled="!canPlay"
      :data-testid="`${testPrefix}-reset-btn`"
      @click="$emit('reset')"
    >
      초기화
    </button>
  </div>
</template>

<style scoped>
.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-on-accent);
  font-weight: 700;
}
</style>
