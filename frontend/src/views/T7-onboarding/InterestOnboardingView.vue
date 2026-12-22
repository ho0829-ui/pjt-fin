<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import { putInterests, type InterestGoal, type InterestLevel } from "@/api/recommendations";
import { ErrorState, LoadingState } from "@/components/states";
import { OPEN_LABS, type LabSlug } from "@/constants/labs";
import { useAuthStore } from "@/stores/auth";
import { buildingColorVar } from "@/styles/tokens";
import { safeRedirect } from "@/views/_auth/redirect";

import RadioQuestion from "./RadioQuestion.vue";

type Step = 1 | 2 | 3;

const TOTAL_STEPS = 3;
const DONE_DELAY_MS = 800;

const GOAL_OPTIONS: { value: InterestGoal; label: string }[] = [
  { value: "interview", label: "면접 준비" },
  { value: "fundamentals", label: "기초 다지기" },
  { value: "project", label: "프로젝트 활용" },
];
const LEVEL_OPTIONS: { value: InterestLevel; label: string }[] = [
  { value: "beginner", label: "처음이에요" },
  { value: "intermediate", label: "기본은 알아요" },
  { value: "advanced", label: "자신 있어요" },
];
const STEP_TITLES: Record<Step, string> = {
  1: "어떤 연구동이 궁금한가요?",
  2: "무엇을 위해 공부하나요?",
  3: "지금 CS 실력은 어느 정도인가요?",
};
const FIELD_STEP: Record<string, Step> = {
  preferred_buildings: 1,
  goal: 2,
  level: 3,
};

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const step = ref<Step>(1);
const buildings = ref<LabSlug[]>([]);
const goal = ref<InterestGoal | null>(null);
const level = ref<InterestLevel | null>(null);
const saving = ref(false);
const done = ref(false);
const saveError = ref<ApiError | null>(null);
const fieldErrors = ref<Partial<Record<Step, string>>>({});
const forceLoggedOut = ref(false);
const headingRef = ref<HTMLElement | null>(null);

let doneTimer: ReturnType<typeof setTimeout> | null = null;
// 저장 응답이 오기 전에 화면을 떠났으면 응답을 무시한다(떠난 뒤 다른 화면으로 끌고 가지 않게).
let unmounted = false;

const isLoggedIn = computed(() => authStore.isAuthenticated && !forceLoggedOut.value);
const nextPath = computed(() => safeRedirect(route.query.next, "/campus"));
const loginLink = computed(() => ({ path: "/login", query: { redirect: route.fullPath } }));
const canGoNext = computed(() => {
  if (step.value === 2) return goal.value !== null;
  if (step.value === 3) return level.value !== null;
  return true;
});
const buildingsSummary = computed(() =>
  buildings.value.length === 0
    ? "아직 모르겠어요"
    : OPEN_LABS.filter((l) => buildings.value.includes(l.slug))
        .map((l) => l.name)
        .join(", "),
);

watch(step, async () => {
  await nextTick();
  headingRef.value?.focus();
});

function toggleBuilding(slug: LabSlug): void {
  buildings.value = buildings.value.includes(slug)
    ? buildings.value.filter((s) => s !== slug)
    : [...buildings.value, slug];
}

function goNext(): void {
  if (!canGoNext.value) return;
  if (step.value < TOTAL_STEPS) step.value = (step.value + 1) as Step;
}

function goPrev(): void {
  if (step.value > 1) step.value = (step.value - 1) as Step;
}

function buildPayload() {
  // 화면 순서로 정렬하고 중복을 없앤다(선택 순서와 관계없이 같은 본문)
  const preferred = OPEN_LABS.map((l) => l.slug).filter((s) => buildings.value.includes(s));
  return { preferred_buildings: preferred, goal: goal.value!, level: level.value! };
}

/** `"msg"`, `["msg"]`, `{"0": ["msg"]}`처럼 중첩된 details에서 첫 메시지를 찾는다. */
function firstMessage(value: unknown): string | null {
  if (typeof value === "string") return value;
  const children = Array.isArray(value)
    ? value
    : value && typeof value === "object"
      ? Object.values(value)
      : [];
  for (const child of children) {
    const msg = firstMessage(child);
    if (msg) return msg;
  }
  return null;
}

