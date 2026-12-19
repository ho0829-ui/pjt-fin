<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import {
  getExperimentDetail,
  getExperimentQuestions,
  type ExperimentDetail,
  type QuestionPublicItem,
} from "@/api/experiments";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";
import { BUILDING_SLUGS, buildingColorVar, type BuildingSlug } from "@/styles/tokens";

import ExperimentIntroStep from "./ExperimentIntroStep.vue";
import ExperimentStepBar, { type ExperimentStep } from "./ExperimentStepBar.vue";

const SUPPORTED_SIMULATOR_TYPES = new Set(["cpu_scheduler", "panel"]);

const route = useRoute();
const authStore = useAuthStore();

const loading = ref(true);
const loadError = ref<ApiError | null>(null);
const notFound = ref(false);
const experiment = ref<ExperimentDetail | null>(null);
const questions = ref<QuestionPublicItem[]>([]);

const currentStep = ref<ExperimentStep>(1);
const maxReachedStep = ref<ExperimentStep>(1);

const slug = computed(() => String(route.params.slug ?? ""));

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

const isSupportedSimulator = computed(() =>
  experiment.value ? SUPPORTED_SIMULATOR_TYPES.has(experiment.value.type_key) : false,
);

function goToStep(step: ExperimentStep): void {
  currentStep.value = step;
  if (step > maxReachedStep.value) {
    maxReachedStep.value = step;
  }
}

function handleStepSelect(step: ExperimentStep): void {
  if (step <= maxReachedStep.value) {
    currentStep.value = step;
  }
}

async function loadExperiment(): Promise<void> {
  loading.value = true;
  loadError.value = null;
  notFound.value = false;
  experiment.value = null;
  questions.value = [];
  currentStep.value = 1;
  maxReachedStep.value = 1;

  try {
    const detail = await getExperimentDetail(slug.value);
    experiment.value = detail;

    try {
      questions.value = await getExperimentQuestions(slug.value);
    } catch {
      questions.value = [];
    }
  } catch (err: unknown) {
    const apiErr = normalizeApiError(err);
    if (apiErr.status === 404 || apiErr.code === "NOT_FOUND") {
      notFound.value = true;
    } else {
      loadError.value = apiErr;
    }
  } finally {
    loading.value = false;
  }
}

watch(
  slug,
  () => {
    void loadExperiment();
  },
  { immediate: true },
);
</script>

<template>
  <div class="experiment-page min-vh-100 py-4" :style="rootStyle" data-testid="view-s13">
    <div class="container-xl">
      <div
        v-if="!authStore.isAuthenticated"
        class="anon-banner d-flex flex-wrap align-items-center justify-content-between gap-2 px-3 py-2 mb-3"
        role="status"
        data-testid="anon-notice"
      >
        <span class="small text-ink">로그인하지 않으면 진행이 저장되지 않아요.</span>
        <RouterLink
          :to="loginLink"
          class="btn btn-outline-light btn-sm"
          data-testid="anon-login-link"
        >
          로그인
        </RouterLink>
      </div>

      <Panel v-if="loading" data-testid="s13-loading">
        <LoadingState label="실험을 불러오는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s13-not-found">
        <EmptyState
          title="없는 실험이에요"
          description="요청한 실험이 아직 공개되지 않았거나 주소가 잘못되었어요."
        >
          <template #action>
            <RouterLink
              to="/campus"
              class="btn btn-outline-light btn-sm"
              data-testid="s13-back-campus"
            >
              연구실로 돌아가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s13-error">
        <ErrorState :error="loadError" title="실험을 불러오지 못했어요" @retry="loadExperiment" />
      </Panel>

      <template v-else-if="experiment">
        <header
          class="d-flex flex-wrap align-items-center justify-content-between gap-3 mb-4"
          data-testid="s13-header"
        >
          <div class="d-flex flex-wrap align-items-center gap-3">
            <RouterLink
              :to="`/labs/${experiment.building_slug}`"
              class="btn btn-outline-light btn-sm"
              data-testid="back-to-lab"
            >
              ← 연구실로
            </RouterLink>
            <div class="d-flex align-items-center gap-2">
              <span class="building-dot" aria-hidden="true" />
              <h1 class="h4 mb-0 text-ink-strong">
                {{ experiment.building_name }} · {{ experiment.title }}
              </h1>
            </div>
          </div>

          <ExperimentStepBar
            :current-step="currentStep"
            :max-reached-step="maxReachedStep"
            @select="handleStepSelect"
          />
        </header>

        <Panel :accent="accentSlug" as="section" class="experiment-main-panel">
          <ExperimentIntroStep
            v-if="currentStep === 1"
            :experiment="experiment"
            :has-questions="questions.length > 0"
            @next="goToStep(2)"
            @skip-to-operate="goToStep(3)"
          />

          <section v-else-if="currentStep === 2" data-testid="step-predict">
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
                  @click="goToStep(3)"
                >
                  ③ 조작 단계로 건너뛰기 →
                </button>
              </template>
            </EmptyState>
            <div v-else class="d-flex flex-column gap-3">
              <p class="text-ink-muted mb-0">예측 퀴즈 {{ questions.length }}문항</p>
              <div class="d-flex justify-content-end">
                <button
                  type="button"
                  class="btn accent-btn"
                  data-testid="quiz-next-btn"
                  @click="goToStep(3)"
                >
                  ③ 조작 단계로 →
                </button>
              </div>
            </div>
          </section>

          <section v-else-if="currentStep === 3" data-testid="step-operate">
            <EmptyState
              v-if="!isSupportedSimulator"
              title="이 시뮬레이터는 준비 중이에요"
              description="곧 조작 화면이 열릴 예정이에요. 설명과 퀴즈 결과는 지금도 확인할 수 있어요."
              data-testid="unsupported-simulator"
            />
            <div v-else class="p-3 text-ink-muted" data-testid="simulator-placeholder">
              시뮬레이터 영역 ({{ experiment.type_key }})
            </div>

            <div class="d-flex justify-content-end pt-3">
              <button
                type="button"
                class="btn accent-btn"
                data-testid="operate-next-btn"
                @click="goToStep(4)"
              >
                ④ 결과 확인하기 →
              </button>
            </div>
          </section>

          <section v-else data-testid="step-result">
            <p class="text-ink mb-3">실험 결과를 정리하고 있어요.</p>
            <RouterLink
              :to="`/experiments/${experiment.slug}/result`"
              class="btn accent-btn"
              data-testid="go-s14-btn"
            >
              다음 실험 추천 보기 →
            </RouterLink>
          </section>
        </Panel>
      </template>
    </div>
  </div>
</template>

<style scoped>
.experiment-page {
  background:
    radial-gradient(
      circle at 18% 8%,
      color-mix(in srgb, var(--exp-accent, var(--color-building-os)) 18%, transparent),
      transparent 52%
    ),
    var(--color-base);
}

.anon-banner {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.building-dot {
  width: 0.75rem;
  height: 0.75rem;
  border-radius: 50%;
  background-color: var(--exp-accent, var(--color-building-os));
  flex-shrink: 0;
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}
</style>
