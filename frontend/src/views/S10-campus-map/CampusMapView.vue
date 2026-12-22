<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, RouterView, useRouter } from "vue-router";

import { getCampusMap, type CampusMapBuilding } from "@/api/campus";
import { ApiError, normalizeApiError } from "@/api/errors";
import { getGoldenBellEvents, type GbEvent } from "@/api/goldenBell";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState } from "@/components/states";
import { firstReadyTarget, isPlaceholderTarget, placeholderCheckFor } from "@/router/readiness";
import { useAuthStore } from "@/stores/auth";

import BuildingDirectory from "./BuildingDirectory.vue";
import BuildingPin from "./BuildingPin.vue";
import BuildingPreview from "./BuildingPreview.vue";
import { buildingTarget } from "./buildingTarget";
import CampusScene from "./CampusScene.vue";
import { type CampusTime, initialCampusTime, saveCampusTime } from "./campusTime";
import {
  GOLDEN_BELL_POLL_INTERVAL_MS,
  goldenBellBannerKey,
  pickGoldenBellBanner,
} from "./goldenBellBanner";
import GoldenBellBanner from "./GoldenBellBanner.vue";
import { getMapSlot, MAP_SLOTS, type MapSlotPosition } from "./mapSlots";
import StartGuide from "./StartGuide.vue";
import { useCampusGuide } from "./useCampusGuide";

const SERVICE_NAME = import.meta.env.VITE_APP_NAME || "CS 실험 캠퍼스";

const SKELETON_SLOTS = ["lab-1", "lab-2", "lab-3", "lab-4", "facility-1", "facility-2"] as const;

const auth = useAuthStore();
const router = useRouter();

/** 단말기 버튼: 준비된 첫 단말기 화면으로 연다(모두 자리표시면 홈). */
const TERMINAL_CANDIDATES = [
  "/campus/terminal/home",
  "/campus/terminal/ta",
  "/campus/terminal/assignments",
] as const;
const terminalTarget = computed(() =>
  firstReadyTarget(router, TERMINAL_CANDIDATES, "/campus/terminal/home"),
);
/** 내 연구실(S20)이 아직 자리표시면 닉네임을 링크가 아닌 글자로 보인다. */
const myLabReady = computed(() => !isPlaceholderTarget(router, "/my-lab"));

const buildings = ref<CampusMapBuilding[]>([]);
const goldenBellEvents = ref<GbEvent[]>([]);
/** 닫은 배너 키(`{kind}:{event.id}`). 같은 마운트 동안 기억하고, 종류·회차가 바뀌면 다시 보인다. */
const dismissedBannerKeys = ref<ReadonlySet<string>>(new Set());
const loading = ref(true);
const mapError = ref<ApiError | null>(null);
const noticeMessage = ref<string | null>(null);

let mapAbort: AbortController | null = null;
let gbAbort: AbortController | null = null;
let noticeTimer: ReturnType<typeof setTimeout> | null = null;
let pollTimer: ReturnType<typeof setInterval> | null = null;

const activeBanner = computed(() => {
  const banner = pickGoldenBellBanner(goldenBellEvents.value);
  if (!banner || dismissedBannerKeys.value.has(goldenBellBannerKey(banner))) return null;
  return banner;
});

interface PositionedBuilding {
  building: CampusMapBuilding;
  position: MapSlotPosition;
}

const sortedBuildings = computed(() =>
  [...buildings.value].sort(
    (a, b) => (a.sort_order ?? 100) - (b.sort_order ?? 100) || a.slug.localeCompare(b.slug),
  ),
);

const positionedBuildings = computed<PositionedBuilding[]>(() => {
  const result: PositionedBuilding[] = [];
  for (const building of sortedBuildings.value) {
    const position = getMapSlot(building.map_slot);
    if (position) {
      result.push({ building, position });
    }
  }
  return result;
});

const { labSummaries, guide } = useCampusGuide(buildings, auth);

const time = ref<CampusTime>(initialCampusTime());
const sceneRef = ref<InstanceType<typeof CampusScene> | null>(null);
/** 핀·3D 건물·목록 중 어디서든 가리킨 건물의 map_slot */
const hoveredSlot = ref<string | null>(null);
/** 지도 위(핀·3D 건물)에서 가리켰을 때만 설명 카드를 띄운다. 목록에는 설명이 이미 있다. */
const previewSlot = ref<string | null>(null);
const entering = ref(false);

const previewed = computed(
  () =>
    positionedBuildings.value.find((item) => item.building.map_slot === previewSlot.value) ?? null,
);

function toggleTime(): void {
  time.value = time.value === "day" ? "night" : "day";
  saveCampusTime(time.value);
}

function handleMapHover(slot: string | null): void {
  hoveredSlot.value = slot;
  previewSlot.value = slot;
}

