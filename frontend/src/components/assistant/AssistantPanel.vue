<script setup lang="ts">
import { computed } from "vue";

import { formatSimulatorStateSummary, type SimulatorState } from "@/simulators/simulatorState";

/**
 * 조교 패널 자리(placeholder) — A 예외 소유 경로(`components/assistant/**`).
 * S13은 이 props 계약만 지키며, 실제 조교 대화·SSE 기능은 A(F-TA)가 구현한다.
 */
const props = defineProps<{
  experimentSlug: string;
  simulatorState: SimulatorState | null;
  currentQuestionId: number | null;
}>();

const stateSummary = computed(() =>
  props.simulatorState ? formatSimulatorStateSummary(props.simulatorState) : null,
);
</script>

<template>
  <aside
    class="assistant-panel panel p-4 d-flex flex-column gap-3"
    aria-label="조교 패널"
    data-testid="assistant-panel"
  >
    <div class="d-flex align-items-center justify-content-between gap-2">
      <h2 class="h6 text-ink-strong mb-0">조교</h2>
      <span class="badge bg-surface-card text-ink-subtle border small">준비 중</span>
    </div>

    <div class="assistant-placeholder-box p-3 d-flex flex-column gap-2">
      <p class="fw-semibold text-ink-strong mb-0" data-testid="assistant-status">
        조교 연결 준비 중
      </p>
      <p class="small text-ink-muted mb-0">
        실험 진행 상태를 바탕으로 3단계 힌트를 안내하는 AI 조교가 곧 연결돼요.
      </p>
    </div>

    <div class="small text-ink-muted d-flex flex-column gap-1 border-top border-line pt-3">
      <span v-if="stateSummary" class="text-ink" data-testid="assistant-state-summary">
        지금 보고 있는 화면: <span class="font-mono">{{ stateSummary }}</span>
      </span>
      <span v-else class="text-ink-subtle" data-testid="assistant-state-empty">
        지금 보고 있는 화면: 실험 {{ experimentSlug }}
      </span>
      <span
        v-if="currentQuestionId !== null"
        class="text-ink-subtle"
        data-testid="assistant-question-id"
      >
        보고 있는 예측 문제: 문항 {{ currentQuestionId }}
      </span>
    </div>
  </aside>
</template>

<style scoped>
.assistant-panel {
  height: 100%;
}

.assistant-placeholder-box {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}
</style>
