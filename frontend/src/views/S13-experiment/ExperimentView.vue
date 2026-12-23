<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { getAdvisorAssignment, type AdvisorAssignmentDetail } from "@/api/advisor";
import { getBuilding } from "@/api/buildings";
import { normalizeApiError, type ApiError } from "@/api/errors";
import {
  getExperimentDetail,
  getExperimentProgress,
  getExperimentQuestions,
  getMyProgress,
  getQuestionHint,
  putExperimentProgress,
  submitQuestionAttempt,
  type ExperimentDetail,
  type ExperimentProgress,
  type ExperimentProgressUpdate,
} from "@/api/experiments";
import AssistantPanel from "@/components/assistant/AssistantPanel.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { SIMULATOR_STATE_MAX_BYTES } from "@/simulators";
import { panelLabFor } from "@/simulators/panel/labs";
import SimulatorHost from "@/simulators/SimulatorHost.vue";
import { stateByteLength, type SimulatorState } from "@/simulators/simulatorState";
import { useAuthStore } from "@/stores/auth";
import { useExperimentHandoffStore } from "@/stores/experimentHandoff";
import { ROOM_STAGE_COUNT, roomStageFor } from "@/three/roomStageData";
import { BUILDING_SLUGS, buildingColorVar, type BuildingSlug } from "@/styles/tokens";

import AssignmentBanner from "./AssignmentBanner.vue";
import { extractValidLastState, resolveStartState } from "./configPriority";
import { readSharedSetup } from "./sharedSetup";
import ExperimentIntroStep from "./ExperimentIntroStep.vue";
import ExperimentQuizStep from "./ExperimentQuizStep.vue";
import ExperimentResultStep from "./ExperimentResultStep.vue";
import ExperimentScene from "./ExperimentScene.vue";
import ExperimentStepBar, { type ExperimentStep } from "./ExperimentStepBar.vue";
import {
  normalizeQuestionList,
  type AttemptState,
  type ExperimentQuestion,
  type QuestionHintState,
  type SavedQuizAnswer,
  type SimulatorMetricsSummary,
  type SubmittedAttemptRecord,
} from "./quizTypes";
import { restoreSimulator } from "./restoreSimulator";
import ResumeBanner from "./ResumeBanner.vue";
import { readSavedQuiz, withoutSavedQuiz, withSavedQuiz } from "./savedQuiz";

const PROGRESS_SAVE_DEBOUNCE_MS = 3000;
const DESKTOP_BREAKPOINT_QUERY = "(min-width: 992px)";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const handoffStore = useExperimentHandoffStore();

const loading = ref(true);
const loadError = ref<ApiError | null>(null);
const notFound = ref(false);
const experiment = ref<ExperimentDetail | null>(null);
const questions = ref<ExperimentQuestion[]>([]);
const initialProgress = ref<ExperimentProgress | null>(null);
const currentProgressStatus = ref<string | null>(null);

const assignment = ref<AdvisorAssignmentDetail | null>(null);
const assignmentBannerMode = ref<"none" | "loaded" | "unauthenticated" | "error" | "mismatch">(
  "none",
);

/** 배너에 답하지 않았을 때 기본은 "처음부터"(false). "이어서 하기" 선택 시에만 true로 전환한다. */
const useResumedState = ref(false);
const resumePromptDismissed = ref(false);
/** "처음부터"를 고르면 저장돼 있던 시뮬레이터 상태를 답과 함께 다시 저장하지 않는다. */
const savedStateDiscarded = ref(false);
const simulatorResetCounter = ref(0);

const currentStep = ref<ExperimentStep>(1);
const maxReachedStep = ref<ExperimentStep>(1);
const quizAnswers = ref<Record<number, SavedQuizAnswer>>({});
const hintStates = ref<Record<number, QuestionHintState>>({});
const attemptStates = ref<Record<number, AttemptState>>({});
const completedSaved = ref(false);
const currentQuestionId = ref<number | null>(null);
const simulatorMetrics = ref<SimulatorMetricsSummary | null>(null);
const latestSimulatorState = ref<SimulatorState | null>(null);
const reentryState = ref<SimulatorState | null>(null);
/** 저장하지 않는 무대(페이지 교체)의 진행. ②를 떠났다 돌아올 때만 쓴다. */
const reentryLabState = shallowRef<unknown>(null);
const simulatorHostRef = ref<InstanceType<typeof SimulatorHost> | null>(null);
const stateTickVersion = ref(0);

const isDesktop = ref(
  typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia(DESKTOP_BREAKPOINT_QUERY).matches
    : true,
);
const assistantSheetOpen = ref(false);
/** 넓은 화면에서는 조교를 장면 위에 띄운다. */
const assistantDrawerOpen = ref(false);
const desktopAssistantBtnRef = ref<HTMLButtonElement | null>(null);
const mobileAssistantBtnRef = ref<HTMLButtonElement | null>(null);
const mobileSheetRef = ref<HTMLDivElement | null>(null);
const showAnonAskNotice = ref(false);

const saveError = ref<ApiError | null>(null);
const lastFailedSavePayload = ref<ExperimentProgressUpdate | null>(null);

let debounceTimer: ReturnType<typeof setTimeout> | null = null;
let pendingSaveState: SimulatorState | null = null;
let pendingSaveFromHost = false;
let pendingAnswerSave = false;
let desktopMediaQuery: MediaQueryList | null = null;
let loadSeq = 0;

const slug = computed(() => String(route.params.slug ?? ""));

const assignmentIdParam = computed<number | null>(() => {
  const raw = route.query.assignment;
  const text = Array.isArray(raw) ? raw[0] : raw;
  if (!text) return null;
  const parsed = Number(text);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
});

const hasAssignmentQuery = computed(() => {
  const raw = route.query.assignment;
  const text = Array.isArray(raw) ? raw[0] : raw;
  return Boolean(text && text.trim() !== "");
});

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

