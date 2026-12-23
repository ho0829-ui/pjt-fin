<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";

import InlineText from "@/components/markdown/InlineText.vue";
import { EmptyState } from "@/components/states";

import {
  formatAnswerLabel,
  type AttemptState,
  type ExperimentQuestion,
  type QuestionHintState,
  type SavedQuizAnswer,
} from "./quizTypes";

const props = withDefaults(
  defineProps<{
    questions: ExperimentQuestion[];
    answers: Record<number, SavedQuizAnswer>;
    hintStates: Record<number, QuestionHintState>;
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
  requestHint: [question: ExperimentQuestion];
  next: [];
  skip: [];
}>();

const OX_OPTIONS = [
  { label: "O (맞다)", value: true, key: "o" },
  { label: "X (아니다)", value: false, key: "x" },
] as const;
const OX_VALUES = OX_OPTIONS.map((opt) => opt.value);

const currentIndex = ref(0);
const stepEnteredAt = ref(Date.now());

const currentQuestion = computed<ExperimentQuestion | null>(
  () => props.questions[currentIndex.value] ?? null,
);

const answeredCount = computed(
  () => props.questions.filter((q) => props.answers[q.id]?.answer !== undefined).length,
);
const allAnswered = computed(
  () => props.questions.length > 0 && answeredCount.value === props.questions.length,
);

const currentAnswer = computed(() =>
  currentQuestion.value ? props.answers[currentQuestion.value.id] : undefined,
);

const currentAttemptResult = computed(() =>
  currentQuestion.value ? (props.attemptStates[currentQuestion.value.id]?.result ?? null) : null,
);

const currentHintState = computed<QuestionHintState>(() => {
  const q = currentQuestion.value;
  if (!q) {
    return { hints: [], maxViewedLevel: 0, hasNext: false, loading: false, error: null };
  }
  return (
    props.hintStates[q.id] ?? {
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
    props.hintStates[question.id]?.maxViewedLevel ?? 0,
  );
  const elapsedMs = Math.max(0, Date.now() - stepEnteredAt.value);
  emit("update:answer", question.id, {
    answer: value,
    hintLevel,
    elapsedMs,
  });
}

function getRadioTabIndex(options: readonly (string | boolean)[], index: number): number {
  if (props.locked) return -1;
  const selectedIndex = options.findIndex((opt) => opt === currentAnswer.value?.answer);
  const activeIndex = selectedIndex >= 0 ? selectedIndex : 0;
  return index === activeIndex ? 0 : -1;
}

function handleRadioKeydown(
  event: KeyboardEvent,
  question: ExperimentQuestion,
  options: readonly (string | boolean)[],
  index: number,
): void {
  if (props.locked || options.length === 0) return;
  let delta = 0;
  if (event.key === "ArrowDown" || event.key === "ArrowRight") {
    delta = 1;
  } else if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
    delta = -1;
  } else {
    return;
  }
  event.preventDefault();
  const nextIndex = (index + delta + options.length) % options.length;
  const nextVal = options[nextIndex];
  if (nextVal !== undefined) {
    selectAnswer(question, nextVal);
  }
  const group = (event.currentTarget as HTMLElement | null)?.closest("[role='radiogroup']");
  const radios = group?.querySelectorAll<HTMLButtonElement>("[role='radio']");
  radios?.[nextIndex]?.focus();
}

function requestNextHint(question: ExperimentQuestion): void {
  emit("requestHint", question);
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
  <section class="step-flow" data-testid="step-predict">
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
          <span class="tag quiz-count" data-testid="quiz-progress">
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

      <article class="d-flex flex-column gap-4" :data-testid="`quiz-card-${currentQuestion.id}`">
        <h2 class="step-title mb-0" data-testid="quiz-body">
          <InlineText :text="currentQuestion.body" />
        </h2>

        <div
          v-if="currentQuestion.kind === 'ox'"
          class="d-flex flex-wrap gap-3"
          role="radiogroup"
          aria-label="O/X 선택"
        >
          <button
            v-for="(opt, oIdx) in OX_OPTIONS"
            :key="opt.key"
            type="button"
            role="radio"
            class="btn choice-btn choice-btn--ox"
            :class="{ 'choice-btn-selected': currentAnswer?.answer === opt.value }"
            :aria-checked="currentAnswer?.answer === opt.value"
            :tabindex="getRadioTabIndex(OX_VALUES, oIdx)"
            :disabled="locked"
            :data-testid="`quiz-ox-${opt.key}`"
            @click="selectAnswer(currentQuestion, opt.value)"
            @keydown="handleRadioKeydown($event, currentQuestion, OX_VALUES, oIdx)"
          >
            {{ opt.label }}
          </button>
        </div>

        <div v-else class="d-flex flex-column gap-2" role="radiogroup" aria-label="선택지">
          <button
            v-for="(choice, cIdx) in currentQuestion.choices"
            :key="`${currentQuestion.id}-${cIdx}`"
            type="button"
            role="radio"
            class="btn choice-btn text-start justify-content-start"
            :class="{ 'choice-btn-selected': currentAnswer?.answer === choice }"
            :aria-checked="currentAnswer?.answer === choice"
            :tabindex="getRadioTabIndex(currentQuestion.choices, cIdx)"
            :disabled="locked"
            :data-testid="`quiz-choice-${cIdx}`"
            @click="selectAnswer(currentQuestion, choice)"
            @keydown="handleRadioKeydown($event, currentQuestion, currentQuestion.choices, cIdx)"
          >
            <span class="choice-btn__no" aria-hidden="true">{{ cIdx + 1 }}</span>
            <InlineText :text="choice" />
          </button>
        </div>

        <div
          v-if="locked && currentAttemptResult"
          class="tint-box p-3 d-flex flex-column gap-1 small"
          data-testid="quiz-readonly-result"
        >
          <div class="d-flex align-items-center gap-2">
            <strong class="text-ink-strong">
              {{ currentAttemptResult.is_correct ? "정답" : "오답" }}
            </strong>
            <span class="text-ink-muted">
              정답:
              <InlineText
                :text="formatAnswerLabel(currentQuestion.kind, currentAttemptResult.answer)"
              />
            </span>
          </div>
          <p class="mb-0 text-ink"><InlineText :text="currentAttemptResult.explanation" /></p>
        </div>

        <div class="d-flex flex-column gap-2">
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
              class="tint-box p-3"
              :data-testid="`hint-item-${item.level}`"
            >
              <strong class="d-block text-ink-strong mb-1">힌트 {{ item.level }}단계</strong>
              <InlineText class="text-ink" :text="item.hint" />
            </li>
          </ol>
        </div>
      </article>

      <div class="step-footer justify-content-between">
        <!-- 처음 온 사람은 직접 실험하는 칸이 왜 안 열리는지 모른다. 다 고르면 사라진다. -->
        <p
          v-if="!allAnswered"
          id="quiz-next-hint"
          class="w-100 mb-0 small text-ink-muted"
          data-testid="quiz-next-hint"
        >
          문제를 모두 고르면 직접 실험하는 <strong class="text-ink">③ 조작</strong>이 열려요 ({{
            answeredCount
          }}/{{ questions.length }}). 틀려도 괜찮아요.
        </p>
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
          :aria-describedby="allAnswered ? undefined : 'quiz-next-hint'"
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
.quiz-count {
  --tag: var(--exp-accent, var(--color-building-os));

  font-size: 0.875rem;
}

.choice-btn {
  gap: 0.875rem;
  padding: 0.875rem 1.125rem;
  color: var(--color-ink);
  font-size: 1.0625rem;
  background-color: var(--fill);
  border: 0;
  border-radius: 1.125rem;
}

.choice-btn:hover {
  color: var(--color-ink-strong);
  background-color: var(--fill-strong);
}

.choice-btn__no {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 2rem;
  height: 2rem;
  color: var(--color-ink-strong);
  font-weight: 800;
  background-color: var(--color-card);
  border-radius: 0.625rem;
}

.choice-btn--ox {
  flex: 1 1 8rem;
  min-height: 7rem;
  font-size: 1.75rem;
  font-weight: 800;
}

.choice-btn-selected,
.choice-btn-selected:hover,
.choice-btn-selected:disabled {
  color: var(--color-on-accent);
  font-weight: 700;
  background-color: var(--exp-accent, var(--color-building-os));
}

.quiz-dot {
  color: var(--color-ink-muted);
  background-color: var(--fill);
  border: 0;
}

.quiz-dot-answered {
  color: var(--color-ink-strong);
  background-color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) 24%,
    transparent
  );
}

.quiz-dot-active {
  color: var(--color-on-accent);
  font-weight: 700;
  background-color: var(--exp-accent, var(--color-building-os));
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-on-accent);
  font-weight: 700;
}
</style>
