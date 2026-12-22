<script setup lang="ts">
import { computed, onMounted } from "vue";
import { RouterLink } from "vue-router";

import type { ApiError } from "@/api/errors";
import type { ExperimentMisconceptionPublic } from "@/api/experiments";
import { structureMetricBoxes } from "@/simulators/metricBoxes";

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

const structureBoxes = computed(() => structureMetricBoxes(props.metrics));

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
  <section class="d-flex flex-column gap-4" data-testid="step-result">
    <div v-if="metrics" class="metrics-summary p-3" data-testid="result-metrics">
      <h2 class="h6 text-ink-muted mb-3">실험 결과 지표</h2>
      <div class="row g-3">
        <div v-if="metrics.avg_wait !== undefined" class="col-12 col-sm-4">
          <div class="metric-box p-3">
            <span class="small text-ink-subtle d-block">평균 대기 시간</span>
            <strong class="font-mono fs-4 text-ink-strong">{{
              metrics.avg_wait.toFixed(2)
            }}</strong>
          </div>
        </div>
        <div v-if="metrics.avg_turnaround !== undefined" class="col-12 col-sm-4">
          <div class="metric-box p-3">
            <span class="small text-ink-subtle d-block">평균 반환 시간</span>
            <strong class="font-mono fs-4 text-ink-strong">
              {{ metrics.avg_turnaround.toFixed(2) }}
            </strong>
          </div>
        </div>
        <div v-if="metrics.context_switches !== undefined" class="col-12 col-sm-4">
          <div class="metric-box p-3">
            <span class="small text-ink-subtle d-block">문맥 교환</span>
            <strong class="font-mono fs-4 text-ink-strong">{{ metrics.context_switches }}회</strong>
          </div>
        </div>
        <div v-for="box in structureBoxes" :key="box.key" class="col-12 col-sm-4">
          <div class="metric-box p-3" :data-testid="`metric-${box.key}`">
            <span class="small text-ink-subtle d-block">{{ box.label }}</span>
            <strong class="font-mono fs-4 text-ink-strong">{{ box.value }}</strong>
          </div>
        </div>
      </div>
    </div>

    <div v-if="answeredQuestions.length === 0" class="result-card p-4" data-testid="result-no-quiz">
      <p class="mb-0 text-ink">예측 퀴즈 없이 실험 조작을 마쳤어요.</p>
    </div>

    <div v-else class="d-flex flex-column gap-3" data-testid="result-attempts">
      <article
        v-for="q in answeredQuestions"
        :key="q.id"
        class="result-card p-4 d-flex flex-column gap-2"
        :data-testid="`attempt-card-${q.id}`"
      >
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
          <h3 class="h6 text-ink-strong mb-0">{{ q.body }}</h3>
          <span
            v-if="attemptStates[q.id]?.status === 'submitting'"
            class="badge bg-surface-device text-ink-muted"
          >
            채점 중…
          </span>
          <span
            v-else-if="attemptStates[q.id]?.status === 'succeeded'"
            class="badge"
            :class="attemptStates[q.id]?.result?.is_correct ? 'badge-correct' : 'badge-wrong'"
            :data-testid="`attempt-verdict-${q.id}`"
          >
            {{ attemptStates[q.id]?.result?.is_correct ? "정답" : "오답" }}
          </span>
        </div>

        <p class="small text-ink-muted mb-0">
          내 예측:
          <strong class="text-ink-strong">
            {{ formatAnswerLabel(q.kind, answers[q.id]?.answer) }}
          </strong>
        </p>

        <template v-if="attemptStates[q.id]?.status === 'succeeded' && attemptStates[q.id]?.result">
          <p class="small text-ink mb-0" :data-testid="`attempt-answer-${q.id}`">
            정답:
            <strong class="text-ink-strong">
              {{ formatAnswerLabel(q.kind, attemptStates[q.id]?.result?.answer) }}
            </strong>
          </p>
          <p class="small text-ink mb-0" :data-testid="`attempt-explanation-${q.id}`">
            {{ attemptStates[q.id]?.result?.explanation }}
          </p>
          <p
            v-if="misconceptionText(q.id)"
            class="small misconception-note p-2 mb-0"
            :data-testid="`attempt-misconception-${q.id}`"
          >
            확인해 볼 오개념: {{ misconceptionText(q.id) }}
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

    <div class="d-flex flex-wrap justify-content-end gap-2 pt-2">
      <slot name="actions" />
      <RouterLink :to="resultLink" class="btn accent-btn" data-testid="go-s14-btn">
        다음 실험 추천 보기 →
      </RouterLink>
    </div>
  </section>
</template>

<style scoped>
.metrics-summary,
.result-card {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.metric-box {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.badge-correct {
  background-color: color-mix(in srgb, var(--color-live) 22%, transparent);
  border: 1px solid var(--color-live);
  color: var(--color-ink-strong);
}

.badge-wrong {
  background-color: color-mix(in srgb, var(--color-building-lounge) 22%, transparent);
  border: 1px solid var(--color-building-lounge);
  color: var(--color-ink-strong);
}

.misconception-note {
  background-color: color-mix(in srgb, var(--color-building-os) 14%, transparent);
  border: 1px solid color-mix(in srgb, var(--color-building-os) 45%, transparent);
  border-radius: var(--panel-radius-sm);
  color: var(--color-ink-strong);
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}
</style>