const validSavedLastState = computed(() =>
  experiment.value
    ? extractValidLastState(initialProgress.value?.last_state, experiment.value.type_key)
    : null,
);

const showResumeBanner = computed(
  () =>
    authStore.isAuthenticated &&
    !resumePromptDismissed.value &&
    validSavedLastState.value !== null &&
    assignment.value === null,
);

const startState = computed(() => {
  if (!experiment.value) {
    return { config: {}, initialTick: 0, initialPanelStep: 0, source: "default" as const };
  }
  return resolveStartState({
    typeKey: experiment.value.type_key,
    reentryState: reentryState.value,
    assignmentConfig: assignment.value?.simulator_config,
    lastState: initialProgress.value?.last_state,
    defaultConfig: experiment.value.config,
    useLastState: useResumedState.value,
  });
});

const isAssistantVisible = computed(() => isDesktop.value || assistantSheetOpen.value);

const answeredQuestions = computed(() =>
  questions.value.filter((q) => quizAnswers.value[q.id]?.answer !== undefined),
);

const quizLocked = computed(() =>
  Object.values(attemptStates.value).some(
    (state) => state.status === "succeeded" || state.status === "submitting",
  ),
);

/**
 * 조교 패널이 열려 있을 때만 현재 tick 기준 simulatorState를 계산한다 (§7).
 */
const assistantSimulatorState = computed<SimulatorState | null>(() => {
  void stateTickVersion.value;
  if (!isAssistantVisible.value) return null;
  return simulatorHostRef.value?.getSimulatorState() ?? latestSimulatorState.value;
});

function clearDebounceTimer(): void {
  if (debounceTimer !== null) {
    clearTimeout(debounceTimer);
    debounceTimer = null;
  }
}

function warnOversizedState(bytes: number): void {
  console.warn(
    `[S13] simulator_state 크기가 ${SIMULATOR_STATE_MAX_BYTES}바이트를 초과(${bytes}B)해 저장을 건너뜁니다.`,
  );
}

async function sendProgressSave(payload: ExperimentProgressUpdate): Promise<void> {
  if (!authStore.isAuthenticated || !experiment.value) return;

  const reqSeq = loadSeq;
  const targetSlug = experiment.value.slug;

  if (payload.last_state !== undefined && payload.last_state !== null) {
    const bytes = stateByteLength(payload.last_state);
    if (bytes > SIMULATOR_STATE_MAX_BYTES) {
      warnOversizedState(bytes);
      return;
    }
  }

  try {
    const updated = await putExperimentProgress(targetSlug, payload);
    if (reqSeq !== loadSeq || experiment.value?.slug !== targetSlug || slug.value !== targetSlug) {
      return;
    }
    // 먼저 보낸 답 저장의 응답이 완료 응답보다 늦게 와도 끝낸 실험을 되돌리지 않는다.
    if (currentProgressStatus.value !== "completed") currentProgressStatus.value = updated.status;
    // 실험 상태 없이 답만 저장했을 때는 예전 시뮬레이터 상태가 그대로 남아 있어 이어서 할 수 있다.
    if (payload.last_state && latestSimulatorState.value !== null) {
      resumePromptDismissed.value = true;
    }
    saveError.value = null;
    lastFailedSavePayload.value = null;
  } catch (err: unknown) {
    if (reqSeq !== loadSeq || experiment.value?.slug !== targetSlug || slug.value !== targetSlug) {
      return;
    }
    saveError.value = normalizeApiError(err);
    lastFailedSavePayload.value = payload;
  }
}

/** 상태를 저장하면서, 채점 전이면 고른 답도 함께 싣는다. 과제 풀이의 답은 싣지 않는다. */
function saveInProgress(state: SimulatorState | Record<string, unknown>): void {
  pendingAnswerSave = false;
  const lastState: Record<string, unknown> = { ...state };
  const attempts = initialProgress.value?.attempts;
  const canSaveQuiz = attempts !== undefined && assignment.value === null && !quizLocked.value;
  void sendProgressSave({
    status: "in_progress",
    last_state: canSaveQuiz
      ? withSavedQuiz(lastState, questions.value, quizAnswers.value, attempts)
      : lastState,
  });
}

/** 답을 고르면 시뮬레이터 상태와 같은 3초 뒤에 저장한다. */
function scheduleAnswerSave(): void {
  if (!authStore.isAuthenticated || !experiment.value) return;
  if (assignment.value !== null || quizLocked.value) return;
  pendingAnswerSave = true;
  clearDebounceTimer();
  debounceTimer = setTimeout(flushPendingStateSave, PROGRESS_SAVE_DEBOUNCE_MS);
}

/** 답을 저장할 때 함께 둘 실험 상태. 이번에 실험한 것이 없으면 전에 저장된 상태를 지우지 않는다. */
function stateBesideAnswers(): SimulatorState | Record<string, unknown> | null {
  if (!experiment.value) return null;
  if (latestSimulatorState.value) return latestSimulatorState.value;
  const saved = savedStateDiscarded.value ? null : validSavedLastState.value;
  return saved ? withoutSavedQuiz(saved) : { type: experiment.value.type_key };
}

function scheduleStateSave(state: SimulatorState): void {
  latestSimulatorState.value = state;
  stateTickVersion.value += 1;
  if (!authStore.isAuthenticated || !experiment.value) return;

  pendingSaveState = state;
  pendingSaveFromHost = false;
  clearDebounceTimer();
  debounceTimer = setTimeout(() => {
    const toSave = pendingSaveState;
    pendingSaveState = null;
    debounceTimer = null;
    if (toSave) saveInProgress(toSave);
  }, PROGRESS_SAVE_DEBOUNCE_MS);
}

