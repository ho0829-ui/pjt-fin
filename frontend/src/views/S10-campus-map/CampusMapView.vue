<script setup lang="ts">
import { storeToRefs } from "pinia";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, RouterView, useRoute, useRouter } from "vue-router";

import { getCampusMap, type CampusMapBuilding } from "@/api/campus";
import { ApiError, normalizeApiError } from "@/api/errors";
import { getGoldenBellEvents, type GbEvent } from "@/api/goldenBell";
import AppHeader from "@/components/AppHeader.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState } from "@/components/states";
import { firstReadyTarget, placeholderCheckFor } from "@/router/readiness";
import { useAuthStore } from "@/stores/auth";
import { useDemoStore } from "@/stores/demo";
import { useThemeStore } from "@/stores/theme";

import BuildingDirectory from "./BuildingDirectory.vue";
import BuildingPin from "./BuildingPin.vue";
import BuildingPreview from "./BuildingPreview.vue";
import { buildingTarget } from "./buildingTarget";
import CampusScene from "./CampusScene.vue";
import {
  GOLDEN_BELL_POLL_INTERVAL_MS,
  goldenBellBannerKey,
  pickGoldenBellBanner,
} from "./goldenBellBanner";
import GoldenBellBanner from "./GoldenBellBanner.vue";
import { getMapSlot, MAP_SLOTS, type MapSlotPosition } from "./mapSlots";
import StartGuide from "./StartGuide.vue";
import { useCampusGuide } from "./useCampusGuide";

const SKELETON_SLOTS = ["lab-1", "lab-2", "lab-3", "lab-4", "facility-1", "facility-2"] as const;

const auth = useAuthStore();
const router = useRouter();
const route = useRoute();

/** 단말기 버튼: 준비된 첫 단말기 화면으로 연다(모두 자리표시면 홈). */
const TERMINAL_CANDIDATES = [
  "/campus/terminal/home",
  "/campus/terminal/ta",
  "/campus/terminal/assignments",
] as const;
const terminalOpen = computed(() => route.path.startsWith("/campus/terminal"));
const terminalTarget = computed(() =>
  firstReadyTarget(router, TERMINAL_CANDIDATES, "/campus/terminal/home"),
);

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

const { labSummaries, guide } = useCampusGuide(buildings, auth);

const demo = useDemoStore();
const themeStore = useThemeStore();
const { time } = storeToRefs(themeStore);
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
    <div class="campus-screen d-flex flex-column">
      <AppHeader brand-as="h1" class="campus-header">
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
      </AppHeader>

      <div v-if="activeBanner" class="campus-banner-bar px-3 px-md-4 pt-2">
        <GoldenBellBanner :banner="activeBanner" @dismiss="dismissBanner" />
      </div>

      <StartGuide v-if="guide" :guide="guide" />

      <div
        class="campus-map-stage position-relative"
        :class="{ 'campus-map-stage--entering': entering }"
        data-testid="campus-map"
        @click.capture="handleStageClick"
      >
        <CampusScene
          ref="sceneRef"
          :time="time"
          :highlighted-slot="hoveredSlot"
          :shot="demo.campusShot"
          @hover="handleMapHover"
          @select="handleSceneSelect"
        />

        <div class="campus-frame campus-frame--pins">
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
        </div>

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
    </div>

    <div
      class="campus-map-viewport flex-grow-1 position-relative d-flex flex-column align-items-center"
    >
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

    <div class="campus-terminal-fab" :class="{ 'campus-terminal-fab--open': terminalOpen }">
      <RouterLink
        :to="terminalTarget"
        class="campus-phone campus-terminal-btn ios-screen"
        data-testid="open-terminal-btn"
      >
        <span class="campus-phone__island" aria-hidden="true" />
        <span class="campus-phone__label">연구원 단말기</span>
        <span class="campus-phone__apps" aria-hidden="true"><i /><i /><i /><i /></span>
      </RouterLink>
    </div>

    <RouterView v-slot="{ Component }">
      <Transition name="campus-phone-up">
        <component :is="Component" />
      </Transition>
    </RouterView>
  </div>
</template>

<style scoped>
.campus-shell {
  background-color: var(--color-base);
}