async function save(): Promise<void> {
  if (saving.value || goal.value === null || level.value === null) return;
  const target = nextPath.value;
  saving.value = true;
  saveError.value = null;
  fieldErrors.value = {};
  try {
    await putInterests(buildPayload());
    if (unmounted) return;
    done.value = true;
    doneTimer = setTimeout(() => {
      void router.push(target);
    }, DONE_DELAY_MS);
  } catch (err) {
    if (unmounted) return;
    const e = normalizeApiError(err);
    if (e.status === 401) {
      forceLoggedOut.value = true;
    } else if (e.status === 400) {
      const errors: Partial<Record<Step, string>> = {};
      let target: Step | null = null;
      for (const [field, value] of Object.entries(e.details ?? {})) {
        const s = FIELD_STEP[field] ?? 3;
        const msg = firstMessage(value) ?? e.message;
        if (msg && !errors[s]) errors[s] = msg;
        if (target === null || s < target) target = s;
      }
      if (target === null) {
        target = 3;
        errors[3] = e.message || "입력값을 확인해 주세요.";
      }
      fieldErrors.value = errors;
      step.value = target;
    } else {
      saveError.value = e;
    }
  } finally {
    saving.value = false;
  }
}

function later(): void {
  if (saving.value) return;
  void router.push(nextPath.value);
}

onBeforeUnmount(() => {
  unmounted = true;
  if (doneTimer) clearTimeout(doneTimer);
});
</script>

