<script setup lang="ts">
import { computed } from "vue";

import { formatSimulatorStateSummary, type SimulatorState } from "@/simulators/simulatorState";

import AppIcon from "@/components/AppIcon.vue";

import TaChat from "./TaChat.vue";

/**
 * S13 조교 패널 — A 예외 소유 경로(`components/assistant/**`).
 * S13은 이 props 계약만 지킨다. 질문에는 `experiment_slug`와 현재 `simulator_state`(4KB 이내)를 싣는다.
 * 데스크톱 사이드 패널과 모바일 시트 양쪽에서 쓰이며, 높이가 넘치면 대화 영역 안에서 스크롤한다.
 * 모바일 시트는 닫을 때 패널을 지우므로 대화는 패널 밖에 보관한다(`persist`).
 */
const props = defineProps<{
  experimentSlug: string;
  /** 화면에 보여 줄 실험 이름. slug는 조교 API로만 보낸다. */
  experimentTitle: string;
  simulatorState: SimulatorState | null;
  currentQuestionId: number | null;
  /** 패널 안에 X를 보인다. 모바일 시트는 바깥에 닫기 버튼이 따로 있다. */
  closable?: boolean;
}>();

const emit = defineEmits<{ close: [] }>();

const stateSummary = computed(() =>
  props.simulatorState ? formatSimulatorStateSummary(props.simulatorState) : null,
);
</script>

<template>
  <aside
    class="assistant-panel panel p-3 d-flex flex-column gap-2"
    aria-label="조교 패널"
    data-testid="assistant-panel"
  >
    <div class="d-flex align-items-center justify-content-between gap-2">
      <h2 class="h6 text-ink-strong mb-0">조교</h2>
      <div class="d-flex align-items-center gap-2">
        <span class="small text-ink-subtle">힌트 3단계</span>
        <button
          v-if="closable"
          type="button"
          class="btn btn-outline-light btn-sm assistant-close"
          aria-label="조교 닫기"
          data-testid="assistant-close"
          @click="emit('close')"
        >
          <AppIcon name="cross" />
        </button>
      </div>
    </div>

    <!-- 대화는 실험 slug별로 패널 밖(stores/taConversation)에 둔다. 시트를 닫았다 열어도 이어진다. -->
    <TaChat
      :key="experimentSlug"
      class="assistant-chat"
      :experiment-slug="experimentSlug"
      :simulator-state="simulatorState"
      variant="panel"
      persist
    />

    <div class="small text-ink-muted d-flex flex-column gap-1 pt-2">
      <span v-if="stateSummary" class="text-ink" data-testid="assistant-state-summary">
        지금 보고 있는 화면: <span class="font-mono">{{ stateSummary }}</span>
      </span>
      <span v-else class="text-ink-subtle" data-testid="assistant-state-empty">
        지금 보고 있는 화면: {{ experimentTitle }}
      </span>
      <span
        v-if="currentQuestionId !== null"
        class="text-ink-subtle"
        data-testid="assistant-question-id"
      >
        보고 있는 문항: 예측 문제
      </span>
    </div>
  </aside>
</template>

<style scoped>
.assistant-panel {
  /* 모바일 시트(최대 75vh) 안에서도 패널 자체가 넘치지 않게 한다. */
  max-height: calc(75vh - 4rem);
  min-height: 0;
}

.assistant-close {
  width: var(--touch-min);
  padding: 0;
  border-radius: 50%;
}

/* 힌트 단계: 다른 화면의 탭과 같은 알약 묶음 */
.assistant-panel :deep(.btn-group) {
  padding: 0.25rem;
  background-color: var(--fill);
  border-radius: 1.125rem;
}

.assistant-panel :deep(.btn-group > .btn) {
  margin: 0;
  border: 0;
  border-radius: 0.875rem !important;
}

.assistant-panel :deep(.btn-group > .btn[aria-pressed="false"]) {
  color: var(--color-ink-muted);
  background: none;
}

.assistant-chat {
  flex: 1 1 auto;
  min-height: 0;
}

@media (min-width: 992px) {
  .assistant-panel {
    /*
     * 데스크톱 sticky 열(top 1.5rem). 스크롤하기 전에는 패널이 머리글 아래(약 84px)에서 시작하므로
     * 그 위치에서도 입력창·상태 요약이 화면 안에 들어오게 머리글 높이만큼 더 뺀다.
     */
    max-height: calc(100vh - 7rem);
  }
}
</style>
