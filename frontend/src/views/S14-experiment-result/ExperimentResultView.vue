<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import {
  getExperimentDetail,
  getExperimentQuestions,
  getMyAttempts,
  type ExperimentDetail,
  type MyAttemptItem,
  type QuestionPublicItem,
} from "@/api/experiments";
import MarkdownView from "@/components/markdown/MarkdownView.vue";
import Panel from "@/components/Panel.vue";
import RecommendationList from "@/components/recommendation/RecommendationList.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import VideoList from "@/components/video/VideoList.vue";
import { urlJourneyMetricBoxes } from "@/simulators/url_journey/ui/urlJourneyMetrics";
import { useAuthStore } from "@/stores/auth";
import { useExperimentHandoffStore, type HandoffAttemptSummary } from "@/stores/experimentHandoff";
import { BUILDING_SLUGS, buildingColorVar, type BuildingSlug } from "@/styles/tokens";

import AdvisorNoticePanel from "./AdvisorNoticePanel.vue";
import {
  formatAttemptAnswer,
  getMostRecentAttempt,
  parsePositiveIntQuery,
  selectLatestAttemptsByQuestion,
} from "./resultFormatters";

interface NormalizedResultCard {
  questionId: number;
  body: string;
  isCorrect: boolean;
  answerLabel: string;
  answerText: string;
  explanation: string | null;
  misconception: string | null;
}

const route = useRoute();
const authStore = useAuthStore();
const handoffStore = useExperimentHandoffStore();

const loading = ref(true);
const loadError = ref<ApiError | null>(null);
const notFound = ref(false);
const experiment = ref<ExperimentDetail | null>(null);
const questionsById = ref<Record<number, QuestionPublicItem>>({});

const resultSource = ref<"handoff" | "attempts" | "empty">("empty");
const handoffAttempts = ref<HandoffAttemptSummary[]>([]);
const handoffMetrics = ref<Record<string, number | string | undefined> | null>(null);
const fetchedAttempts = ref<MyAttemptItem[]>([]);
const mostRecentAttemptContext = ref<string | null>(null);
const attemptsError = ref<ApiError | null>(null);

let loadSeq = 0;

const slug = computed(() => String(route.params.slug ?? ""));
const assignmentQueryId = computed(() => parsePositiveIntQuery(route.query.assignment));

const loginLink = computed(() => ({
  path: "/login",
  query: { redirect: route.fullPath },
}));

const accentSlug = computed<BuildingSlug>(() => {
  const candidate = experiment.value?.building_slug;
  if (candidate && (BUILDING_SLUGS as readonly string[]).includes(candidate)) {
    return candidate as BuildingSlug;
  }
  return "os";
});

const rootStyle = computed(() => ({
  "--exp-accent": buildingColorVar(accentSlug.value),
}));

/** 채점 응답의 오개념은 내부 id라서 실험 정보의 문장으로 바꾼다. 맞는 항목이 없으면 null. */
function misconceptionText(id: string | null): string | null {
  return experiment.value?.misconceptions.find((item) => item.id === id)?.text ?? null;
}

const resultCards = computed<NormalizedResultCard[]>(() => {
  if (resultSource.value === "handoff") {
    return handoffAttempts.value.map((item) => {
      const q = questionsById.value[item.questionId];
      return {
        questionId: item.questionId,
        body: q?.body ?? `문항 #${item.questionId}`,
        isCorrect: item.is_correct,
        answerLabel: "정답",
        answerText: formatAttemptAnswer(item.answer, q),
        explanation: item.explanation || null,
        misconception: misconceptionText(item.misconception),
      };
    });
  }

  if (resultSource.value === "attempts") {
    return fetchedAttempts.value.map((item) => {
      const q = questionsById.value[item.question_id];
      return {
        questionId: item.question_id,
        body: item.question_body || q?.body || `문항 #${item.question_id}`,
        isCorrect: item.is_correct,
        answerLabel: "내 답",
        answerText: formatAttemptAnswer(item.answer, q),
        explanation: null,
        misconception: null,
      };
    });
  }

  return [];
});

const totalCount = computed(() => resultCards.value.length);
const correctCount = computed(() => resultCards.value.filter((card) => card.isCorrect).length);
const wrongCount = computed(() => totalCount.value - correctCount.value);