function handleSimulatorActivity(): void {
  stateTickVersion.value += 1;
  if (!authStore.isAuthenticated || !experiment.value) return;
  pendingSaveFromHost = true;
  clearDebounceTimer();
  debounceTimer = setTimeout(() => {
    const shouldRead = pendingSaveFromHost;
    pendingSaveFromHost = false;
    debounceTimer = null;
    const toSave = shouldRead
      ? (simulatorHostRef.value?.getSimulatorState() ?? null)
      : pendingSaveState;
    pendingSaveState = null;
    if (toSave) {
      latestSimulatorState.value = toSave;
      saveInProgress(toSave);
    }
  }, PROGRESS_SAVE_DEBOUNCE_MS);
}

function flushPendingStateSave(): void {
  if (!pendingSaveState && !pendingSaveFromHost && !pendingAnswerSave) {
    clearDebounceTimer();
    return;
  }
  const toSave = pendingSaveFromHost
    ? (simulatorHostRef.value?.getSimulatorState() ?? pendingSaveState)
    : pendingSaveState;
  const answersPending = pendingAnswerSave;
  discardPendingSave();
  if (toSave) {
    latestSimulatorState.value = toSave;
    saveInProgress(toSave);
  } else if (answersPending) {
    const beside = stateBesideAnswers();
    if (beside) saveInProgress(beside);
  }
}

function retryProgressSave(): void {
  if (lastFailedSavePayload.value) {
    void sendProgressSave(lastFailedSavePayload.value);
  }
}

function finalizeExperimentCompletion(): void {
  if (completedSaved.value) return;
  completedSaved.value = true;
  resumePromptDismissed.value = true;

  const attempts: SubmittedAttemptRecord[] = [];
  for (const q of answeredQuestions.value) {
    const res = attemptStates.value[q.id]?.result;
    if (res) {
      attempts.push({ questionId: q.id, result: res });
    }
  }
  handleResultCompleted(attempts);
}

async function requestQuestionHint(question: ExperimentQuestion): Promise<void> {
  if (quizLocked.value) return;
  const reqSeq = loadSeq;
  const targetSlug = slug.value;
  const prev: QuestionHintState = hintStates.value[question.id] ?? {
    hints: [],
    maxViewedLevel: quizAnswers.value[question.id]?.hintLevel ?? 0,
    hasNext: true,
    loading: false,
    error: null,
  };
  if (prev.loading || !prev.hasNext) return;

  const nextLevel = (prev.maxViewedLevel + 1) as 1 | 2 | 3;
  if (nextLevel > 3) return;

  hintStates.value = {
    ...hintStates.value,
    [question.id]: { ...prev, loading: true, error: null },
  };

  try {
    const res = await getQuestionHint(question.id, nextLevel);
    if (reqSeq !== loadSeq || slug.value !== targetSlug) return;
    const maxViewedLevel = Math.max(prev.maxViewedLevel, res.level);
    hintStates.value = {
      ...hintStates.value,
      [question.id]: {
        hints: [...prev.hints, res],
        maxViewedLevel,
        hasNext: res.has_next,
        loading: false,
        error: null,
      },
    };

    const existing = quizAnswers.value[question.id];
    if (existing) {
      quizAnswers.value = {
        ...quizAnswers.value,
        [question.id]: {
          ...existing,
          hintLevel: Math.max(existing.hintLevel, maxViewedLevel),
        },
      };
    }
  } catch (err: unknown) {
    if (reqSeq !== loadSeq || slug.value !== targetSlug) return;
    const apiErr = normalizeApiError(err);
    if (apiErr.status === 404 || apiErr.code === "NOT_FOUND") {
      hintStates.value = {
        ...hintStates.value,
        [question.id]: {
          ...prev,
          hasNext: false,
          loading: false,
          error: null,
        },
      };
      return;
    }
    hintStates.value = {
      ...hintStates.value,
      [question.id]: {
        ...prev,
        loading: false,
        error: apiErr,
      },
    };
  }
}

async function submitOneAttempt(question: ExperimentQuestion): Promise<void> {
  const existing = attemptStates.value[question.id];
  if (existing?.status === "succeeded" || existing?.status === "submitting") return;

  const saved = quizAnswers.value[question.id];
  if (!saved || saved.answer === undefined) return;

  const reqSeq = loadSeq;
  const targetSlug = slug.value;
  const hintLevel = Math.max(saved.hintLevel, hintStates.value[question.id]?.maxViewedLevel ?? 0);

  attemptStates.value = {
    ...attemptStates.value,
    [question.id]: { status: "submitting" },
  };

  try {
    const result = await submitQuestionAttempt(question.id, {
      answer: saved.answer,
      context: assignment.value !== null ? "advisor" : "experiment",
      hint_level: hintLevel,
      elapsed_ms: saved.elapsedMs,
    });
    if (reqSeq !== loadSeq || slug.value !== targetSlug) return;
    attemptStates.value = {
      ...attemptStates.value,
      [question.id]: { status: "succeeded", result },
    };

    const allSucceeded = answeredQuestions.value.every(
      (q) => attemptStates.value[q.id]?.status === "succeeded",
    );
    if (allSucceeded) {
      finalizeExperimentCompletion();
    }
  } catch (err: unknown) {
    if (reqSeq !== loadSeq || slug.value !== targetSlug) return;
    attemptStates.value = {
      ...attemptStates.value,
      [question.id]: { status: "failed", error: normalizeApiError(err) },
    };
  }
}

async function submitPendingAttempts(): Promise<void> {
  if (answeredQuestions.value.length === 0) {
    finalizeExperimentCompletion();
    return;
  }
  const toSubmit = answeredQuestions.value.filter((q) => {
    const st = attemptStates.value[q.id]?.status;
    return st === undefined || st === "idle";
  });
  await Promise.all(toSubmit.map((q) => submitOneAttempt(q)));
}

