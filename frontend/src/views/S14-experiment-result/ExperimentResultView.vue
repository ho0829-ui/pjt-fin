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
import InlineText from "@/components/markdown/InlineText.vue";
import MarkdownView from "@/components/markdown/MarkdownView.vue";
import AppIcon from "@/components/AppIcon.vue";
import BuildingScene from "@/components/BuildingScene.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import RecommendationList from "@/components/recommendation/RecommendationList.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import VideoList from "@/components/video/VideoList.vue";
import { simulatorMetricBoxes } from "@/simulators/metricBoxes";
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
  boxes.push(...simulatorMetricBoxes(m));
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
  <div class="page-shell" :style="rootStyle" data-testid="view-s14">
    <PageBar
      v-if="experiment && !loading && !notFound && !loadError"
      :title="experiment.title"
      eyebrow="실험 결과"
      accent="var(--exp-accent)"
      :back-to="`/experiments/${experiment.slug}`"
      back-label="실험으로"
      back-testid="back-to-experiment"
      :home-message="
        authStore.isAuthenticated
          ? '풀이 기록은 저장돼 있어서 내 연구실에서 다시 볼 수 있어요.'
          : '로그인하지 않아서 이 결과는 저장되지 않아요.'
      "
      data-testid="s14-header"
    >
      <div
        v-if="totalCount > 0"
        class="score-pill d-inline-flex align-items-center gap-2"
        data-testid="result-score-summary"
      >
        <span class="small" aria-hidden="true">점수 요약</span>
        <strong aria-hidden="true"> {{ correctCount }} / {{ totalCount }} </strong>
        <span class="visually-hidden">
          총 {{ totalCount }}문제 중 {{ correctCount }}문제 맞음
        </span>
      </div>
    </PageBar>
    <PageBar v-else title="실험 결과" title-as="p" />

    <BuildingScene :place="accentSlug" />
    <div class="page-body page-body--scene d-flex flex-column gap-4">
      <div
        v-if="!authStore.isAuthenticated"
        class="tint-box d-flex flex-wrap align-items-center justify-content-between gap-2 px-4 py-2"
        role="status"
        data-testid="s14-anon-notice"
      >
        <span class="small text-ink">로그인하면 기록과 맞춤 추천을 받을 수 있어요.</span>
        <RouterLink :to="loginLink" class="notice-link small" data-testid="s14-login-link">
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
            <RouterLink to="/campus" class="btn btn-outline-light" data-testid="s14-back-campus">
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
        <section class="d-flex flex-column gap-4">
          <div v-if="attemptsError" class="panel" data-testid="s14-attempts-error">
            <ErrorState
              :error="attemptsError"
              title="풀이 기록을 불러오지 못했어요"
              @retry="retryAttempts"
            />
          </div>

          <div v-else-if="resultCards.length === 0" class="panel" data-testid="s14-empty-result">
            <EmptyState
              title="결과가 없어요"
              description="실험과 예측 퀴즈를 마치면 채점 결과와 해설을 이곳에서 확인할 수 있어요."
            >
              <template #action>
                <RouterLink
                  :to="`/experiments/${experiment.slug}`"
                  class="btn accent-btn"
                  data-testid="go-experiment-btn"
                >
                  실험 하러 가기
                </RouterLink>
              </template>
            </EmptyState>
          </div>

          <div v-else class="d-flex flex-column gap-3" data-testid="s14-result-list">
            <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
              <h2 class="section-title">채점 결과</h2>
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
              class="panel result-card"
              :class="card.isCorrect ? 'is-correct' : 'is-wrong'"
              :data-testid="`s14-card-${card.questionId}`"
            >
              <span class="tile" aria-hidden="true">
                <AppIcon :name="card.isCorrect ? 'check' : 'cross'" />
              </span>
              <div class="result-card__text">
                <span
                  class="tag align-self-start"
                  :class="card.isCorrect ? 'tag--good' : 'tag--bad'"
                  :data-testid="`s14-verdict-${card.questionId}`"
                >
                  {{ card.isCorrect ? "맞음" : "틀림" }}
                </span>
                <h3 class="feed__title" data-testid="s14-question-body">
                  <InlineText :text="card.body" />
                </h3>

                <p class="text-ink-muted mb-0" :data-testid="`s14-answer-${card.questionId}`">
                  {{ card.answerLabel }}:
                  <strong class="text-ink-strong"><InlineText :text="card.answerText" /></strong>
                </p>

                <div
                  v-if="card.explanation"
                  class="soft-box p-3 mt-1"
                  :data-testid="`s14-explanation-${card.questionId}`"
                >
                  <span class="small fw-bold text-ink-muted d-block mb-1">해설</span>
                  <MarkdownView :source="card.explanation" />
                </div>

                <p
                  v-if="card.misconception"
                  class="tint-box p-3 mb-0"
                  :data-testid="`s14-misconception-${card.questionId}`"
                >
                  확인해 볼 오개념: <InlineText :text="card.misconception" />
                </p>
              </div>
            </article>
          </div>

          <section
            v-if="visibleMetricBoxes.length > 0"
            aria-label="시뮬레이터 요약"
            data-testid="s14-metrics"
          >
            <h2 class="section-title mb-3">시뮬레이터 요약</h2>
            <div class="metric-grid">
              <div v-for="box in visibleMetricBoxes" :key="box.key" class="panel metric">
                <span class="metric__label">{{ box.label }}</span>
                <strong class="metric__value">{{ box.value }}</strong>
              </div>
            </div>
          </section>

          <AdvisorNoticePanel
            :wrong-count="wrongCount"
            :is-authenticated="authStore.isAuthenticated"
            :email-verified="emailVerified"
            :is-advisor-context="isAdvisorContext"
          />
        </section>

        <RecommendationList context="result" :experiment="experiment.slug" />

        <VideoList v-if="experiment.concepts.length > 0" :concepts="experiment.concepts" />

        <footer
          class="d-flex flex-wrap align-items-center justify-content-between gap-2 pb-3"
          data-testid="s14-footer"
        >
          <RouterLink
            :to="`/labs/${experiment.building_slug}`"
            class="btn btn-outline-light"
            data-testid="go-lab-btn"
          >
            연구실로
          </RouterLink>
          <RouterLink to="/campus" class="btn btn-outline-light" data-testid="go-campus-btn">
            캠퍼스 지도
          </RouterLink>
        </footer>
      </template>
    </div>
  </div>
</template>

<style scoped>
.score-pill {
  padding: 0.5rem 1rem;
  color: var(--color-on-accent);
  font-size: 1.0625rem;
  background-color: var(--exp-accent, var(--color-building-os));
  border-radius: 999px;
}

.result-card {
  display: flex;
  gap: 1rem;
  align-items: flex-start;
  padding: 1.25rem;
}

.result-card.is-correct {
  --tile: var(--color-live);
}

.result-card.is-wrong {
  --tile: var(--color-building-lounge);
}

.result-card__text {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 0.5rem;
  min-width: 0;
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-on-accent);
  font-weight: 700;
}

@media (max-width: 575.98px) {
  .result-card > .tile {
    display: none;
  }
}
</style>
