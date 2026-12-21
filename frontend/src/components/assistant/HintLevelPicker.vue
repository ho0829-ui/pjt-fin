<script setup lang="ts">
import { nextTick, ref } from "vue";

import type { TaHintLevel } from "@/api/assistant";

/**
 * 힌트 단계 선택(06-ai.md §1): 1 되묻기 / 2 개념 힌트 / 3 정답 보기.
 * 3단계는 "정답 보기" 확인을 한 번 거친 뒤에만 선택된다.
 */
const props = withDefaults(defineProps<{ modelValue: TaHintLevel; disabled?: boolean }>(), {
  disabled: false,
});

const emit = defineEmits<{
  "update:modelValue": [level: TaHintLevel];
}>();

interface HintLevelOption {
  level: TaHintLevel;
  label: string;
  description: string;
}

const LEVELS: HintLevelOption[] = [
  { level: 1, label: "1 되묻기", description: "스스로 생각할 수 있게 되물어요" },
  { level: 2, label: "2 개념 힌트", description: "관련 개념과 실험을 알려 줘요" },
  { level: 3, label: "3 정답 보기", description: "정답과 설명, 출처를 보여 줘요" },
];

const confirming = ref(false);
const confirmBtnRef = ref<HTMLButtonElement | null>(null);
const levelBtnRefs = ref<HTMLButtonElement[]>([]);

async function choose(level: TaHintLevel): Promise<void> {
  if (props.disabled) return;
  if (level === 3 && props.modelValue !== 3) {
    confirming.value = true;
    await nextTick();
    confirmBtnRef.value?.focus();
    return;
  }
  confirming.value = false;
  emit("update:modelValue", level);
}

function confirmAnswer(): void {
  confirming.value = false;
  emit("update:modelValue", 3);
}

async function cancelConfirm(): Promise<void> {
  confirming.value = false;
  await nextTick();
  levelBtnRefs.value[2]?.focus();
}
</script>

<template>
  <div class="d-flex flex-column gap-2" data-testid="hint-level-picker">
    <div class="btn-group btn-group-sm w-100" role="group" aria-label="힌트 단계">
      <button
        v-for="option in LEVELS"
        :key="option.level"
        ref="levelBtnRefs"
        type="button"
        class="btn hint-level-btn"
        :class="modelValue === option.level ? 'btn-light' : 'btn-outline-secondary'"
        :aria-pressed="modelValue === option.level"
        :title="option.description"
        :disabled="disabled"
        :data-testid="`hint-level-${option.level}`"
        @click="choose(option.level)"
      >
        {{ option.label }}
      </button>
    </div>

    <div
      v-if="confirming"
      class="hint-confirm p-2 d-flex flex-column gap-2"
      role="group"
      aria-label="정답 보기 확인"
      data-testid="hint-level-confirm"
      @keydown.esc.stop.prevent="cancelConfirm"
    >
      <p class="small text-ink mb-0">
        정답과 설명을 바로 볼까요? 1·2단계 힌트로 먼저 생각해 보면 더 오래 기억에 남아요.
      </p>
      <div class="d-flex gap-2">
        <button
          ref="confirmBtnRef"
          type="button"
          class="btn btn-sm btn-light"
          data-testid="hint-level-confirm-yes"
          @click="confirmAnswer"
        >
          정답 보기
        </button>
        <button
          type="button"
          class="btn btn-sm btn-outline-secondary"
          data-testid="hint-level-confirm-no"
          @click="cancelConfirm"
        >
          취소
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* 높이는 전역 .btn의 터치 최소 크기(--touch-min, 44px)를 따른다. */
.hint-level-btn {
  white-space: nowrap;
}

.hint-confirm {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}
</style>
