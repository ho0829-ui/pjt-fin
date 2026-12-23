<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { getBuilding, type BuildingDetail, type BuildingExperimentItem } from "@/api/buildings";
import { normalizeApiError, type ApiError } from "@/api/errors";
import { getMyProgress, type MyProgressItem } from "@/api/experiments";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";
import { useDemoStore } from "@/stores/demo";
import { useThemeStore } from "@/stores/theme";
import { buildingColorVar } from "@/styles/tokens";
import { hasLabModel } from "@/three/assets";
import {
  createFpsMonitor,
  detectDeviceQuality,
  qualityLabel,
  type FpsMonitor,
  type QualityReason,
} from "@/three/quality";
import { ROOM_STAGES, roomStageFor } from "@/three/roomStageData";
import type { ActiveQualityTier, LabBenchInput, LabSceneOptions } from "@/three/types";

import LabExperimentInfoCard from "./LabExperimentInfoCard.vue";
import LabExperimentList2D from "./LabExperimentList2D.vue";
import LabExperimentSummary from "./LabExperimentSummary.vue";
import LabSceneCanvas from "./LabSceneCanvas.vue";
import {
  buildingAccentSlug,
  isMobileViewport,
  normalizeProgressStatus,
  readSavedViewMode,
  saveViewMode,
  type LabViewMode,
} from "./labHelpers";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();
const demo = useDemoStore();
const themeStore = useThemeStore();

const loading = ref(true);
const loadError = ref<ApiError | null>(null);
const notFound = ref(false);
const building = ref<BuildingDetail | null>(null);
const progressBySlug = ref<Record<string, MyProgressItem>>({});
const progressAvailable = ref(false);

const userPrefMode = ref<LabViewMode | null>(readSavedViewMode());
const viewMode = ref<LabViewMode>(userPrefMode.value ?? (isMobileViewport() ? "2d" : "3d"));
const activeQuality = ref<ActiveQualityTier>("high");
const qualityResolved = ref(false);
const contextLostMessage = ref<string | null>(null);
const suggest2DVisible = ref(false);

const selectedSlug = ref<string | null>(null);
const sideListOpen = ref(true);

let loadSeq = 0;
let qualitySeq = 0;
let fpsMonitor: FpsMonitor | null = null;

const slug = computed(() => String(route.params.slug ?? ""));
const accentSlug = computed(() => buildingAccentSlug(building.value?.slug));
/** 3D 연구실이 화면을 채우는 배치인지 */
const showing3D = computed(
  () => Boolean(building.value) && viewMode.value === "3d" && experiments.value.length > 0,
);
const leaveMessage = computed(() =>
  authStore.isAuthenticated
    ? "연구동에서 나가 캠퍼스 지도로 가요. 실험 진행 상황은 저장돼 있어요."
    : "연구동에서 나가 캠퍼스 지도로 가요.",
);
const rootStyle = computed(() => ({
  "--lab-accent": accentSlug.value ? buildingColorVar(accentSlug.value) : "var(--color-ink-muted)",
}));

const experiments = computed<BuildingExperimentItem[]>(() => building.value?.experiments ?? []);

// 아직 실험이 없는 연구동도 방 모델이 있으면 3D로 둘러볼 수 있다.
const canShow3D = computed(
  () => experiments.value.length > 0 || hasLabModel(building.value?.theme),
);

const labBenches = computed<LabBenchInput[]>(() =>
  experiments.value.map((exp) => ({
    slug: exp.slug,
    title: exp.title,
    type_key: exp.type_key,
    is_flagship: Boolean(exp.is_flagship),
    status: showProgress.value
      ? normalizeProgressStatus(progressBySlug.value[exp.slug]?.status)
      : "not_started",
  })),
);

const selectedExperiment = computed<BuildingExperimentItem | null>(() => {
  if (!selectedSlug.value) return null;
  return experiments.value.find((item) => item.slug === selectedSlug.value) ?? null;
});

const completedCount = computed(() => {
  let count = 0;
  for (const exp of experiments.value) {
    if (progressBySlug.value[exp.slug]?.status === "completed") {
      count += 1;
    }
  }
  return count;
});

const showProgress = computed(() => authStore.isAuthenticated && progressAvailable.value);
const loginLink = computed(() => ({ path: "/login", query: { redirect: route.fullPath } }));

/**
 * 완료한 실험 수만큼 방에 물건이 들어온다. 비로그인은 기록이 없으므로 빈 방에서 시작한다.
 * 진행 기록을 불러오지 못했을 때는 한 일이 사라진 것처럼 보이지 않게 완성된 방을 보여 준다.
 */
