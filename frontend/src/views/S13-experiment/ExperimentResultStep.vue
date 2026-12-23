<script setup lang="ts">
import { computed, onMounted } from "vue";
import { RouterLink } from "vue-router";

import type { ApiError } from "@/api/errors";
import type { ExperimentMisconceptionPublic } from "@/api/experiments";
import InlineText from "@/components/markdown/InlineText.vue";
import { simulatorMetricBoxes } from "@/simulators/metricBoxes";

import {
  formatAnswerLabel,
  type AttemptState,
  type ExperimentQuestion,
  type SavedQuizAnswer,
  type SimulatorMetricsSummary,
} from "./quizTypes";

const props = withDefaults(
  defineProps<{
    experimentSlug: string;
    questions: ExperimentQuestion[];
    answers: Record<number, SavedQuizAnswer>;
    attemptStates: Record<number, AttemptState>;
    metrics: SimulatorMetricsSummary | null;
    misconceptions: ExperimentMisconceptionPublic[];
    assignmentId?: number | null;
  }>(),
  {
    assignmentId: null,
  },
);

const emit = defineEmits<{
  submitPending: [];
  retry: [question: ExperimentQuestion];
}>();

const answeredQuestions = computed(() =>
  props.questions.filter((q) => props.answers[q.id]?.answer !== undefined),
);

/** 채점 중에는 다음 화면으로 보내지 않는다. "④ 결과 확인하기"를 두 번 누르면 이 자리가 눌린다. */
const isGrading = computed(() =>
  answeredQuestions.value.some((q) => props.attemptStates[q.id]?.status === "submitting"),
);

const metricBoxes = computed(() => simulatorMetricBoxes(props.metrics));

const resultLink = computed(() => {
  const path = `/experiments/${props.experimentSlug}/result`;
  if (
    props.assignmentId !== null &&
    Number.isInteger(props.assignmentId) &&
    props.assignmentId > 0
  ) {
    return { path, query: { assignment: String(props.assignmentId) } };
  }
  return path;
});

/** 채점 응답의 오개념은 내부 id라서 실험 정보의 문장으로 바꾼다. 맞는 항목이 없으면 null. */
function misconceptionText(questionId: number): string | null {
  const id = props.attemptStates[questionId]?.result?.misconception;
  return props.misconceptions.find((item) => item.id === id)?.text ?? null;
}

function formatError(err?: ApiError): string {
  if (!err) return "";
  if (err.code === "RATE_LIMITED") {
    return err.retryAfter != null
      ? `요청이 너무 많아요. ${err.retryAfter}초 후 다시 시도해 주세요.`
      : "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.";
  }
  return err.message || "답안 제출에 실패했어요.";
}

onMounted(() => {
  emit("submitPending");
});
</script>

<template>
  <section class="step-flow" data-testid="step-result">
    <div v-if="metrics" data-testid="result-metrics">
      <h2 class="section-title mb-3">실험 결과 지표</h2>
      <div class="metric-grid">
        <div v-if="metrics.avg_wait !== undefined" class="metric soft-box">
          <span class="metric__label">평균 대기 시간</span>
          <strong class="metric__value">{{ metrics.avg_wait.toFixed(2) }}</strong>
        </div>
        <div v-if="metrics.avg_turnaround !== undefined" class="metric soft-box">
          <span class="metric__label">평균 반환 시간</span>
          <strong class="metric__value">
            {{ metrics.avg_turnaround.toFixed(2) }}
          </strong>
        </div>
        <div v-if="metrics.context_switches !== undefined" class="metric soft-box">
          <span class="metric__label">문맥 교환</span>
          <strong class="metric__value">{{ metrics.context_switches }}회</strong>
        </div>
        <div
          v-for="box in metricBoxes"
          :key="box.key"
          class="metric soft-box"
          :data-testid="`metric-${box.key}`"
        >
          <span class="metric__label">{{ box.label }}</span>
          <strong class="metric__value">{{ box.value }}</strong>
        </div>
      </div>
    </div>

    <div v-if="answeredQuestions.length === 0" class="soft-box p-3" data-testid="result-no-quiz">
      <p class="mb-0 text-ink">실험을 마쳤어요. 이 실험은 문제가 없어요.</p>
    </div>

    <div v-else class="d-flex flex-column gap-3" data-testid="result-attempts">
      <article
        v-for="q in answeredQuestions"
        :key="q.id"
        class="soft-box p-3 d-flex flex-column gap-2"
        :data-testid="`attempt-card-${q.id}`"
      >
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
          <h3 class="feed__title"><InlineText :text="q.body" /></h3>
          <span v-if="attemptStates[q.id]?.status === 'submitting'" class="tag"> 채점 중… </span>
          <span
            v-else-if="attemptStates[q.id]?.status === 'succeeded'"
            class="tag"
            :class="attemptStates[q.id]?.result?.is_correct ? 'tag--good' : 'tag--bad'"
            :data-testid="`attempt-verdict-${q.id}`"
          >
            {{ attemptStates[q.id]?.result?.is_correct ? "정답" : "오답" }}
          </span>
        </div>

        <p class="small text-ink-muted mb-0">
          내 답:
          <strong class="text-ink-strong">
            <InlineText :text="formatAnswerLabel(q.kind, answers[q.id]?.answer)" />
          </strong>
        </p>

        <template v-if="attemptStates[q.id]?.status === 'succeeded' && attemptStates[q.id]?.result">
          <p class="small text-ink mb-0" :data-testid="`attempt-answer-${q.id}`">
            정답:
            <strong class="text-ink-strong">
              <InlineText :text="formatAnswerLabel(q.kind, attemptStates[q.id]?.result?.answer)" />
            </strong>
          </p>
          <p class="small text-ink mb-0" :data-testid="`attempt-explanation-${q.id}`">
            <InlineText :text="attemptStates[q.id]?.result?.explanation" />
          </p>
          <p
            v-if="misconceptionText(q.id)"
            class="small tint-box p-3 mb-0"
            :data-testid="`attempt-misconception-${q.id}`"
          >
            확인해 볼 오개념: <InlineText :text="misconceptionText(q.id)" />
          </p>
        </template>

        <div
          v-else-if="attemptStates[q.id]?.status === 'failed'"
          role="alert"
          class="d-flex flex-wrap align-items-center justify-content-between gap-2 pt-2"
          :data-testid="`attempt-error-${q.id}`"
        >
          <span class="small text-ink-muted">{{ formatError(attemptStates[q.id]?.error) }}</span>
          <button
            type="button"
            class="btn btn-outline-light btn-sm"
            :data-testid="`retry-attempt-${q.id}`"
            @click="emit('retry', q)"
          >
            다시 시도
          </button>
        </div>
      </article>
    </div>

    <div class="step-footer justify-content-between">
      <slot name="actions" />
      <button v-if="isGrading" type="button" class="btn accent-btn" disabled>채점 중…</button>
      <RouterLink v-else :to="resultLink" class="btn accent-btn" data-testid="go-s14-btn">
        다음 실험 추천 보기 →
      </RouterLink>
    </div>
  </section>
</template>

<style scoped>
.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-on-accent);
  font-weight: 700;
}
</style>