.campus-header {
  position: sticky;
  top: 0;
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
 * 모바일: 화면 아래 고정된 "연구원 단말기" 휴대폰 버튼(높이 5.75rem)이
 * 맨 아래까지 스크롤한 마지막 목록 항목을 가리지 않도록 버튼 높이보다 큰 아래 여백을 둔다.
 */
@media (max-width: 767.98px) {
  .campus-map-viewport {
    padding-bottom: calc(7.25rem + env(safe-area-inset-bottom));
  }
}

.campus-map-stage {
  width: 100%;
  aspect-ratio: 16 / 9;
  background-color: var(--color-device);
  overflow: hidden;
  container-type: size;
}

/* 데스크톱: 머리말 아래 남은 화면을 지도가 모두 채운다. */
@media (min-width: 768px) {
  .campus-screen {
    height: 100dvh;
    min-height: 34rem;
  }

  .campus-map-stage {
    flex: 1 1 0;
    min-height: 0;
    aspect-ratio: auto;
  }
}

/*
 * 기준 구도(16:9). 지도 칸 비율이 달라도 늘 통째로 들어오며(campusCameraFov와 같은 규칙),
 * 핀과 풍경 그림은 이 칸을 기준으로 놓는다.
 */
.campus-map-stage :deep(.campus-frame) {
  position: absolute;
  inset: 0;
  width: min(100cqw, 100cqh * 16 / 9);
  height: min(100cqh, 100cqw * 9 / 16);
  margin: auto;
}

.campus-frame--pins {
  pointer-events: none;
}

.campus-frame--pins :deep(.campus-pin-anchor) {
  pointer-events: auto;
}

/* 건물로 다가가는 동안에는 제자리에 남는 핀을 감춘다. */
.campus-map-stage :deep(.campus-pin-anchor) {
  transition: opacity 150ms ease;
}

.campus-map-stage--entering :deep(.campus-pin-anchor) {
  pointer-events: none;
  opacity: 0;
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

.campus-logout-btn {
  flex-shrink: 0;
  color: var(--color-ink-muted);
  white-space: nowrap;
}

.campus-logout-btn:hover {
  color: var(--color-ink-strong);
}

.campus-logout-btn:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.campus-logout-btn[aria-disabled="true"] {
  cursor: progress;
  opacity: 0.55;
}

.campus-terminal-fab {
  position: fixed;
  right: 1.5rem;
  bottom: 0;
  z-index: 25;
}

/* 단말기가 열려 있으면 큰 휴대폰 뒤로 숨긴다. 닫을 때 포커스가 돌아오므로 없애지는 않는다. */
.campus-terminal-fab--open {
  pointer-events: none;
  opacity: 0;
}

/* 화면 아래로 윗부분만 내민 휴대폰. 누르면 단말기가 올라온다. */
.campus-phone {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  align-items: center;
  width: 8rem;
  height: calc(5.75rem + env(safe-area-inset-bottom));
  padding: 0.5rem 0.5rem 0;
  color: var(--ios-on-tint);
  text-decoration: none;
  background: var(--ios-wallpaper);
  border: 5px solid var(--phone-rim);
  border-bottom: 0;
  border-radius: 1.6rem 1.6rem 0 0;
  box-shadow:
    0 0 0 2px var(--phone-key),
    var(--phone-shadow);
  transition: height 220ms cubic-bezier(0.2, 0.9, 0.25, 1);
}

.campus-phone:hover {
  height: calc(6.75rem + env(safe-area-inset-bottom));
}

.campus-terminal-btn:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.campus-phone__island {
  width: 2.5rem;
  height: 0.7rem;
  background-color: var(--ios-island);
  border-radius: 999px;
}

.campus-phone__label {
  font-size: 0.875rem;
  font-weight: 700;
  text-shadow: 0 1px 4px black;
}

.campus-phone__apps {
  display: flex;
  gap: 0.4rem;
}

.campus-phone__apps i {
  width: 1.25rem;
  height: 1.25rem;
  background-color: var(--color-building-os);
  border-radius: 23%;
}

.campus-phone__apps i:nth-child(2) {
  background-color: var(--color-building-network);
}

.campus-phone__apps i:nth-child(3) {
  background-color: var(--color-building-db);
}

.campus-phone__apps i:nth-child(4) {
  background-color: var(--color-building-ds);
}

/* 단말기가 화면 아래에서 살짝 기울어진 채 올라왔다가 내려간다. */
.campus-phone-up-enter-active {
  transition: transform 460ms cubic-bezier(0.18, 1.1, 0.35, 1);
}

.campus-phone-up-leave-active {
  transition: transform 260ms cubic-bezier(0.5, 0, 0.9, 0.5);
}

.campus-phone-up-enter-from,
.campus-phone-up-leave-to {
  transform: translateY(105%) rotate(var(--phone-tilt, 0deg));
}

@media (prefers-reduced-motion: reduce) {
  .campus-skeleton-pin {
    animation: none;
  }

  .campus-phone,
  .campus-phone-up-enter-active,
  .campus-phone-up-leave-active {
    transition: none;
  }
}
</style>