const roomStages = computed<LabSceneOptions["roomStages"]>(() => {
  const theme = building.value?.theme;
  if (!hasLabModel(theme) || experiments.value.length === 0) return undefined;
  if (authStore.isAuthenticated && !progressAvailable.value) return undefined;
  if (demo.roomStage !== null) return { stages: ROOM_STAGES[theme], stage: 0 };
  return {
    stages: ROOM_STAGES[theme],
    stage: roomStageFor(completedCount.value / experiments.value.length),
  };
});

function fallback2DMessage(reason: QualityReason | undefined): string {
  if (reason === "webgl-unsupported") {
    return "이 브라우저는 3D(WebGL)를 지원하지 않아 2D 목록으로 보여 드려요.";
  }
  if (reason === "detect-failed") {
    return "기기 성능을 확인하지 못해 2D 목록으로 보여 드려요. 3D로 보기를 누르면 3D로 열어요.";
  }
  return "기기 성능이 3D에 충분하지 않아 2D 목록으로 보여 드려요.";
}

async function resolveQualityFor3D(): Promise<void> {
  const mySeq = ++qualitySeq;
  qualityResolved.value = false;
  suggest2DVisible.value = false;
  fpsMonitor = null;

  const mobile = isMobileViewport();
  const detected = await detectDeviceQuality({
    isMobile: mobile,
    userPref: userPrefMode.value,
  });
  if (mySeq !== qualitySeq) return;

  if (detected.quality === "2d") {
    contextLostMessage.value = fallback2DMessage(detected.reason);
    viewMode.value = "2d";
    return;
  }

  activeQuality.value = detected.quality;
  fpsMonitor = createFpsMonitor({
    isMobile: mobile,
    initialQuality: detected.quality,
    onDowngrade: (next) => {
      activeQuality.value = next;
    },
    onSuggest2D: () => {
      suggest2DVisible.value = true;
    },
  });
  qualityResolved.value = true;
}

function toggleViewMode(): void {
  const next: LabViewMode = viewMode.value === "3d" ? "2d" : "3d";
  userPrefMode.value = next;
  viewMode.value = next;
  suggest2DVisible.value = false;
  if (next === "3d") {
    contextLostMessage.value = null;
  } else {
    qualitySeq += 1;
    qualityResolved.value = false;
    fpsMonitor = null;
  }
  saveViewMode(next);
}

function switchTo2DFromToast(): void {
  suggest2DVisible.value = false;
  userPrefMode.value = "2d";
  viewMode.value = "2d";
  qualitySeq += 1;
  qualityResolved.value = false;
  fpsMonitor = null;
  saveViewMode("2d");
}

function handleSceneFrame(nowMs: number): void {
  fpsMonitor?.recordFrame(nowMs);
}

function handleVisibilityChange(): void {
  if (typeof document !== "undefined" && document.hidden) {
    fpsMonitor?.reset();
  }
}

function handleContextLost(): void {
  qualitySeq += 1;
  qualityResolved.value = false;
  fpsMonitor = null;
  suggest2DVisible.value = false;
  contextLostMessage.value = "3D 그래픽 연결이 끊겨 2D 목록으로 전환했어요.";
  viewMode.value = "2d";
}

function handleSceneInitError(): void {
  qualitySeq += 1;
  qualityResolved.value = false;
  fpsMonitor = null;
  suggest2DVisible.value = false;
  contextLostMessage.value = "이 기기에서 3D 연구실을 열지 못해 2D 목록으로 보여 드려요.";
  viewMode.value = "2d";
}

function selectExperiment(expSlug: string): void {
  selectedSlug.value = expSlug;
}

function sideCtaLabel(expSlug: string): string {
  return showProgress.value && progressBySlug.value[expSlug]?.status === "in_progress"
    ? "이어서 하기"
    : "실험 시작";
}

function clearSelection(): void {
  selectedSlug.value = null;
}

