<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";

import { normalizeApiError, type ApiError } from "@/api/errors";
import { getQuestionHint, type QuestionHintResponse } from "@/api/experiments";
import { EmptyState } from "@/components/states";

import {
  formatAnswerLabel,
  type AttemptState,
  type ExperimentQuestion,
  type SavedQuizAnswer,
} from "./quizTypes";

interface HintState {
  hints: QuestionHintResponse[];
  maxViewedLevel: number;
  hasNext: boolean;
  loading: boolean;
  error: ApiError | null;
}

const props = withDefaults(
  defineProps<{
    questions: ExperimentQuestion[];
    answers: Record<number, SavedQuizAnswer>;
    locked?: boolean;
    attemptStates?: Record<number, AttemptState>;
  }>(),
  {
    locked: false,
    attemptStates: () => ({}),
  },
);

const emit = defineEmits<{
  "update:answer": [questionId: number, value: SavedQuizAnswer];
  "update:currentQuestionId": [questionId: number | null];
  next: [];
  skip: [];
}>();

const currentIndex = ref(0);
const stepEnteredAt = ref(Date.now());
const hintMap = ref<Record<number, HintState>>({});

const currentQuestion = computed<ExperimentQuestion | null>(
  () => props.questions[currentIndex.value] ?? null,
);

const allAnswered = computed(
  () =>
    props.questions.length > 0 &&
    props.questions.every((q) => props.answers[q.id]?.answer !== undefined),
);

const currentAnswer = computed(() =>
  currentQuestion.value ? props.answers[currentQuestion.value.id] : undefined,
);

const currentAttemptResult = computed(() =>
  currentQuestion.value ? (props.attemptStates[currentQuestion.value.id]?.result ?? null) : null,
);

const currentHintState = computed<HintState>(() => {
  const q = currentQuestion.value;
  if (!q) {
    return { hints: [], maxViewedLevel: 0, hasNext: false, loading: false, error: null };
  }
  return (
    hintMap.value[q.id] ?? {
      hints: [],
      maxViewedLevel: props.answers[q.id]?.hintLevel ?? 0,
      hasNext: true,
      loading: false,
      error: null,
    }
  );
});

const hintErrorMessage = computed(() => {
  const err = currentHintState.value.error;
  if (!err) return "";
  if (err.code === "RATE_LIMITED") {
    return err.retryAfter != null
      ? `요청이 너무 많아요. ${err.retryAfter}초 후 다시 시도해 주세요.`
      : "요청이 너무 많아요. 잠시 후 다시 시도해 주세요.";
  }
  return err.message || "힌트를 불러오지 못했어요.";
});

onMounted(() => {
  stepEnteredAt.value = Date.now();
});

watch(
  () => props.questions,
  () => {
    currentIndex.value = 0;
    stepEnteredAt.value = Date.now();
  },
);

watch(
  currentQuestion,
  (q) => {
    emit("update:currentQuestionId", q ? q.id : null);
  },
  { immediate: true },
);

function selectAnswer(question: ExperimentQuestion, value: string | boolean): void {
  if (props.locked) return;
  const existing = props.answers[question.id];
  const hintLevel = Math.max(
    existing?.hintLevel ?? 0,
    hintMap.value[question.id]?.maxViewedLevel ?? 0,
  );
  const elapsedMs = Math.max(0, Date.now() - stepEnteredAt.value);
  emit("update:answer", question.id, {
    answer: value,
    hintLevel,
    elapsedMs,
  });
}