const isAdvisorContext = computed(() => {
  if (assignmentQueryId.value !== null) return true;
  if (resultSource.value === "attempts") {
    return mostRecentAttemptContext.value === "advisor";
  }
  return false;
});

const emailVerified = computed(() => Boolean(authStore.me?.email_verified));

const visibleMetricBoxes = computed<Array<{ key: string; label: string; value: string }>>(() => {
  const m = handoffMetrics.value;
  if (!m) return [];
  const boxes: Array<{ key: string; label: string; value: string }> = [];
  if (typeof m.avg_wait === "number" && Number.isFinite(m.avg_wait)) {
    boxes.push({ key: "avg_wait", label: "평균 대기 시간", value: m.avg_wait.toFixed(2) });
  }
  if (typeof m.avg_turnaround === "number" && Number.isFinite(m.avg_turnaround)) {
    boxes.push({
      key: "avg_turnaround",
      label: "평균 반환 시간",
      value: m.avg_turnaround.toFixed(2),
    });
  }
  if (typeof m.context_switches === "number" && Number.isFinite(m.context_switches)) {
    boxes.push({
      key: "context_switches",
      label: "문맥 교환",
      value: `${m.context_switches}회`,
    });
  }
  boxes.push(...urlJourneyMetricBoxes(m));
  return boxes;
});

async function loadAttemptsFallback(targetSlug: string, mySeq: number): Promise<void> {
  attemptsError.value = null;
  if (!authStore.isAuthenticated) {
    resultSource.value = "empty";
    fetchedAttempts.value = [];
    mostRecentAttemptContext.value = null;
    return;
  }

  try {
    const page = await getMyAttempts({ experiment_slug: targetSlug, limit: 20 });
    if (mySeq !== loadSeq) return;
    const latest = selectLatestAttemptsByQuestion(page.attempts);
    fetchedAttempts.value = latest;
    mostRecentAttemptContext.value = getMostRecentAttempt(page.attempts)?.context ?? null;
    resultSource.value = latest.length > 0 ? "attempts" : "empty";
  } catch (err: unknown) {
    if (mySeq !== loadSeq) return;
    attemptsError.value = normalizeApiError(err);
    fetchedAttempts.value = [];
    mostRecentAttemptContext.value = null;
    resultSource.value = "empty";
  }
}

async function retryAttempts(): Promise<void> {
  if (!experiment.value) return;
  const mySeq = ++loadSeq;
  await loadAttemptsFallback(experiment.value.slug, mySeq);
}

async function loadResultScreen(): Promise<void> {
  const mySeq = ++loadSeq;
  const targetSlug = slug.value;

  loading.value = true;
  loadError.value = null;
  notFound.value = false;
  experiment.value = null;
  questionsById.value = {};
  resultSource.value = "empty";
  handoffAttempts.value = [];
  handoffMetrics.value = null;
  fetchedAttempts.value = [];
  mostRecentAttemptContext.value = null;
  attemptsError.value = null;

  try {
    const [detail, questions] = await Promise.all([
      getExperimentDetail(targetSlug),
      getExperimentQuestions(targetSlug).catch(() => [] as QuestionPublicItem[]),
    ]);
    if (mySeq !== loadSeq) return;

    experiment.value = detail;
    document.title = `결과 · ${detail.title}`;

    const qMap: Record<number, QuestionPublicItem> = {};
    for (const q of questions) {
      qMap[q.id] = q;
    }
    questionsById.value = qMap;

    const handoff = handoffStore.result;
    if (handoff && handoff.experimentSlug === detail.slug) {
      // 전달 저장소는 새로고침·뒤로 가기 대비 지우지 않는다(S13이 다음 제출 때 덮어씀).
      handoffAttempts.value = handoff.attempts;
      handoffMetrics.value = handoff.metrics;
      resultSource.value = handoff.attempts.length > 0 ? "handoff" : "empty";
    } else {
      await loadAttemptsFallback(detail.slug, mySeq);
    }
  } catch (err: unknown) {
    if (mySeq !== loadSeq) return;
    const apiErr = normalizeApiError(err);
    if (apiErr.status === 404 || apiErr.code === "NOT_FOUND") {
      notFound.value = true;
    } else {
      loadError.value = apiErr;
    }
  } finally {
    if (mySeq === loadSeq) {
      loading.value = false;
    }
  }
}