function handleResultCompleted(attempts: SubmittedAttemptRecord[]): void {
  discardPendingSave();

  if (experiment.value) {
    handoffStore.setResult({
      experimentSlug: experiment.value.slug,
      attempts: attempts.map(({ questionId, result }) => ({
        questionId,
        is_correct: result.is_correct,
        answer: result.answer,
        explanation: result.explanation,
        misconception: result.misconception,
      })),
      metrics: simulatorMetrics.value ? { ...simulatorMetrics.value } : null,
    });
  }

  if (!authStore.isAuthenticated || !experiment.value) return;

  const payload: ExperimentProgressUpdate = { status: "completed" };
  const stateToSave =
    latestSimulatorState.value ?? simulatorHostRef.value?.getSimulatorState() ?? null;
  if (stateToSave) {
    const bytes = stateByteLength(stateToSave);
    if (bytes <= SIMULATOR_STATE_MAX_BYTES) {
      payload.last_state = stateToSave;
    } else {
      warnOversizedState(bytes);
    }
  }
  void sendProgressSave(payload);
}

function handleAskAboutExperiment(): void {
  if (!experiment.value) return;
  if (!authStore.isAuthenticated) {
    showAnonAskNotice.value = true;
    return;
  }
  const state = simulatorHostRef.value?.getSimulatorState() ?? latestSimulatorState.value;
  handoffStore.setQuestionAttachment({
    experimentSlug: experiment.value.slug,
    simulatorState: state,
  });
  void router.push({
    path: "/lounge/write",
    query: { experiment: experiment.value.slug },
  });
}

function discardPendingSave(): void {
  clearDebounceTimer();
  pendingSaveState = null;
  pendingSaveFromHost = false;
  pendingAnswerSave = false;
}

/**
 * 저장된 답과 실험 상태를 되살린다. 쓸 수 있는 답이 하나라도 있으면 ③ 문제로, 없으면(답 없이 저장된
 * 값, 바뀐 문항, 이미 채점한 답) ② 실험으로 보낸다. 앞 단계는 눌러서 돌아갈 수 있다.
 */
function handleResumeContinue(): void {
  const pickedBefore = answeredQuestions.value.length > 0;
  if (!quizLocked.value) {
    quizAnswers.value = {
      ...readSavedQuiz(
        validSavedLastState.value,
        questions.value,
        initialProgress.value?.attempts ?? 0,
      ),
      ...quizAnswers.value,
    };
  }
  // 배너를 누르기 전에 만진 실험 상태는 버리고 저장된 상태로 연다.
  discardPendingSave();
  goToStep(answeredQuestions.value.length > 0 ? 3 : 2);
  useResumedState.value = true;
  savedStateDiscarded.value = false;
  resumePromptDismissed.value = true;
  reentryState.value = null;
  reentryLabState.value = null;
  const restored = experiment.value
    ? restoreSimulator(experiment.value.type_key, startState.value)
    : null;
  latestSimulatorState.value = restored?.state ?? null;
  simulatorMetrics.value = restored?.metrics ?? null;
  simulatorResetCounter.value += 1;
  if (pickedBefore) scheduleAnswerSave();
}

function handleResumeRestart(): void {
  useResumedState.value = false;
  savedStateDiscarded.value = true;
  resumePromptDismissed.value = true;
  discardPendingSave();
  reentryState.value = null;
  reentryLabState.value = null;
  latestSimulatorState.value = null;
  simulatorResetCounter.value += 1;
  if (answeredQuestions.value.length > 0) scheduleAnswerSave();
}

function captureOperateStateOnLeave(): void {
  reentryLabState.value = simulatorHostRef.value?.getLabState() ?? null;
  const currentState = simulatorHostRef.value?.getSimulatorState() ?? latestSimulatorState.value;
  if (currentState) {
    latestSimulatorState.value = currentState;
    reentryState.value = currentState;
  }
  flushPendingStateSave();
}

function goToStep(step: ExperimentStep): void {
  if (currentStep.value === 2 && step !== 2) {
    captureOperateStateOnLeave();
  } else if (currentStep.value === 3 && step !== 3) {
    // 고른 답을 채점하러 가기 전에 저장해 둔다. 제출이 실패하고 화면을 닫아도 답이 남는다.
    flushPendingStateSave();
  }
  currentStep.value = step;
  stateTickVersion.value += 1;
  if (step > maxReachedStep.value) {
    maxReachedStep.value = step;
  }
  if (step !== 3) {
    currentQuestionId.value = null;
  }
}

/** 아래쪽 버튼을 눌러 넘어가도 다음 단계는 처음부터 보인다. 좁은 화면에서는 페이지가 통째로 내려가 있다. */
const panelRef = ref<HTMLElement | null>(null);
watch(currentStep, async () => {
  await nextTick();
  panelRef.value?.firstElementChild?.scrollIntoView?.({ block: "start" });
});

function handleStepSelect(step: ExperimentStep): void {
  if (step <= maxReachedStep.value) goToStep(step);
}

function handleAnswerUpdate(questionId: number, value: SavedQuizAnswer): void {
  if (quizLocked.value) return;
  quizAnswers.value = {
    ...quizAnswers.value,
    [questionId]: value,
  };
  scheduleAnswerSave();
}

function handleVisibilityChange(): void {
  if (document.visibilityState === "hidden") {
    flushPendingStateSave();
  }
}

/** 왼쪽 장면의 실험대에 붙는 이름표. 설명 단계에서만 다음 단계로 이어진다. */
const introRef = ref<InstanceType<typeof ExperimentIntroStep> | null>(null);
const sceneStartLabel = computed(() => (currentStep.value === 1 ? "실험 시작하기 →" : null));

