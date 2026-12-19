<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import { submitQuestionAttempt, type QuestionAttemptResult } from "@/api/experiments";

import {
  formatAnswerLabel,
  type ExperimentQuestion,
  type SavedQuizAnswer,
  type SimulatorMetricsSummary,
  type SubmittedAttemptRecord,
} from "./quizTypes";

interface AttemptState {
  status: "idle" | "submitting" | "succeeded" | "failed";
  result?: QuestionAttemptResult;
  error?: ApiError;
}

const props = defineProps<{
  experimentSlug: string;
  questions: ExperimentQuestion[];
  answers: Record<number, SavedQuizAnswer>;
  isAssignment: boolean;
  metrics: SimulatorMetricsSummary | null;
}>();

const emit = defineEmits<{
  completed: [attempts: SubmittedAttemptRecord[]];
}>();

const attemptStates = ref<Record<number, AttemptState>>({});

const answeredQuestions = computed(() =>
  props.questions.filter((q) => props.answers[q.id]?.answer !== undefined),
);

const allSubmitted = computed(
  () =>
    answeredQuestions.value.length === 0 ||
    answeredQuestions.value.every((q) => attemptStates.value[q.id]?.status === "succeeded"),
);

function formatError(err?: ApiError): string {
  if (!err) return "";
  if (err.code === "RATE_LIMITED") {
    return err.retryAfter != null
      ? `요청이 너무 많아요. ${err.retryAfter}초 후 다시 시도해 주세요.`
      : "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.";
  }
  return err.message || "답안 제출에 실패했어요.";
}

function emitIfCompleted(): void {
  if (!allSubmitted.value) return;
  const records: SubmittedAttemptRecord[] = [];
  for (const q of answeredQuestions.value) {
    const res = attemptStates.value[q.id]?.result;
    if (res) {
      records.push({ questionId: q.id, result: res });
    }
  }
  emit("completed", records);
}

async function submitOne(question: ExperimentQuestion): Promise<void> {
  const saved = props.answers[question.id];
  if (!saved || saved.answer === undefined) return;

  attemptStates.value = {
    ...attemptStates.value,
    [question.id]: { status: "submitting" },
  };

  try {
    const result = await submitQuestionAttempt(question.id, {
      answer: saved.answer,
      context: props.isAssignment ? "advisor" : "experiment",
      hint_level: saved.hintLevel,
      elapsed_ms: saved.elapsedMs,
    });
    attemptStates.value = {
      ...attemptStates.value,
      [question.id]: { status: "succeeded", result },
    };
    emitIfCompleted();
  } catch (err: unknown) {
    attemptStates.value = {
      ...attemptStates.value,
      [question.id]: { status: "failed", error: normalizeApiError(err) },
    };
  }
}

async function submitAllPending(): Promise<void> {
  if (answeredQuestions.value.length === 0) {
    emit("completed", []);
    return;
  }
  const tasks = answeredQuestions.value
    .filter((q) => attemptStates.value[q.id]?.status !== "succeeded")
    .map((q) => submitOne(q));
  await Promise.all(tasks);
}

onMounted(() => {
  void submitAllPending();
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
            v-if="attemptStates[q.id]?.result?.misconception"
            class="small misconception-note p-2 mb-0"
            :data-testid="`attempt-misconception-${q.id}`"
          >
            확인해 볼 오개념: {{ attemptStates[q.id]?.result?.misconception }}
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
            @click="submitOne(q)"
          >
            다시 시도
          </button>
        </div>
      </article>
    </div>

    <div class="d-flex flex-wrap justify-content-end gap-2 pt-2">
      <slot name="actions" />
      <RouterLink
        :to="`/experiments/${experimentSlug}/result`"
        class="btn accent-btn"
        data-testid="go-s14-btn"
      >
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