async function loadLab(): Promise<void> {
  const mySeq = ++loadSeq;
  const targetSlug = slug.value;

  loading.value = true;
  loadError.value = null;
  notFound.value = false;
  building.value = null;
  progressBySlug.value = {};
  progressAvailable.value = false;
  selectedSlug.value = null;

  await authStore.ready;
  if (mySeq !== loadSeq) return;

  try {
    const detail = await getBuilding(targetSlug);
    if (mySeq !== loadSeq) return;

    if (detail.kind !== "lab") {
      await router.replace("/campus");
      return;
    }

    if (detail.status !== "open") {
      await router.replace(`/campus/sites/${encodeURIComponent(detail.slug)}`);
      return;
    }

    building.value = detail;
    document.title = `${detail.name} · 연구실`;

    if (authStore.isAuthenticated) {
      try {
        const items = await getMyProgress(detail.slug);
        if (mySeq !== loadSeq) return;
        const map: Record<string, MyProgressItem> = {};
        for (const item of items) {
          map[item.experiment_slug] = item;
        }
        progressBySlug.value = map;
        progressAvailable.value = true;
      } catch {
        // 진행 API 실패 시 진행 표시만 끄고 화면은 정상 표시한다.
        if (mySeq !== loadSeq) return;
        progressBySlug.value = {};
        progressAvailable.value = false;
      }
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
  [slug, () => authStore.initialized, () => authStore.isAuthenticated],
  ([, ready]) => {
    if (!ready) return;
    void loadLab();
  },
  { immediate: true },
);

watch(
  [() => viewMode.value, () => building.value?.slug, canShow3D],
  ([mode, currentSlug, can3D]) => {
    if (mode === "3d" && currentSlug && can3D) {
      void resolveQualityFor3D();
    } else {
      qualitySeq += 1;
      qualityResolved.value = false;
      fpsMonitor = null;
    }
  },
  { immediate: true },
);

onMounted(() => {
  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", handleVisibilityChange);
  }
});

onBeforeUnmount(() => {
  loadSeq += 1;
  qualitySeq += 1;
  fpsMonitor = null;
  if (typeof document !== "undefined") {
    document.removeEventListener("visibilitychange", handleVisibilityChange);
  }
});
</script>

<template>
  <div
    class="page-shell"
    :class="{ 'lab-page--3d page-shell--fill': showing3D }"
    :style="rootStyle"
    data-testid="view-s12"
  >
    <PageBar
      v-if="building && !loading && !notFound && !loadError"
      :title="building.name"
      title-testid="s12-building-name"
      accent="var(--lab-accent)"
      :home-message="leaveMessage"
      data-testid="s12-header"
    >
      <div
        v-if="showProgress && experiments.length > 0"
        class="progress-pill px-3 py-2 d-inline-flex align-items-center gap-2"
        data-testid="lab-progress-summary"
      >
        <span class="small text-ink-muted">완료</span>
        <strong class="font-mono text-ink-strong">
          {{ completedCount }} / {{ experiments.length }}
        </strong>
      </div>

      <span
        v-if="viewMode === '3d' && qualityResolved && canShow3D"
        class="progress-pill px-3 py-2 small text-ink-muted d-inline-flex align-items-center gap-1"
        data-testid="lab-quality-badge"
      >
        <span>품질</span>
        <strong class="text-ink-strong">{{ qualityLabel(activeQuality) }}</strong>
      </span>

      <button
        v-if="canShow3D"
        type="button"
        class="btn btn-outline-light btn-sm touch-btn"
        data-testid="lab-mode-toggle"
        @click="toggleViewMode"
      >
        {{ viewMode === "3d" ? "2D 목록으로 보기" : "3D로 보기" }}
      </button>
    </PageBar>
    <PageBar v-else title="연구동" title-as="p" />

    <div class="page-body d-flex flex-column gap-3">
      <Panel v-if="loading" data-testid="s12-loading">
        <LoadingState label="연구실을 준비하는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s12-not-found">
        <EmptyState
          title="없는 연구동이에요"
          description="요청한 연구동을 찾을 수 없어요. 캠퍼스 지도에서 열린 연구동을 선택해 주세요."
        >
          <template #action>
            <RouterLink
              to="/campus"
              class="btn btn-outline-light btn-sm touch-btn"
              data-testid="s12-back-campus"
            >
              캠퍼스 지도로
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s12-error">
        <ErrorState :error="loadError" title="연구동 정보를 불러오지 못했어요" @retry="loadLab" />
      </Panel>

      <template v-else-if="building">
        <div
          v-if="contextLostMessage"
          class="lab-notice-bar px-3 py-2 small text-ink-strong d-flex align-items-center justify-content-between gap-2"
          role="status"
          data-testid="lab-context-lost-notice"
        >
          <span>{{ contextLostMessage }}</span>
        </div>

        <div
          v-if="suggest2DVisible && viewMode === '3d'"
          class="lab-notice-bar px-3 py-2 small text-ink-strong d-flex flex-wrap align-items-center justify-content-between gap-2"
          role="status"
          data-testid="lab-suggest-2d-toast"
        >
          <span>화면이 다소 느리게 동작하고 있어요. 2D 목록으로 전환할까요?</span>
          <div class="d-flex align-items-center gap-2">
            <button
              type="button"
              class="btn btn-outline-light btn-sm touch-btn"
              data-testid="lab-suggest-2d-accept"
              @click="switchTo2DFromToast"
            >
              2D 목록으로 전환
            </button>
            <button
              type="button"
              class="btn btn-outline-light btn-sm touch-btn"
              data-testid="lab-suggest-2d-dismiss"
              @click="suggest2DVisible = false"
            >
              유지
            </button>
          </div>
        </div>

        <template v-if="experiments.length === 0">
          <LabSceneCanvas
            v-if="viewMode === '3d' && qualityResolved && canShow3D"
            :key="`${building.slug}-${themeStore.theme}`"
            :building-name="building.name"
            :theme="building.theme"
            :benches="labBenches"
            :highlighted-slug="null"
            :quality="activeQuality"
            @frame="handleSceneFrame"
            @context-lost="handleContextLost"
            @init-error="handleSceneInitError"
          />
          <Panel data-testid="s12-empty">
            <EmptyState
              title="아직 열린 실험이 없어요"
              description="다른 연구동의 실험을 먼저 둘러보세요."
            >
              <template #action>
                <RouterLink
                  to="/campus"
                  class="btn btn-outline-light btn-sm touch-btn"
                  data-testid="s12-empty-campus"
                >
                  캠퍼스 지도로
                </RouterLink>
              </template>
            </EmptyState>
          </Panel>
        </template>

        <template v-else-if="viewMode === '2d'">
          <p v-if="!authStore.isAuthenticated" class="progress-hint" data-testid="lab-login-hint">
            <RouterLink :to="loginLink">로그인</RouterLink>하면 완료한 실험이 표시돼요.
          </p>
          <LabExperimentList2D
            :experiments="experiments"
            :progress-by-slug="progressBySlug"
            :show-progress="showProgress"
          />
        </template>

        <template v-else>
          <div class="lab-stage" data-testid="lab-3d-shell">
            <div class="lab-stage__scene">
              <LabSceneCanvas
                v-if="qualityResolved"
                :key="`${building.slug}-${themeStore.theme}`"
                :building-name="building.name"
                :theme="building.theme"
                :benches="labBenches"
                :highlighted-slug="selectedSlug"
                :room-stages="roomStages"
                :room-stage="demo.roomStage ?? undefined"
                :quality="activeQuality"
                @select="selectExperiment"
                @frame="handleSceneFrame"
                @context-lost="handleContextLost"
                @init-error="handleSceneInitError"
              />
              <Panel v-else data-testid="lab-quality-loading">
                <LoadingState label="기기 그래픽 성능을 확인하는 중…" variant="skeleton" />
              </Panel>

              <LabExperimentInfoCard
                v-if="selectedExperiment"
                :experiment="selectedExperiment"
                :progress="progressBySlug[selectedExperiment.slug]"
                :show-progress="showProgress"
                @close="clearSelection"
              />
            </div>

            <aside class="lab-stage__list" aria-label="실험대 목록" data-testid="lab-side-panel">
              <div class="side-head">
                <h2 class="side-head__title">
                  실험 <span class="text-ink-muted">{{ experiments.length }}</span>
                </h2>
                <button
                  type="button"
                  class="btn btn-outline-light btn-sm side-toggle-btn"
                  :aria-expanded="sideListOpen"
                  data-testid="lab-side-toggle"
                  @click="sideListOpen = !sideListOpen"
                >
                  {{ sideListOpen ? "접기" : "펼치기" }}
                </button>
              </div>

              <p
                v-if="!authStore.isAuthenticated"
                class="progress-hint progress-hint--side"
                data-testid="lab-login-hint"
              >
                <RouterLink :to="loginLink">로그인</RouterLink>하면 완료한 실험이 표시되고, 하나씩
                끝낼 때마다 연구실이 채워져요.
              </p>
              <p
                v-else-if="showProgress && roomStages && completedCount < experiments.length"
                class="progress-hint progress-hint--side"
                data-testid="lab-room-hint"
              >
                실험을 하나씩 끝낼 때마다 연구실이 채워져요.
              </p>

              <ul
                class="side-list"
                :class="{ 'side-list--closed': !sideListOpen }"
                data-testid="lab-side-list"
              >
                <li
                  v-for="exp in experiments"
                  :key="exp.slug"
                  class="side-item"
                  :class="{
                    'side-item--banner': exp.is_flagship,
                    'side-item--selected': selectedSlug === exp.slug,
                  }"
                >
                  <button
                    type="button"
                    class="side-item__button"
                    :aria-pressed="selectedSlug === exp.slug"
                    :data-testid="`lab-side-item-${exp.slug}`"
                    @focus="selectExperiment(exp.slug)"
                    @click="selectExperiment(exp.slug)"
                  >
                    <LabExperimentSummary
                      :experiment="exp"
                      :progress="progressBySlug[exp.slug]"
                      :show-progress="showProgress"
                      :banner="Boolean(exp.is_flagship)"
                    />
                  </button>
                  <RouterLink
                    v-if="selectedSlug === exp.slug"
                    :to="`/experiments/${encodeURIComponent(exp.slug)}`"
                    class="btn side-start-link"
                    :aria-label="`${exp.title} ${sideCtaLabel(exp.slug)}`"
                    :data-testid="`lab-side-start-${exp.slug}`"
                  >
                    {{ sideCtaLabel(exp.slug) }}
                  </RouterLink>
                </li>
              </ul>
            </aside>
          </div>
        </template>
      </template>
    </div>
  </div>