// --- 실험을 끝낼 때마다 채워지는 연구실 ---
/** 장면에 이미 보여 준 단계. 실험 단계에 다녀와도 그 뒤에 들어온 물건만 새로 보여 준다. */
const shownRoomStage = ref(0);
/** 이 연구동의 실험 수와, 지금 실험 말고 끝낸 수. 알 수 없으면 null이다. */
const labProgress = ref<{ total: number; completedOthers: number } | null>(null);
// 연구동(S12)과 같은 방이므로 같은 기준으로 센다. 하는 도중에는 그대로 있다가 완료가 저장되면 물건이 들어온다.
const roomStage = computed(() => {
  // 진행 기록을 못 불러오면 연구동처럼 완성된 방을 보여 준다.
  if (!labProgress.value) return ROOM_STAGE_COUNT;
  const { completedOthers, total } = labProgress.value;
  const done = [initialProgress.value?.status, currentProgressStatus.value].includes("completed");
  return roomStageFor((completedOthers + (done ? 1 : 0)) / total);
});

async function loadLabProgress(
  detail: ExperimentDetail,
): Promise<{ total: number; completedOthers: number } | null> {
  try {
    const [building, progress] = await Promise.all([
      getBuilding(detail.building_slug),
      authStore.isAuthenticated ? getMyProgress(detail.building_slug) : [],
    ]);
    const completed = new Set(
      progress
        .filter(({ status }) => status === "completed")
        .map(({ experiment_slug }) => experiment_slug),
    );
    const others = building.experiments.filter(({ slug }) => slug !== detail.slug);
    return {
      total: others.length + 1,
      completedOthers: others.filter(({ slug }) => completed.has(slug)).length,
    };
  } catch {
    return null;
  }
}

// --- 전체 화면 학습 ---
/** 손잡이를 눌러 오른쪽 칸을 화면 끝까지 늘렸는지. 실험 단계는 원래 화면을 다 쓴다. */
const panelWide = ref(false);
const isPanelWide = computed(() => isDesktop.value && panelWide.value && !operating.value);

function openAssistantFromScene(): void {
  assistantDrawerOpen.value = true;
}

async function openAssistantSheet(): Promise<void> {
  assistantSheetOpen.value = true;
  await nextTick();
  mobileSheetRef.value?.focus();
}

function closeAssistantDrawer(): void {
  assistantDrawerOpen.value = false;
  desktopAssistantBtnRef.value?.focus();
}

async function closeAssistantSheet(): Promise<void> {
  if (!assistantSheetOpen.value) return;
  assistantSheetOpen.value = false;
  await nextTick();
  mobileAssistantBtnRef.value?.focus();
}

function handleSheetKeydown(event: KeyboardEvent): void {
  if (!assistantSheetOpen.value) return;
  if (event.key !== "Escape" || event.isComposing || event.defaultPrevented) return;
  event.preventDefault();
  void closeAssistantSheet();
}

function handleDesktopQueryChange(event: MediaQueryListEvent): void {
  isDesktop.value = event.matches;
  if (event.matches) {
    assistantSheetOpen.value = false;
  }
}

let removeRouteLeaveHook: (() => void) | null = null;

onMounted(() => {
  document.addEventListener("visibilitychange", handleVisibilityChange);
  window.addEventListener("keydown", handleSheetKeydown);
  removeRouteLeaveHook = router.beforeEach(() => {
    flushPendingStateSave();
  });
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    desktopMediaQuery = window.matchMedia(DESKTOP_BREAKPOINT_QUERY);
    isDesktop.value = desktopMediaQuery.matches;
    desktopMediaQuery.addEventListener?.("change", handleDesktopQueryChange);
  }
});

onBeforeUnmount(() => {
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  window.removeEventListener("keydown", handleSheetKeydown);
  desktopMediaQuery?.removeEventListener?.("change", handleDesktopQueryChange);
  if (removeRouteLeaveHook) {
    removeRouteLeaveHook();
    removeRouteLeaveHook = null;
  }
  flushPendingStateSave();
});