async function requestNextHint(question: ExperimentQuestion): Promise<void> {
  const prev: HintState = hintMap.value[question.id] ?? {
    hints: [],
    maxViewedLevel: props.answers[question.id]?.hintLevel ?? 0,
    hasNext: true,
    loading: false,
    error: null,
  };
  if (prev.loading || !prev.hasNext) return;

  const nextLevel = (prev.maxViewedLevel + 1) as 1 | 2 | 3;
  if (nextLevel > 3) return;

  hintMap.value = {
    ...hintMap.value,
    [question.id]: { ...prev, loading: true, error: null },
  };

  try {
    const res = await getQuestionHint(question.id, nextLevel);
    const maxViewedLevel = Math.max(prev.maxViewedLevel, res.level);
    hintMap.value = {
      ...hintMap.value,
      [question.id]: {
        hints: [...prev.hints, res],
        maxViewedLevel,
        hasNext: res.has_next,
        loading: false,
        error: null,
      },
    };

    const existing = props.answers[question.id];
    if (existing) {
      emit("update:answer", question.id, {
        ...existing,
        hintLevel: Math.max(existing.hintLevel, maxViewedLevel),
      });
    }
  } catch (err: unknown) {
    const apiErr = normalizeApiError(err);
    if (apiErr.status === 404 || apiErr.code === "NOT_FOUND") {
      hintMap.value = {
        ...hintMap.value,
        [question.id]: {
          ...prev,
          hasNext: false,
          loading: false,
          error: null,
        },
      };
      return;
    }
    hintMap.value = {
      ...hintMap.value,
      [question.id]: {
        ...prev,
        loading: false,
        error: apiErr,
      },
    };
  }
}

function goPrevQuestion(): void {
  if (currentIndex.value > 0) {
    currentIndex.value -= 1;
  }
}

function goNextQuestion(): void {
  if (currentIndex.value < props.questions.length - 1) {
    currentIndex.value += 1;
  }
}
</script>