watch(
  [slug, () => authStore.isAuthenticated],
  () => {
    void loadResultScreen();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  loadSeq += 1;
});
</script>

<template>
  <div class="result-page min-vh-100 py-4" :style="rootStyle" data-testid="view-s14">
    <div class="container-xl d-flex flex-column gap-4">
      <div
        v-if="!authStore.isAuthenticated"
        class="anon-banner d-flex flex-wrap align-items-center justify-content-between gap-2 px-3 py-2"
        role="status"
        data-testid="s14-anon-notice"
      >
        <span class="small text-ink">로그인하면 기록과 맞춤 추천을 받을 수 있어요.</span>
        <RouterLink
          :to="loginLink"
          class="btn btn-outline-light btn-sm touch-btn"
          data-testid="s14-login-link"
        >
          로그인
        </RouterLink>
      </div>

      <Panel v-if="loading" data-testid="s14-loading">
        <LoadingState label="실험 결과를 불러오는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s14-not-found">
        <EmptyState
          title="없는 실험이에요"
          description="요청한 실험이 아직 공개되지 않았거나 주소가 잘못되었어요."
        >
          <template #action>
            <RouterLink
              to="/campus"
              class="btn btn-outline-light btn-sm touch-btn"
              data-testid="s14-back-campus"
            >
              캠퍼스로 돌아가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s14-error">
        <ErrorState
          :error="loadError"
          title="실험 정보를 불러오지 못했어요"
          @retry="loadResultScreen"
        />
      </Panel>

      <template v-else-if="experiment">
        <header
          class="d-flex flex-wrap align-items-center justify-content-between gap-3"
          data-testid="s14-header"
        >
          <div class="d-flex flex-wrap align-items-center gap-3">
            <RouterLink
              :to="`/experiments/${experiment.slug}`"
              class="btn btn-outline-light btn-sm touch-btn"
              data-testid="back-to-experiment"
            >
              ← 실험으로
            </RouterLink>
            <div class="d-flex align-items-center gap-2">
              <span class="building-dot" aria-hidden="true" />
              <h1 class="h4 mb-0 text-ink-strong">{{ experiment.title }}</h1>
            </div>
          </div>

          <div
            v-if="totalCount > 0"
            class="score-pill px-3 py-2 d-inline-flex align-items-center gap-2"
            data-testid="result-score-summary"
          >
            <span class="small text-ink-muted" aria-hidden="true">점수 요약</span>
            <strong class="font-mono text-ink-strong" aria-hidden="true">
              {{ correctCount }} / {{ totalCount }}
            </strong>
            <span class="visually-hidden">
              총 {{ totalCount }}문제 중 {{ correctCount }}문제 맞음
            </span>
          </div>
        </header>

        <Panel :accent="accentSlug" as="section" class="d-flex flex-column gap-4">
          <div v-if="attemptsError" data-testid="s14-attempts-error">
            <ErrorState
              :error="attemptsError"
              title="풀이 기록을 불러오지 못했어요"
              @retry="retryAttempts"
            />
          </div>

          <div v-else-if="resultCards.length === 0" data-testid="s14-empty-result">
            <EmptyState
              title="결과가 없어요"
              description="실험과 예측 퀴즈를 마치면 채점 결과와 해설을 이곳에서 확인할 수 있어요."
            >
              <template #action>
                <RouterLink
                  :to="`/experiments/${experiment.slug}`"
                  class="btn accent-btn touch-btn"
                  data-testid="go-experiment-btn"
                >
                  실험 하러 가기
                </RouterLink>
              </template>
            </EmptyState>
          </div>

          <div v-else class="d-flex flex-column gap-3" data-testid="s14-result-list">
            <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
              <h2 class="h5 mb-0 text-ink-strong">채점 결과</h2>
              <span
                v-if="resultSource === 'attempts'"
                class="small text-ink-muted"
                data-testid="s14-revisit-hint"
              >
                해설은 실험을 다시 하면 볼 수 있어요.
              </span>
            </div>

            <article
              v-for="card in resultCards"
              :key="card.questionId"
              class="result-card p-3 p-md-4 d-flex flex-column gap-2"
              :data-testid="`s14-card-${card.questionId}`"
            >
              <div class="d-flex flex-wrap align-items-start justify-content-between gap-2">
                <h3 class="h6 mb-0 text-ink-strong" data-testid="s14-question-body">
                  {{ card.body }}
                </h3>
                <span
                  class="badge verdict-badge d-inline-flex align-items-center gap-1"
                  :class="card.isCorrect ? 'verdict-correct' : 'verdict-wrong'"
                  :data-testid="`s14-verdict-${card.questionId}`"
                >
                  <span aria-hidden="true">{{ card.isCorrect ? "✓" : "✕" }}</span>
                  <span>{{ card.isCorrect ? "맞음" : "틀림" }}</span>
                </span>
              </div>

              <p class="small text-ink-muted mb-0" :data-testid="`s14-answer-${card.questionId}`">
                {{ card.answerLabel }}:
                <strong class="text-ink-strong">{{ card.answerText }}</strong>
              </p>

              <div
                v-if="card.explanation"
                class="explanation-box p-3"
                :data-testid="`s14-explanation-${card.questionId}`"
              >
                <span class="small text-ink-subtle d-block mb-1">해설</span>
                <MarkdownView :source="card.explanation" />
              </div>

              <p
                v-if="card.misconception"
                class="small misconception-note p-2 mb-0"
                :data-testid="`s14-misconception-${card.questionId}`"
              >
                확인해 볼 오개념: {{ card.misconception }}
              </p>
            </article>
          </div>

          <section
            v-if="visibleMetricBoxes.length > 0"
            class="metrics-summary p-3"
            aria-label="시뮬레이터 요약"
            data-testid="s14-metrics"
          >
            <h2 class="h6 text-ink-muted mb-3">시뮬레이터 요약</h2>
            <div class="row g-3">
              <div v-for="box in visibleMetricBoxes" :key="box.key" class="col-12 col-sm-4">
                <div class="metric-box p-3">
                  <span class="small text-ink-subtle d-block">{{ box.label }}</span>
                  <strong class="font-mono fs-4 text-ink-strong">{{ box.value }}</strong>
                </div>
              </div>
            </div>
          </section>

          <AdvisorNoticePanel
            :wrong-count="wrongCount"
            :is-authenticated="authStore.isAuthenticated"
            :email-verified="emailVerified"
            :is-advisor-context="isAdvisorContext"
          />
        </Panel>

        <Panel as="div">
          <RecommendationList context="result" :experiment="experiment.slug" />
        </Panel>

        <VideoList v-if="experiment.concepts.length > 0" :concepts="experiment.concepts" />

        <footer
          class="d-flex flex-wrap align-items-center justify-content-between gap-2 pb-3"
          data-testid="s14-footer"
        >
          <RouterLink
            :to="`/labs/${experiment.building_slug}`"
            class="btn btn-outline-light touch-btn"
            data-testid="go-lab-btn"
          >
            연구실로
          </RouterLink>
          <RouterLink
            to="/campus"
            class="btn btn-outline-light touch-btn"
            data-testid="go-campus-btn"
          >
            캠퍼스 지도
          </RouterLink>
        </footer>
      </template>
    </div>
  </div>
</template>

<style scoped>
.result-page {
  background:
    radial-gradient(
      circle at 18% 8%,
      color-mix(in srgb, var(--exp-accent, var(--color-building-os)) 16%, transparent),
      transparent 52%
    ),
    var(--color-base);
}

.anon-banner,
.score-pill,
.metrics-summary,
.result-card {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.metric-box,
.explanation-box {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.building-dot {
  width: 0.7rem;
  height: 0.7rem;
  border-radius: 999px;
  background-color: var(--exp-accent, var(--color-building-os));
  flex-shrink: 0;
}

.touch-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
}

.verdict-badge {
  font-size: 0.85rem;
  padding: 0.35rem 0.65rem;
}

.verdict-correct {
  background-color: color-mix(in srgb, var(--color-live) 22%, transparent);
  border: 1px solid var(--color-live);
  color: var(--color-ink-strong);
}

.verdict-wrong {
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