</template>

<style scoped>
/* 캠퍼스 지도처럼 제목 줄 아래 남은 화면을 3D 연구실이 모두 채운다. */
.lab-stage {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.lab-stage__scene {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 1rem;
  min-width: 0;
}

@media (min-width: 992px) {
  .lab-page--3d .page-body {
    flex: 1 1 0;
    min-height: 0;
    max-width: none;
    padding: 0;
  }

  .lab-page--3d .lab-notice-bar {
    margin: 0.75rem 1.5rem 0;
  }

  .lab-stage {
    display: grid;
    flex: 1 1 0;
    /* 줄 높이를 묶어 두지 않으면 창을 줄여도 캔버스가 줄지 않는다. */
    grid-template-rows: minmax(0, 1fr);
    grid-template-columns: minmax(0, 1fr) 23rem;
    gap: 0;
    min-height: 0;
  }

  .lab-stage__scene :deep(.lab-canvas-wrap) {
    height: 100%;
    border: 0;
    border-radius: 0;
  }

  .lab-stage__scene :deep(.info-card) {
    position: absolute;
    bottom: 1.5rem;
    left: 1.5rem;
    width: min(26rem, calc(100% - 3rem));
  }

  .lab-stage__list {
    /* 목록 속 낭독용 숨은 글자가 페이지 높이를 늘리지 않게 한다. */
    position: relative;
    padding: 1.25rem 1rem;
    overflow-y: auto;
    scrollbar-width: thin;
    background-color: var(--color-card);
    border-left: 1px solid var(--color-line);
  }
}

.touch-btn,
.side-toggle-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
}