<template>
  <section class="d-flex flex-column gap-4" data-testid="step-predict">
    <EmptyState
      v-if="questions.length === 0"
      title="이 실험은 예측 퀴즈가 없어요"
      description="바로 조작 단계로 넘어가 실험을 시작할 수 있어요."
    >
      <template #action>
        <button
          type="button"
          class="btn accent-btn"
          data-testid="skip-empty-quiz-btn"
          @click="emit('skip')"
        >
          ③ 조작 단계로 건너뛰기 →
        </button>
      </template>
    </EmptyState>

    <template v-else-if="currentQuestion">
      <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
        <div class="d-flex align-items-center gap-2">
          <span class="badge bg-surface-card text-ink border font-mono" data-testid="quiz-progress">
            {{ currentIndex + 1 }} / {{ questions.length }}
          </span>
          <span class="small text-ink-muted" data-testid="quiz-mode-notice">
            {{
              locked
                ? "채점이 완료되어 답을 바꿀 수 없어요. 내 답과 해설을 확인하세요."
                : "예측한 답은 ③ 조작을 마친 뒤 ④ 결과에서 채점돼요."
            }}
          </span>
        </div>

        <div v-if="questions.length > 1" class="d-flex gap-1" role="group" aria-label="문항 선택">
          <button
            v-for="(q, idx) in questions"
            :key="q.id"
            type="button"
            class="btn btn-sm quiz-dot"
            :class="{
              'quiz-dot-active': idx === currentIndex,
              'quiz-dot-answered': answers[q.id]?.answer !== undefined,
            }"
            :data-testid="`quiz-nav-${idx}`"
            @click="currentIndex = idx"
          >
            {{ idx + 1 }}
          </button>
        </div>
      </div>

      <article
        class="quiz-card p-4 d-flex flex-column gap-3"
        :data-testid="`quiz-card-${currentQuestion.id}`"
      >
        <h2 class="h5 text-ink-strong mb-0" data-testid="quiz-body">{{ currentQuestion.body }}</h2>

        <div
          v-if="currentQuestion.kind === 'ox'"
          class="d-flex flex-wrap gap-3"
          role="radiogroup"
          aria-label="O/X 선택"
        >
          <button
            v-for="opt in [
              { label: 'O (맞다)', value: true, key: 'o' },
              { label: 'X (아니다)', value: false, key: 'x' },
            ]"
            :key="opt.key"
            type="button"
            class="btn choice-btn"
            :class="{ 'choice-btn-selected': currentAnswer?.answer === opt.value }"
            :aria-pressed="currentAnswer?.answer === opt.value"
            :disabled="locked"
            :data-testid="`quiz-ox-${opt.key}`"
            @click="selectAnswer(currentQuestion, opt.value)"
          >
            {{ opt.label }}
          </button>
        </div>

        <div v-else class="d-flex flex-column gap-2" role="radiogroup" aria-label="선택지">
          <button
            v-for="(choice, cIdx) in currentQuestion.choices"
            :key="`${currentQuestion.id}-${cIdx}`"
            type="button"
            class="btn choice-btn text-start justify-content-start"
            :class="{ 'choice-btn-selected': currentAnswer?.answer === choice }"
            :aria-pressed="currentAnswer?.answer === choice"
            :disabled="locked"
            :data-testid="`quiz-choice-${cIdx}`"
            @click="selectAnswer(currentQuestion, choice)"
          >
            {{ choice }}
          </button>
        </div>

        <div
          v-if="locked && currentAttemptResult"
          class="graded-summary p-3 d-flex flex-column gap-1 small"
          data-testid="quiz-readonly-result"
        >
          <div class="d-flex align-items-center gap-2">
            <strong class="text-ink-strong">
              {{ currentAttemptResult.is_correct ? "정답" : "오답" }}
            </strong>
            <span class="text-ink-muted">
              정답: {{ formatAnswerLabel(currentQuestion.kind, currentAttemptResult.answer) }}
            </span>
          </div>
          <p class="mb-0 text-ink">{{ currentAttemptResult.explanation }}</p>
        </div>

        <div class="border-top border-line pt-3 d-flex flex-column gap-2">
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
            <span class="small text-ink-subtle" data-testid="hint-level-indicator">
              힌트 {{ currentHintState.maxViewedLevel }} / 3
            </span>
            <button
              v-if="!locked && currentHintState.hasNext && currentHintState.maxViewedLevel < 3"
              type="button"
              class="btn btn-outline-light btn-sm"
              :disabled="currentHintState.loading"
              data-testid="hint-btn"
              @click="requestNextHint(currentQuestion)"
            >
              {{
                currentHintState.loading
                  ? "힌트 불러오는 중…"
                  : currentHintState.maxViewedLevel === 0
                    ? "힌트 보기"
                    : "힌트 더 보기"
              }}
            </button>
          </div>

          <p
            v-if="currentHintState.error"
            role="alert"
            class="small text-ink-muted mb-0"
            data-testid="hint-error"
          >
            {{ hintErrorMessage }}
          </p>

          <ol
            v-if="currentHintState.hints.length > 0"
            class="list-unstyled d-flex flex-column gap-2 mb-0"
            data-testid="hint-list"
          >
            <li
              v-for="item in currentHintState.hints"
              :key="item.level"
              class="hint-box p-3 small"
              :data-testid="`hint-item-${item.level}`"
            >
              <strong class="d-block text-ink-strong mb-1">힌트 {{ item.level }}단계</strong>
              <span class="text-ink">{{ item.hint }}</span>
            </li>
          </ol>
        </div>
      </article>

      <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
        <div class="d-flex gap-2">
          <button
            v-if="currentIndex > 0"
            type="button"
            class="btn btn-outline-light"
            data-testid="quiz-prev-q"
            @click="goPrevQuestion"
          >
            ← 이전 문제
          </button>
          <button
            v-if="currentIndex < questions.length - 1"
            type="button"
            class="btn btn-outline-light"
            data-testid="quiz-next-q"
            @click="goNextQuestion"
          >
            다음 문제 →
          </button>
        </div>

        <button
          type="button"
          class="btn accent-btn"
          :disabled="!allAnswered"
          data-testid="quiz-next-btn"
          @click="emit('next')"
        >
          ③ 조작 단계로 →
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.quiz-card {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.choice-btn {
  border: 1px solid var(--color-line);
  background-color: var(--color-device);
  color: var(--color-ink);
  padding: 0.75rem 1rem;
}

.choice-btn:hover {
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-ink-strong);
}

.choice-btn-selected {
  background-color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) 20%,
    transparent
  );
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-ink-strong);
  font-weight: 600;
}

.hint-box,
.graded-summary {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.quiz-dot {
  border: 1px solid var(--color-line);
  background-color: var(--color-device);
  color: var(--color-ink-muted);
}

.quiz-dot-answered {
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-ink-strong);
}

.quiz-dot-active {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}
</style>