<template>
  <section class="onboarding d-flex flex-column gap-3" data-testid="view-t7">
    <div v-if="!authStore.initialized" class="panel" data-testid="t7-auth-loading">
      <LoadingState label="로그인 상태를 확인하는 중…" />
    </div>

    <template v-else-if="!isLoggedIn">
      <div class="panel p-3 d-flex flex-column gap-3" data-testid="t7-anon">
        <h2 class="h6 mb-0 text-ink-strong">관심사 문답</h2>
        <p class="small text-ink mb-0">로그인하면 맞춤 추천을 받을 수 있어요.</p>
        <div class="d-flex flex-wrap gap-2">
          <RouterLink
            :to="loginLink"
            class="btn btn-sm touch-btn primary-btn"
            data-testid="t7-login-link"
          >
            로그인
          </RouterLink>
          <RouterLink
            to="/campus"
            class="btn btn-outline-light btn-sm touch-btn"
            data-testid="t7-browse"
          >
            둘러보기
          </RouterLink>
        </div>
      </div>
    </template>

    <div v-else-if="done" class="panel p-3" role="status" data-testid="t7-done">
      <h2 class="h6 mb-1 text-ink-strong">추천 준비가 끝났어요</h2>
      <p class="small text-ink-muted mb-0">잠시 후 이동할게요…</p>
    </div>

    <div v-else-if="saveError" class="panel" data-testid="t7-error">
      <ErrorState
        :error="saveError"
        title="관심사를 저장하지 못했어요"
        retry-label="다시 저장"
        @retry="save"
      />
      <div class="px-4 pb-4">
        <button
          type="button"
          class="btn btn-link btn-sm touch-btn later-link p-0"
          data-testid="t7-error-later"
          @click="later"
        >
          나중에 할게요
        </button>
      </div>
    </div>

    <template v-else>
      <div class="d-flex align-items-center justify-content-between gap-2">
        <span class="small text-ink-muted" role="status" data-testid="t7-progress">
          <span aria-hidden="true">{{ step }} / {{ TOTAL_STEPS }}</span>
          <span class="visually-hidden">{{ TOTAL_STEPS }}단계 중 {{ step }}단계</span>
        </span>
        <button
          type="button"
          class="btn btn-link btn-sm touch-btn later-link"
          :disabled="saving"
          data-testid="t7-later"
          @click="later"
        >
          나중에
        </button>
      </div>
      <p class="small text-ink-subtle mb-0">이미 답했다면 새로 답한 내용으로 바뀌어요.</p>

      <h2
        ref="headingRef"
        class="h6 mb-0 text-ink-strong step-title"
        tabindex="-1"
        data-testid="t7-step-title"
      >
        {{ STEP_TITLES[step] }}
      </h2>

      <div v-if="step === 1" class="d-flex flex-column gap-2" data-testid="t7-step-1">
        <p class="small text-ink-muted mb-0">여러 개 골라도 되고, 안 골라도 돼요.</p>
        <div class="d-grid gap-2 lab-grid" role="group" :aria-label="STEP_TITLES[1]">
          <label
            v-for="lab in OPEN_LABS"
            :key="lab.slug"
            class="lab-card d-flex align-items-center gap-3 p-3"
            :class="buildings.includes(lab.slug) ? 'is-selected' : ''"
            :style="{ '--lab-color': buildingColorVar(lab.slug) }"
            :data-testid="`t7-lab-${lab.slug}`"
          >
            <input
              type="checkbox"
              class="form-check-input mt-0"
              :checked="buildings.includes(lab.slug)"
              @change="toggleBuilding(lab.slug)"
            />
            <span class="d-flex flex-column flex-grow-1">
              <span class="fw-semibold text-ink-strong">{{ lab.name }}</span>
              <span class="small text-ink-muted">{{ lab.hint }}</span>
            </span>
            <span v-if="buildings.includes(lab.slug)" class="small selected-mark">
              <span aria-hidden="true">✓ </span>선택됨
            </span>
          </label>
        </div>
        <p class="small text-ink-muted mb-0" data-testid="t7-lab-summary">
          선택: {{ buildingsSummary }}
        </p>
      </div>

      <RadioQuestion
        v-else-if="step === 2"
        v-model="goal"
        name="t7-goal"
        :label="STEP_TITLES[2]"
        :options="GOAL_OPTIONS"
        data-testid="t7-step-2"
      />

      <RadioQuestion
        v-else
        v-model="level"
        name="t7-level"
        :label="STEP_TITLES[3]"
        :options="LEVEL_OPTIONS"
        data-testid="t7-step-3"
      />

      <p
        v-if="fieldErrors[step]"
        class="small field-error mb-0"
        role="alert"
        data-testid="t7-field-error"
      >
        {{ fieldErrors[step] }}
      </p>

      <div class="d-flex justify-content-between gap-2 mt-2">
        <button
          type="button"
          class="btn btn-outline-light btn-sm touch-btn"
          :disabled="step === 1 || saving"
          data-testid="t7-prev"
          @click="goPrev"
        >
          이전
        </button>
        <button
          v-if="step < TOTAL_STEPS"
          type="button"
          class="btn btn-sm touch-btn primary-btn"
          :disabled="!canGoNext"
          data-testid="t7-next"
          @click="goNext"
        >
          다음
        </button>
        <button
          v-else
          type="button"
          class="btn btn-sm touch-btn primary-btn"
          :disabled="!canGoNext || saving"
          :aria-busy="saving"
          data-testid="t7-save"
          @click="save"
        >
          <span v-if="saving" class="spinner-border spinner-border-sm me-1" aria-hidden="true" />
          저장하고 시작하기
        </button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.primary-btn {
  color: var(--color-base);
  background-color: var(--color-live);
  border: 1px solid var(--color-live);
}

.primary-btn:disabled {
  opacity: 0.45;
}

.later-link {
  color: var(--color-ink-muted);
}

.step-title:focus {
  outline: none;
}

.step-title:focus-visible {
  outline: 2px solid var(--color-ink-muted);
  outline-offset: 2px;
}

.lab-card {
  min-height: var(--touch-min);
  border: 1px solid var(--color-line);
  border-left: 4px solid var(--lab-color);
  border-radius: var(--panel-radius-sm);
  background-color: var(--color-card);
  cursor: pointer;
}

.lab-card.is-selected {
  border-color: var(--lab-color);
  box-shadow: inset 0 0 0 1px var(--lab-color);
}

.lab-card:focus-within {
  outline: 2px solid var(--lab-color);
  outline-offset: 2px;
}

.selected-mark {
  color: var(--lab-color);
}

.field-error {
  color: var(--color-building-lounge);
}
</style>