/** 3D 지도에서는 건물로 다가간 뒤 이동한다. */
async function enterBuilding(slot: string, to: string): Promise<void> {
  if (entering.value) return;
  entering.value = true;
  handleMapHover(null);
  try {
    await sceneRef.value?.flyTo(slot);
    await router.push(to);
  } finally {
    entering.value = false;
    sceneRef.value?.resetView();
  }
}

function handleSceneSelect(slot: string): void {
  const item = positionedBuildings.value.find((entry) => entry.building.map_slot === slot);
  if (!item) return;
  const target = buildingTarget(
    item.building,
    goldenBellEvents.value,
    undefined,
    placeholderCheckFor(router),
  );
  if (target.type === "link") void enterBuilding(slot, target.to);
  else showNotice(target.message);
}

/** 핀 링크도 같은 방식으로 들어간다. 새 탭 열기 같은 브라우저 동작은 그대로 둔다. */
function handleStageClick(event: MouseEvent): void {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
    return;
  }
  const link = (event.target as Element).closest<HTMLAnchorElement>("a[data-enter-slot]");
  const to = link?.getAttribute("href");
  if (!link?.dataset.enterSlot || !to) return;
  event.preventDefault();
  void enterBuilding(link.dataset.enterSlot, to);
}

const skeletonPositions = SKELETON_SLOTS.map((slot) => ({
  slot,
  position: MAP_SLOTS[slot]!,
}));

function showNotice(message: string): void {
  noticeMessage.value = message;
  if (noticeTimer !== null) {
    clearTimeout(noticeTimer);
  }
  noticeTimer = setTimeout(() => {
    noticeMessage.value = null;
    noticeTimer = null;
  }, 5000);
}

function dismissNotice(): void {
  noticeMessage.value = null;
  if (noticeTimer !== null) {
    clearTimeout(noticeTimer);
    noticeTimer = null;
  }
}

async function loadMap(): Promise<void> {
  mapAbort?.abort();
  mapAbort = new AbortController();
  loading.value = true;
  mapError.value = null;

  try {
    const items = await getCampusMap(mapAbort.signal);
    for (const item of items) {
      if (!getMapSlot(item.map_slot)) {
        console.warn(`[S10] Unknown map_slot "${item.map_slot}" for building "${item.slug}"`);
      }
    }
    buildings.value = items;
  } catch (err) {
    const normalized = err instanceof ApiError ? err : normalizeApiError(err);
    if (normalized.code === "CANCELED") {
      return;
    }
    mapError.value = normalized;
  } finally {
    loading.value = false;
  }
}

async function loadGoldenBell(): Promise<void> {
  gbAbort?.abort();
  gbAbort = new AbortController();
  try {
    goldenBellEvents.value = await getGoldenBellEvents(gbAbort.signal);
  } catch (err) {
    // 겹친 요청을 취소한 경우: 새 요청이 곧 값을 채우므로 지금 상태를 건드리지 않는다(깜빡임 방지)
    if (normalizeApiError(err).code === "CANCELED") {
      return;
    }
    // 골든벨 조회 실패 시 배너만 숨기고 지도는 정상 유지
    goldenBellEvents.value = [];
  }
}

