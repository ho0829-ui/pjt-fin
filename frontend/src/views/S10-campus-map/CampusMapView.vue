<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, RouterView, useRouter } from "vue-router";

import { getCampusMap, type CampusMapBuilding } from "@/api/campus";
import { ApiError, normalizeApiError } from "@/api/errors";
import { getGoldenBellEvents, type GbEvent } from "@/api/goldenBell";
import aerialUrl from "@/assets/campus/aerial-v1.webp";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState } from "@/components/states";
import { firstReadyTarget, isPlaceholderTarget } from "@/router/readiness";
import { useAuthStore } from "@/stores/auth";

import BuildingPin from "./BuildingPin.vue";
import {
  GOLDEN_BELL_POLL_INTERVAL_MS,
  goldenBellBannerKey,
  pickGoldenBellBanner,
} from "./goldenBellBanner";
import GoldenBellBanner from "./GoldenBellBanner.vue";
import { getMapSlot, MAP_SLOTS, type MapSlotPosition } from "./mapSlots";
import MobileBuildingList from "./MobileBuildingList.vue";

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
const loggingOut = ref(false);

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

const skeletonPositions = SKELETON_SLOTS.map((slot) => ({
  slot,
  position: MAP_SLOTS[slot]!,
}));

function showNotice(message: string): void {
  dismissNotice();
  noticeMessage.value = message;
  noticeTimer = setTimeout(dismissNotice, 5000);
}

function dismissNotice(): void {
  noticeMessage.value = null;
  if (noticeTimer !== null) {
    clearTimeout(noticeTimer);
    noticeTimer = null;
  }
}

async function onLogout(): Promise<void> {
  if (loggingOut.value) return;
  loggingOut.value = true;
  dismissNotice();
  try {
    await auth.logout();
  } catch {
    // 놓치면 로그아웃된 줄 알고 자리를 뜰 수 있어, 저절로 사라지지 않고 닫을 때까지 보인다.
    noticeMessage.value =
      "로그아웃하지 못했어요. 아직 로그인된 상태예요. 잠시 뒤 다시 시도해 주세요.";
    return;
  } finally {
    loggingOut.value = false;
  }
  await router.push("/");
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
      class="campus-header px-3 px-md-4 py-2 d-flex align-items-center justify-content-between gap-2"
    >
      <div class="campus-brand d-flex align-items-center gap-2">
        <span class="campus-brand-dot" aria-hidden="true" />
        <h1 class="h5 mb-0 fw-bold text-ink-strong text-truncate" data-testid="campus-service-name">
          {{ SERVICE_NAME }}
        </h1>
      </div>

      <nav class="campus-nav d-flex align-items-center gap-2" aria-label="캠퍼스 상단 메뉴">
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
          class="btn btn-outline-light btn-sm px-3 campus-user"
          data-testid="campus-mylab-link"
        >
          <span class="text-truncate">{{ auth.me?.nickname ?? "내 연구실" }}</span>
        </RouterLink>
        <span
          v-else
          class="campus-nickname campus-user text-truncate small fw-semibold text-ink-strong px-2"
          data-testid="campus-nickname"
        >
          {{ auth.me?.nickname ?? "연구원" }}
        </span>
        <!-- disabled 대신 aria-disabled: 실패했을 때 키보드 포커스가 버튼에 남는다. -->
        <button
          v-if="auth.initialized && auth.isAuthenticated"
          type="button"
          class="btn btn-sm campus-logout-btn px-2"
          :aria-disabled="loggingOut ? 'true' : undefined"
          data-testid="campus-logout"
          @click="onLogout"
        >
          로그아웃
        </button>
      </nav>
    </header>

    <div v-if="activeBanner" class="campus-banner-bar px-3 px-md-4 pt-2">
      <GoldenBellBanner :banner="activeBanner" @dismiss="dismissBanner" />
    </div>

    <div
      class="campus-map-viewport flex-grow-1 position-relative d-flex flex-column align-items-center justify-content-md-center"
      data-testid="campus-map"
    >
      <div class="campus-map-stage position-relative" data-testid="campus-map-stage">
        <img
          :src="aerialUrl"
          alt=""
          aria-hidden="true"
          draggable="false"
          class="campus-map-aerial"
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
            @notice="showNotice"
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

      <MobileBuildingList
        v-if="!loading && !mapError && sortedBuildings.length > 0"
        :buildings="sortedBuildings"
        :events="goldenBellEvents"
        @notice="showNotice"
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

/* 좁은 화면에서 줄이 바뀌지 않게 닉네임부터 말줄임한다. 로그아웃 버튼은 줄이지 않는다. */
.campus-brand,
.campus-nav {
  min-width: 0;
}

.campus-brand {
  flex-shrink: 0;
  max-width: 50%;
}

.campus-user {
  min-width: 0;
  max-width: 14rem;
}

.campus-logout-btn {
  flex-shrink: 0;
  white-space: nowrap;
  color: var(--color-ink-muted);
}

.campus-logout-btn:hover {
  color: var(--color-ink-strong);
}

.campus-logout-btn:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.campus-logout-btn[aria-disabled="true"] {
  opacity: 0.55;
  cursor: progress;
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
    max-width: min(100%, calc((100dvh - 4.25rem) * 16 / 9));
  }
}

.campus-map-aerial {
  width: 100%;
  height: 100%;
  display: block;
  user-select: none;
  pointer-events: none;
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
  width: max-content;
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