async function loadExperiment(): Promise<void> {
  const mySeq = ++loadSeq;
  const targetSlug = slug.value;

  discardPendingSave();

  loading.value = true;
  loadError.value = null;
  notFound.value = false;
  experiment.value = null;
  questions.value = [];
  initialProgress.value = null;
  currentProgressStatus.value = null;
  assignment.value = null;
  assignmentBannerMode.value = "none";
  useResumedState.value = false;
  resumePromptDismissed.value = false;
  savedStateDiscarded.value = false;
  quizAnswers.value = {};
  hintStates.value = {};
  attemptStates.value = {};
  completedSaved.value = false;
  currentQuestionId.value = null;
  simulatorMetrics.value = null;
  latestSimulatorState.value = null;
  reentryState.value = null;
  reentryLabState.value = null;
  showAnonAskNotice.value = false;
  saveError.value = null;
  lastFailedSavePayload.value = null;
  currentStep.value = 1;
  maxReachedStep.value = 1;
  labProgress.value = null;

  try {
    const detail = await getExperimentDetail(targetSlug);
    if (mySeq !== loadSeq) return;
    experiment.value = detail;

    const loadQuestionsPromise = getExperimentQuestions(targetSlug)
      .then((raw) => normalizeQuestionList(raw))
      .catch(() => [] as ExperimentQuestion[]);

    const loadProgressPromise = authStore.isAuthenticated
      ? getExperimentProgress(targetSlug).catch(() => null)
      : Promise.resolve(null);

    let pendingAssignmentBanner: "none" | "unauthenticated" | "error" = "none";
    let loadAssignmentPromise: Promise<{
      status: "ok" | "error" | "skip";
      data: AdvisorAssignmentDetail | null;
    }> = Promise.resolve({ status: "skip", data: null });

    if (hasAssignmentQuery.value) {
      if (!authStore.isAuthenticated) {
        pendingAssignmentBanner = "unauthenticated";
      } else if (assignmentIdParam.value === null) {
        pendingAssignmentBanner = "error";
      } else {
        loadAssignmentPromise = getAdvisorAssignment(assignmentIdParam.value)
          .then((res) => ({ status: "ok" as const, data: res }))
          .catch(() => ({ status: "error" as const, data: null }));
      }
    }

    const [baseQuestions, loadedProgress, assignmentOutcome, loadedLab] = await Promise.all([
      loadQuestionsPromise,
      loadProgressPromise,
      loadAssignmentPromise,
      loadLabProgress(detail),
    ]);
    if (mySeq !== loadSeq) return;

    initialProgress.value = loadedProgress;
    currentProgressStatus.value = loadedProgress?.status ?? null;

    if (assignmentOutcome.status === "ok" && assignmentOutcome.data) {
      if (assignmentOutcome.data.experiment_slug !== detail.slug) {
        assignmentBannerMode.value = "mismatch";
        assignment.value = null;
      } else {
        assignmentBannerMode.value = "loaded";
        assignment.value = assignmentOutcome.data;
      }
    } else if (assignmentOutcome.status === "error") {
      assignmentBannerMode.value = "error";
      assignment.value = null;
    } else {
      assignmentBannerMode.value = pendingAssignmentBanner;
      assignment.value = null;
    }

    questions.value = assignment.value
      ? normalizeQuestionList(assignment.value.questions.slice(0, 5))
      : baseQuestions;

    labProgress.value = loadedLab;
    // 연구동에서 보던 방 그대로 시작하고, 그 뒤에 들어온 물건만 새로 보여 준다.
    shownRoomStage.value = roomStage.value;

    // 라운지 글에서 설정을 들고 왔으면 설명을 건너뛰고 그 설정으로 연다.
    const shared = assignment.value ? null : readSharedSetup(detail.type_key);
    if (shared) {
      reentryState.value = shared as unknown as SimulatorState;
      goToStep(2);
    }

    if (authStore.isAuthenticated) {
      void sendProgressSave({ status: "in_progress" });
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
  [slug, () => route.query.assignment],
  () => {
    void loadExperiment();
  },
  { immediate: true },
);

/** 시뮬레이터가 장면 자리를 차지하는 단계. 단계 카드 실험은 글이라서 장면을 그대로 둔다. */
const operating = computed(
  () =>
    currentStep.value === 2 &&
    experiment.value !== null &&
    (experiment.value.type_key !== "panel" || panelLabFor(experiment.value.slug) !== null),
);

const leaveMessage = computed(() => {
  if (!authStore.isAuthenticated) return "로그인하지 않아서 지금까지 한 내용은 저장되지 않아요.";
  if (saveError.value) return "아직 저장하지 못한 내용이 있어요. 지금 나가면 사라질 수 있어요.";
  return "진행 상황은 저장돼 있어서 나중에 이어서 할 수 있어요.";
});

defineExpose({
  scheduleStateSave,
  startState,
  currentProgressStatus,
  assistantSimulatorState,
});
</script>

<template>
  <div class="page-shell page-shell--fill" :style="rootStyle" data-testid="view-s13">
    <PageBar
      v-if="experiment && !loading && !notFound && !loadError"
      :title="`${experiment.building_name} · ${experiment.title}`"
      accent="var(--exp-accent)"
      :back-to="`/labs/${experiment.building_slug}`"
      back-label="연구실로"
      back-testid="back-to-lab"
      :home-message="leaveMessage"
      wide-actions
      data-testid="s13-header"
    >
      <p
        v-if="!authStore.isAuthenticated"
        class="anon-note small text-ink-muted mb-0"
        role="status"
        data-testid="anon-notice"
      >
        로그인하지 않으면 진행이 저장되지 않아요.
        <RouterLink :to="loginLink" class="notice-link" data-testid="anon-login-link">
          로그인
        </RouterLink>
      </p>
      <ExperimentStepBar
        :current-step="currentStep"
        :max-reached-step="maxReachedStep"
        @select="handleStepSelect"
      />
      <button
        v-if="isDesktop"
        ref="desktopAssistantBtnRef"
        type="button"
        class="btn btn-outline-light btn-sm"
        :aria-expanded="assistantDrawerOpen"
        aria-controls="s13-assistant"
        data-testid="desktop-assistant-toggle"
        @click="assistantDrawerOpen = !assistantDrawerOpen"
      >
        {{ assistantDrawerOpen ? "조교 닫기" : "조교에게 묻기" }}
      </button>
    </PageBar>
    <PageBar v-else title="실험" title-as="p" />

    <div v-if="!experiment || loading || notFound || loadError" class="page-body">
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
              캠퍼스로 돌아가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s13-error">
        <ErrorState :error="loadError" title="실험을 불러오지 못했어요" @retry="loadExperiment" />
      </Panel>
    </div>

    <template v-else>
      <div
        class="experiment-stage"
        :class="{
          'experiment-stage--operate': operating,
          'experiment-stage--intro': currentStep === 1,
          'experiment-stage--wide': isPanelWide,
        }"
      >
        <ExperimentScene
          v-if="isDesktop ? !operating : currentStep === 1"
          v-model:shown-stage="shownRoomStage"
          :room-stage="roomStage"
          :covered="isPanelWide"
          :inert="isPanelWide || undefined"
          :experiment="experiment"
          :live="isDesktop"
          :start-label="sceneStartLabel"
          @start="goToStep(2)"
          @ask="openAssistantFromScene"
          @concept="introRef?.showConcept($event)"
        />

        <button
          v-if="isDesktop && !operating"
          type="button"
          class="panel-handle"
          :aria-expanded="isPanelWide"
          aria-controls="s13-panel"
          :aria-label="isPanelWide ? '원래 크기로 줄이기' : '전체 화면으로 학습하기'"
          :title="isPanelWide ? '원래 크기로 줄이기' : '전체 화면으로 학습하기'"
          data-testid="panel-handle"
          @click="panelWide = !panelWide"
        >
          <span class="panel-handle__grip" aria-hidden="true"></span>
          <span class="panel-handle__arrow" aria-hidden="true"></span>
        </button>

        <div
          id="s13-panel"
          ref="panelRef"
          class="experiment-panel"
          :class="{ 'experiment-panel--steps': !operating }"
        >
          <div
            v-if="saveError"
            role="status"
            class="save-error-bar d-flex align-items-center justify-content-between gap-2 px-3 py-2 mb-3 small"
            data-testid="progress-save-error"
          >
            <span class="text-ink-muted">저장 실패 — 네트워크 상태를 확인해 주세요.</span>
            <button
              type="button"
              class="btn btn-outline-light btn-sm"
              data-testid="progress-save-retry"
              @click="retryProgressSave"
            >
              다시 시도
            </button>
          </div>

          <AssignmentBanner
            v-if="assignmentBannerMode !== 'none'"
            :mode="assignmentBannerMode"
            :assignment="assignment"
            :login-link="loginLink"
          />

          <ResumeBanner
            v-if="showResumeBanner"
            @resume="handleResumeContinue"
            @restart="handleResumeRestart"
          />

          <div
            v-if="showAnonAskNotice && !authStore.isAuthenticated"
            role="status"
            class="save-error-bar d-flex flex-wrap align-items-center justify-content-between gap-2 px-3 py-2 mb-3 small"
            data-testid="ask-login-notice"
          >
            <span class="text-ink"
              >로그인하면 라운지에 이 실험 상태를 첨부해 질문할 수 있어요.</span
            >
            <RouterLink :to="loginLink" class="btn btn-outline-light btn-sm">로그인</RouterLink>
          </div>

          <ExperimentIntroStep
            v-if="currentStep === 1"
            ref="introRef"
            :experiment="experiment"
            :wide="isPanelWide"
            @next="goToStep(2)"
          />

          <section v-else-if="currentStep === 2" class="step-operate" data-testid="step-operate">
            <SimulatorHost
              :key="simulatorResetCounter"
              ref="simulatorHostRef"
              :type-key="experiment.type_key"
              :slug="experiment.slug"
              :config="startState.config"
              :initial-tick="startState.initialTick"
              :initial-panel-step="startState.initialPanelStep"
              :initial-lab-state="reentryLabState"
              :cards-open="assignment !== null"
              @state-change="scheduleStateSave"
              @activity="handleSimulatorActivity"
              @metrics-change="simulatorMetrics = $event"
            />

            <div class="step-operate__footer">
              <button
                type="button"
                class="btn btn-outline-light"
                data-testid="ask-lounge-btn"
                @click="handleAskAboutExperiment"
              >
                이 실험 질문하기
              </button>
              <button
                type="button"
                class="btn accent-btn"
                data-testid="operate-next-btn"
                @click="goToStep(questions.length > 0 ? 3 : 4)"
              >
                {{ questions.length > 0 ? "③ 문제 풀기 →" : "④ 결과 확인하기 →" }}
              </button>
            </div>
          </section>

          <ExperimentQuizStep
            v-else-if="currentStep === 3"
            :questions="questions"
            :answers="quizAnswers"
            :hint-states="hintStates"
            :locked="quizLocked"
            :attempt-states="attemptStates"
            @update:answer="handleAnswerUpdate"
            @update:current-question-id="currentQuestionId = $event"
            @request-hint="requestQuestionHint"
            @next="goToStep(4)"
          />

          <ExperimentResultStep
            v-else
            :experiment-slug="experiment.slug"
            :questions="questions"
            :answers="quizAnswers"
            :attempt-states="attemptStates"
            :metrics="simulatorMetrics"
            :misconceptions="experiment.misconceptions"
            :assignment-id="assignment?.id ?? null"
            @submit-pending="submitPendingAttempts"
            @retry="submitOneAttempt"
          >
            <template #actions>
              <button
                type="button"
                class="btn btn-outline-light"
                data-testid="ask-lounge-btn"
                @click="handleAskAboutExperiment"
              >
                이 실험 질문하기
              </button>
            </template>
          </ExperimentResultStep>
        </div>

        <div
          v-if="isDesktop"
          v-show="assistantDrawerOpen"
          id="s13-assistant"
          class="assistant-drawer"
          data-testid="desktop-assistant-slot"
        >
          <AssistantPanel
            :experiment-slug="experiment.slug"
            :experiment-title="experiment.title"
            :simulator-state="assistantSimulatorState"
            :current-question-id="currentQuestionId"
            closable
            @close="closeAssistantDrawer"
          />
        </div>
      </div>

      <div v-if="!isDesktop" class="mobile-assistant-bar">
        <button
          ref="mobileAssistantBtnRef"
          type="button"
          class="btn accent-btn w-100"
          data-testid="mobile-assistant-open"
          @click="openAssistantSheet"
        >
          조교에게 묻기
        </button>
      </div>

      <div
        v-if="!isDesktop && assistantSheetOpen"
        ref="mobileSheetRef"
        tabindex="-1"
        class="assistant-sheet-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label="조교 패널 시트"
        data-testid="mobile-assistant-sheet"
      >
        <div class="assistant-sheet-content p-3 d-flex flex-column gap-2">
          <div class="d-flex justify-content-end">
            <button
              type="button"
              class="btn btn-outline-light btn-sm"
              data-testid="mobile-assistant-close"
              @click="closeAssistantSheet"
            >
              닫기
            </button>
          </div>
          <AssistantPanel
            :experiment-slug="experiment.slug"
            :experiment-title="experiment.title"
            :simulator-state="assistantSimulatorState"
            :current-question-id="currentQuestionId"
          />
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.experiment-stage {
  --sim-side-width: 26rem;
  --panel-width: clamp(27rem, 36vw, 46rem);

  position: relative;
  display: flex;
  flex: 1 0 auto;
  flex-direction: column;
  min-width: 0;
}

.experiment-panel {
  display: flex;
  flex: 1 0 auto;
  flex-direction: column;
  min-width: 0;
  padding: 1.25rem 1rem;
  background-color: var(--color-card);
}

/* 단계를 넘기면 이 자리로 올라온다. 고정된 머리글이나 칸의 가장자리에 붙지 않게 띄운다. */
.experiment-panel > :first-child {
  scroll-margin-top: 1.25rem;
}

@media (min-width: 768px) and (max-width: 991.98px) {
  .experiment-panel > :first-child {
    scroll-margin-top: 7rem;
  }
}

.anon-note {
  margin-right: 0.5rem;
}

.step-operate {
  display: flex;
  flex-direction: column;
}

.step-operate__footer {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
  justify-content: space-between;
  padding-top: 1.25rem;
}

@media (min-width: 992px) {
  /* 캠퍼스 지도처럼 장면이 화면을 채우고 글은 오른쪽 칸에서 읽는다. */
  .experiment-stage {
    display: grid;
    flex: 1 1 0;
    grid-template-rows: minmax(0, 1fr);
    grid-template-columns: minmax(0, 1fr) var(--panel-width);
    min-height: 0;
  }

  /* 설명은 짧게 나눠 보여 주므로 장면을 더 넓게 쓴다. */
  .experiment-stage--intro {
    --panel-width: clamp(25rem, 31vw, 36rem);
  }

  .experiment-stage--operate {
    grid-template-columns: minmax(0, 1fr);
  }

  /*
   * 글 칸은 장면 위로 겹쳐 늘어난다. 장면의 크기는 그대로라 늘어나는 동안 3D를 다시 맞추지 않는다.
   */
  .experiment-stage > :first-child {
    grid-area: 1 / 1;
  }

  .experiment-panel--steps {
    z-index: 12;
    grid-area: 1 / 1 / 2 / -1;
    justify-self: end;
    width: var(--panel-width);
    padding: 1.5rem 2rem;
    overflow-y: auto;
    scroll-padding-top: 0.25rem;
    border-left: 1px solid var(--color-line);
    transition: width 320ms ease;
  }

  .experiment-stage--wide .experiment-panel--steps {
    width: 100%;
    border-left: 0;
  }

  /* 글이 한 줄에 너무 길어지지 않게 가운데로 모은다. */
  .experiment-stage--wide .experiment-panel--steps > * {
    width: 100%;
    max-width: 64rem;
    margin-inline: auto;
  }

  .panel-handle {
    position: absolute;
    top: 50%;
    right: var(--panel-width);
    z-index: 13;
    display: flex;
    gap: 0.25rem;
    align-items: center;
    justify-content: center;
    width: 2.25rem;
    height: 6rem;
    padding: 0;
    color: var(--color-ink-strong);
    background-color: var(--color-card);
    border: 1px solid var(--color-line);
    border-right: 0;
    border-radius: 1rem 0 0 1rem;
    transform: translateY(-50%);
    transition:
      right 320ms ease,
      background-color 120ms ease;
  }

  .panel-handle:hover {
    background-color: color-mix(in srgb, var(--exp-accent) 25%, var(--color-card));
  }

  .panel-handle__grip {
    width: 0.25rem;
    height: 2.25rem;
    background-color: var(--exp-accent);
    border-radius: 999px;
  }

  .panel-handle__arrow {
    width: 0.55rem;
    height: 0.55rem;
    border: solid currentcolor;
    border-width: 0 0 2px 2px;
    transform: translateX(0.1rem) rotate(45deg);
  }

  /* 다 늘어나면 왼쪽 끝에 붙어, 다시 누르면 오른쪽으로 돌아간다. */
  .experiment-stage--wide .panel-handle {
    right: calc(100% - 2.25rem);
    border-right: 1px solid var(--color-line);
    border-left: 0;
    border-radius: 0 1rem 1rem 0;
  }

  .experiment-stage--wide .panel-handle__arrow {
    order: -1;
    transform: translateX(-0.1rem) rotate(-135deg);
  }

  @media (prefers-reduced-motion: reduce) {
    .experiment-panel--steps,
    .panel-handle {
      transition: none;
    }
  }

  .experiment-stage--operate .experiment-panel {
    min-height: 0;
    padding: 0;
    background: none;
  }

  .experiment-stage--operate .step-operate {
    flex: 1 1 0;
    min-height: 0;
  }

  .experiment-stage--operate .step-operate > :first-child {
    flex: 1 1 0;
    min-height: 0;
  }

  .experiment-stage--operate .step-operate__footer {
    padding: 0.625rem 1.5rem;
    background-color: var(--color-card);
    border-top: 1px solid var(--color-line);
  }

  .experiment-panel--steps .step-operate {
    flex: 1 0 auto;
    justify-content: space-between;
  }

  .assistant-drawer {
    position: absolute;
    top: 1rem;
    right: calc(var(--panel-width) + 1rem);
    z-index: 14;
    width: 24rem;
    max-width: calc(100% - 2rem);
  }

  .experiment-stage--wide .assistant-drawer {
    right: 1rem;
  }

  /* 실험 단계에서는 간트 차트·결과 표를 가리지 않게 오른쪽 설정 칸 위에 놓는다. */
  .experiment-stage--operate .assistant-drawer {
    right: 1rem;
  }
}

.save-error-bar {
  background-color: var(--color-card);
  border-radius: 1rem;
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-on-accent);
  font-weight: 700;
}

.mobile-assistant-bar {
  padding: 0 1rem 1.25rem;
  background-color: var(--color-card);
}

.assistant-sheet-backdrop {
  position: fixed;
  inset: 0;
  z-index: 50;
  background-color: color-mix(in srgb, var(--color-base) 72%, transparent);
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
}

.assistant-sheet-content {
  background-color: var(--color-device);
  border-radius: 1.5rem 1.5rem 0 0;
  max-height: 75vh;
  overflow-y: auto;
}
</style>