function stopGoldenBellPolling(): void {
  if (pollTimer !== null) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function startGoldenBellPolling(): void {
  stopGoldenBellPolling();
  if (document.hidden) return;
  pollTimer = setInterval(() => {
    if (!document.hidden) {
      void loadGoldenBell();
    }
  }, GOLDEN_BELL_POLL_INTERVAL_MS);
}

function handleVisibilityChange(): void {
  if (document.hidden) {
    stopGoldenBellPolling();
  } else {
    void loadGoldenBell();
    startGoldenBellPolling();
  }
}

function dismissBanner(): void {
  const banner = activeBanner.value;
  if (!banner) return;
  dismissedBannerKeys.value = new Set([...dismissedBannerKeys.value, goldenBellBannerKey(banner)]);
}

onMounted(() => {
  void loadMap();
  void loadGoldenBell();
  startGoldenBellPolling();
  document.addEventListener("visibilitychange", handleVisibilityChange);
});

onBeforeUnmount(() => {
  stopGoldenBellPolling();
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  mapAbort?.abort();
  gbAbort?.abort();
  if (noticeTimer !== null) {
    clearTimeout(noticeTimer);
  }
});
</script>

<template>
  <div class="campus-shell min-vh-100 d-flex flex-column" data-testid="campus-shell">
    <header
      class="campus-header px-3 px-md-4 py-2 d-flex align-items-center justify-content-between"
    >
      <div class="d-flex align-items-center gap-2">
        <span class="campus-brand-dot" aria-hidden="true" />
        <h1 class="h5 mb-0 fw-bold text-ink-strong" data-testid="campus-service-name">
          {{ SERVICE_NAME }}
        </h1>
      </div>

      <nav class="d-flex align-items-center gap-2" aria-label="캠퍼스 상단 메뉴">
        <button
          type="button"
          class="btn btn-outline-light btn-sm campus-time-btn"
          :aria-label="time === 'day' ? '밤 풍경으로 바꾸기' : '낮 풍경으로 바꾸기'"
          :title="time === 'day' ? '밤 풍경으로 바꾸기' : '낮 풍경으로 바꾸기'"
          data-testid="campus-time-toggle"
          @click="toggleTime"
        >
          <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">
            <path v-if="time === 'day'" d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z" />
            <template v-else>
              <circle cx="12" cy="12" r="4.5" />
              <path
                d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"
              />
            </template>
          </svg>
        </button>
        <!-- 세션 복구가 끝나기 전에는 로그인·닉네임 모두 숨기고 같은 크기의 자리만 둔다(깜빡임 방지) -->
        <span
          v-if="!auth.initialized"
          class="btn btn-outline-light btn-sm px-3 campus-auth-placeholder"
          aria-hidden="true"
          data-testid="campus-auth-placeholder"
        >
          로그인
        </span>
        <RouterLink
          v-else-if="!auth.isAuthenticated"
          to="/login?redirect=/campus"
          class="btn btn-outline-light btn-sm px-3"
          data-testid="campus-login-link"
        >
          로그인
        </RouterLink>
        <RouterLink
          v-else-if="myLabReady"
          to="/my-lab"
          class="btn btn-outline-light btn-sm px-3"
          data-testid="campus-mylab-link"
        >
          {{ auth.me?.nickname ?? "내 연구실" }}
        </RouterLink>
        <span
          v-else
          class="campus-nickname small fw-semibold text-ink-strong px-2"
          data-testid="campus-nickname"
        >
          {{ auth.me?.nickname ?? "연구원" }}
        </span>
      </nav>
    </header>

    <div v-if="activeBanner" class="campus-banner-bar px-3 px-md-4 pt-2">
      <GoldenBellBanner :banner="activeBanner" @dismiss="dismissBanner" />
    </div>

    <StartGuide v-if="guide" :guide="guide" />

    <div
      class="campus-map-viewport flex-grow-1 position-relative d-flex flex-column align-items-center"
      data-testid="campus-map"
    >
      <div
        class="campus-map-stage position-relative"
        :class="{ 'campus-map-stage--entering': entering }"
        data-testid="campus-map-stage"
        @click.capture="handleStageClick"
      >
        <CampusScene
          ref="sceneRef"
          :time="time"
          :highlighted-slot="hoveredSlot"
          @hover="handleMapHover"
          @select="handleSceneSelect"
        />

        <div
          v-if="loading"
          class="campus-skeleton-layer position-absolute top-0 start-0 w-100 h-100"
          aria-busy="true"
          aria-label="캠퍼스 지도를 불러오는 중"
          data-testid="campus-map-loading"
        >
          <span class="visually-hidden">캠퍼스 지도를 불러오는 중</span>
          <span
            v-for="item in skeletonPositions"
            :key="item.slot"
            class="campus-skeleton-pin position-absolute"
            :style="{ left: `${item.position.x}%`, top: `${item.position.y}%` }"
            aria-hidden="true"
            data-testid="map-skeleton-pin"
          />
        </div>

        <template v-else-if="!mapError && positionedBuildings.length > 0">
          <BuildingPin
            v-for="item in positionedBuildings"
            :key="item.building.id"
            :building="item.building"
            :position="item.position"
            :events="goldenBellEvents"
            :highlighted="hoveredSlot === item.building.map_slot"
            @notice="showNotice"
            @hover="handleMapHover"
          />
          <BuildingPreview
            v-if="previewed"
            :building="previewed.building"
            :position="previewed.position"
            :summary="labSummaries[previewed.building.slug]"
          />
        </template>

        <div
          v-if="!loading && (mapError || buildings.length === 0)"
          class="campus-overlay position-absolute top-0 start-0 w-100 h-100 d-flex align-items-center justify-content-center p-3"
        >
          <Panel class="campus-state-panel p-0">
            <ErrorState
              v-if="mapError"
              :error="mapError"
              title="지도를 불러오지 못했어요"
              @retry="loadMap"
            />
            <EmptyState
              v-else
              title="캠퍼스 준비 중"
              description="캠퍼스 건물 정보를 준비하고 있어요. 잠시 후 다시 들러 주세요."
            />
          </Panel>
        </div>
      </div>

      <BuildingDirectory
        v-if="!loading && !mapError && sortedBuildings.length > 0"
        :buildings="sortedBuildings"
        :events="goldenBellEvents"
        :lab-summaries="labSummaries"
        @notice="showNotice"
        @hover="hoveredSlot = $event"
      />

      <div
        v-if="noticeMessage"
        role="status"
        aria-live="polite"
        class="campus-toast panel px-3 py-2 d-flex align-items-center gap-3"
        data-testid="campus-notice"
      >
        <span class="small text-ink-strong">{{ noticeMessage }}</span>
        <button
          type="button"
          class="btn btn-outline-light btn-sm px-2"
          aria-label="안내 닫기"
          @click="dismissNotice"
        >
          닫기
        </button>
      </div>
    </div>

    <div class="campus-terminal-fab">
      <RouterLink
        :to="terminalTarget"
        class="btn btn-dark campus-terminal-btn px-3"
        data-testid="open-terminal-btn"
      >
        연구원 단말기
      </RouterLink>
    </div>

    <RouterView />
  </div>
</template>

<style scoped>
.campus-shell {
  background-color: var(--color-base);
}

.campus-header {
  min-height: 3.75rem;
  background-color: var(--panel-bg);
  border-bottom: 1px solid var(--panel-border);
  backdrop-filter: blur(12px);
  position: sticky;
  top: 0;
  z-index: 20;
}

.campus-brand-dot {
  width: 0.6rem;
  height: 0.6rem;
  border-radius: 50%;
  background-color: var(--color-live);
  flex-shrink: 0;
}

.campus-banner-bar {
  position: relative;
  z-index: 15;
  background-color: var(--color-base);
}

.campus-map-viewport {
  background-color: var(--color-base);
  width: 100%;
  overflow-x: hidden;
}

/*
 * 모바일: 화면 아래 고정된 "연구원 단말기" 버튼(bottom 1.25rem + 높이 --touch-min)이
 * 맨 아래까지 스크롤한 마지막 목록 항목을 가리지 않도록 버튼 높이보다 큰 아래 여백을 둔다.
 */
@media (max-width: 767.98px) {
  .campus-map-viewport {
    padding-bottom: calc(var(--touch-min) + 2.5rem + env(safe-area-inset-bottom));
  }
}

.campus-map-stage {
  width: 100%;
  aspect-ratio: 16 / 9;
  background-color: var(--color-device);
  overflow: hidden;
}

@media (min-width: 768px) {
  .campus-map-stage {
    max-width: min(100%, calc((100dvh - 6rem) * 16 / 9));
  }
}

/* 건물로 다가가는 동안에는 제자리에 남는 핀을 감춘다. */
.campus-map-stage :deep(.campus-pin-anchor) {
  transition: opacity 150ms ease;
}

.campus-map-stage--entering :deep(.campus-pin-anchor) {
  pointer-events: none;
  opacity: 0;
}

.campus-time-btn {
  display: inline-grid;
  place-items: center;
  width: var(--touch-min);
  height: var(--touch-min);
  padding: 0;
}

.campus-time-btn svg {
  fill: none;
  stroke: currentcolor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.campus-skeleton-layer {
  z-index: 3;
  pointer-events: none;
}

.campus-skeleton-pin {
  transform: translate(-50%, -50%);
  width: 6.5rem;
  height: var(--touch-min);
  border-radius: var(--panel-radius-sm);
  border: 1px solid var(--panel-border);
  background-color: var(--panel-bg);
  opacity: 0.75;
  animation: campus-pulse 1.4s ease-in-out infinite;
}

@keyframes campus-pulse {
  0%,
  100% {
    opacity: 0.45;
  }
  50% {
    opacity: 0.85;
  }
}

.campus-overlay {
  z-index: 10;
}

.campus-state-panel {
  width: 100%;
  max-width: 24rem;
}

.campus-toast {
  position: fixed;
  bottom: 5rem;
  left: 50%;
  transform: translateX(-50%);
  z-index: 30;
  max-width: calc(100vw - 2rem);
}

.campus-terminal-fab {
  position: fixed;
  right: 1.25rem;
  bottom: calc(1.25rem + env(safe-area-inset-bottom));
  z-index: 25;
}

.campus-terminal-btn {
  background-color: var(--panel-bg);
  border: 1px solid var(--panel-border);
  color: var(--color-ink-strong);
  border-radius: var(--panel-radius);
  backdrop-filter: blur(12px);
  font-weight: 600;
}

.campus-terminal-btn:hover {
  border-color: var(--color-ink-strong);
}

.campus-terminal-btn:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.campus-auth-placeholder {
  visibility: hidden;
  pointer-events: none;
}

@media (prefers-reduced-motion: reduce) {
  .campus-skeleton-pin {
    animation: none;
  }
}
</style>