.progress-pill,
.lab-notice-bar {
  background-color: var(--color-card);
  border-radius: 1rem;
}

.lab-notice-bar {
  border-color: var(--lab-accent, var(--color-building-os));
}

.side-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.75rem;
  padding: 0 0.625rem;
}

.side-head__title {
  margin: 0;
  color: var(--color-ink-strong);
  font-size: 1.25rem;
  font-weight: 800;
}

.progress-hint {
  margin: 0;
  color: var(--color-ink-muted);
  font-size: 0.875rem;
  word-break: keep-all;
}

.progress-hint--side {
  margin-bottom: 0.75rem;
  padding: 0 0.625rem;
}

.progress-hint a {
  color: var(--color-ink-strong);
  font-weight: 700;
}

.side-list {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.side-item {
  padding: 0.625rem;
  border-radius: 1.25rem;
  transition: background-color 0.15s ease;
}

.side-item--banner {
  margin-bottom: 0.25rem;
}

.side-item:hover {
  background-color: color-mix(in srgb, var(--lab-accent) 9%, transparent);
}

.side-item--selected,
.side-item--selected:hover {
  background-color: color-mix(in srgb, var(--lab-accent) 18%, transparent);
}

.side-item__button {
  display: block;
  width: 100%;
  padding: 0;
  text-align: left;
  background: none;
  border: 0;
  border-radius: 1.25rem;
}

.side-item__button:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 3px;
}

.side-start-link {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: var(--touch-min);
  margin-top: 0.625rem;
  color: var(--color-on-accent);
  font-weight: 700;
  background-color: var(--lab-accent);
  border: 0;
  border-radius: 0.875rem;
}

.side-start-link:hover {
  color: var(--color-on-accent);
  background-color: color-mix(in srgb, var(--lab-accent) 82%, white);
}

/* 접기는 목록이 3D 아래로 내려오는 좁은 화면에서만 쓸모가 있다. */
@media (min-width: 992px) {
  .side-toggle-btn {
    display: none;
  }
}

@media (max-width: 991.98px) {
  .side-list--closed {
    display: none;
  }
}
</style>
