<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, RouterView, useRoute, useRouter } from "vue-router";

import { firstReadyTarget, isPlaceholderTarget } from "@/router/readiness";

import HomeAppIcon from "./HomeAppIcon.vue";
import { DOCK_APPS, HOME_APPS, type TerminalApp } from "./terminalApps";

/**
 * 연구원 단말기: 화면 오른쪽 아래에서 올라오는 스마트폰.
 * 홈(T1)은 위젯과 앱 아이콘이고, 앱(T2~T7)은 그 위에 열린다. 모바일에서는 겉면 없이 화면을 채운다.
 */
const HOME_PATH = "/campus/terminal/home";
const CLOCK_TICK_MS = 5_000;

const router = useRouter();
const route = useRoute();
const frameRef = ref<HTMLElement | null>(null);
const screenRef = ref<HTMLElement | null>(null);
const homeRef = ref<HTMLElement | null>(null);
let previousFocus: HTMLElement | null = null;

const isHome = computed(() => route.path === HOME_PATH);
const assignmentBadge = ref(0);

interface AppEntry {
  app: TerminalApp;
  ready: boolean;
  testid: string;
}

const APP_TESTIDS: Record<string, string> = {
  T2: "terminal-link-T2",
  T3: "terminal-link-T3",
  T4: "terminal-tab-T4",
  T5: "terminal-tab-T5",
  T6: "terminal-tab-T6",
};

/** 단말기 요약(T5)이 자리표시인 동안 "내 연구실"은 전체 화면(S20)으로 보낸다. */
function resolveApp(app: TerminalApp): TerminalApp {
  return app.id === "T5"
    ? { ...app, to: firstReadyTarget(router, [app.to, "/my-lab"], app.to) }
    : app;
}

/** 단말기 화면은 아직 없으면 "준비 중"으로 남기고, 단말기 밖 바로가기는 갈 수 있을 때만 보인다. */
function toEntries(apps: readonly TerminalApp[]): AppEntry[] {
  return apps
    .map(resolveApp)
    .map((app) => ({
      app,
      ready: !isPlaceholderTarget(router, app.to),
      testid: APP_TESTIDS[app.id] ?? `terminal-app-${app.id}`,
    }))
    .filter((entry) => entry.ready || entry.app.id in APP_TESTIDS);
}

const homeEntries = computed(() => toEntries(HOME_APPS));
const dockEntries = computed(() => toEntries(DOCK_APPS));
const homeReady = computed(() => !isPlaceholderTarget(router, HOME_PATH));

const CLOCK = new Intl.DateTimeFormat("ko-KR", {
  hour: "numeric",
  minute: "2-digit",
  hourCycle: "h23",
});
const now = ref(new Date());
const clock = computed(() => CLOCK.format(now.value));
let clockTimer: ReturnType<typeof setInterval> | null = null;

/** 앱은 누른 아이콘 자리에서 커지며 열린다. */
const appOrigin = ref("50% 60%");
function rememberOrigin(event: MouseEvent): void {
  const icon = (event.target as Element).closest(".home-app, a");
  const screen = screenRef.value?.getBoundingClientRect();
  if (!icon || !screen) return;
  const box = icon.getBoundingClientRect();
  appOrigin.value = `${box.left + box.width / 2 - screen.left}px ${box.top + box.height / 2 - screen.top}px`;
}

function closeTerminal(): void {
  void router.push("/campus");
}

function handleKeydown(event: KeyboardEvent): void {
  if (event.key !== "Escape" || event.isComposing || event.defaultPrevented) {
    return;
  }
  event.preventDefault();
  closeTerminal();
}

/**
 * 단말기 바깥의 빈 곳(지도 공백)을 누르면 닫는다. 링크와 버튼은 원래 하던 일을 한다.
 * 3D 건물을 누른 경우 그 이동이 나중에 일어나 이기도록 먼저(capture) 처리한다.
 */
function handleOutsideClick(event: MouseEvent): void {
  if (event.button !== 0 || !(event.target instanceof Element)) return;
  if (frameRef.value?.contains(event.target)) return;
  if (event.target.closest("a, button, input, select, textarea, label, dialog")) return;
  closeTerminal();
}

/** 앱을 열거나 홈으로 돌아오면 누른 요소가 가려지거나 사라지므로 포커스를 단말기로 되돌린다. */
watch(
  () => route.path,
  async () => {
    await nextTick();
    const frame = frameRef.value;
    const active = document.activeElement;
    if (!frame) return;
    const hidden = !isHome.value && homeRef.value?.contains(active);
    if (hidden || !active || active === document.body) frame.focus({ preventScroll: true });
  },
);

onMounted(() => {
  previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  frameRef.value?.focus({ preventScroll: true });
  window.addEventListener("keydown", handleKeydown);
  window.addEventListener("click", handleOutsideClick, true);
  clockTimer = setInterval(() => {
    now.value = new Date();
  }, CLOCK_TICK_MS);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown);
  window.removeEventListener("click", handleOutsideClick, true);
  if (clockTimer !== null) clearInterval(clockTimer);
  if (previousFocus && previousFocus.isConnected) {
    previousFocus.focus({ preventScroll: true });
  }
});
</script>

<template>
  <aside
    ref="frameRef"
    class="phone"
    role="dialog"
    aria-modal="true"
    aria-label="연구원 단말기"
    tabindex="-1"
    data-testid="terminal-frame"
  >
    <span class="phone__key phone__key--action" aria-hidden="true" />
    <span class="phone__key phone__key--up" aria-hidden="true" />
    <span class="phone__key phone__key--down" aria-hidden="true" />
    <span class="phone__key phone__key--power" aria-hidden="true" />

    <div class="phone__body">
      <div ref="screenRef" class="phone__screen ios-screen">
        <div class="phone__status" :class="{ 'phone__status--home': isHome }" aria-hidden="true">
          <span class="phone__clock">{{ clock }}</span>
          <span class="phone__island" />
          <svg class="phone__signals" viewBox="0 0 70 14">
            <path d="M0 9h3v4H0ZM5 6.500h3V13H5ZM10 3.500h3V13h-3ZM15 1h3v12h-3Z" />
            <!-- 바깥 곡선이 그림 칸을 넘지 않게 막대와 같은 높이로 줄인다. -->
            <path
              transform="translate(6.5 2.6) scale(0.8)"
              d="M32.500 13 29.700 10.200a4 4 0 0 1 5.600 0ZM27.300 7.800a7.400 7.400 0 0 1 10.400 0l1.700-1.700a9.800 9.800 0 0 0-13.800 0ZM23.200 3.700a13.200 13.200 0 0 1 18.600 0L43 2.300a15 15 0 0 0-21 0Z"
            />
            <path
              fill-rule="evenodd"
              d="M49.500 1h15A2.500 2.500 0 0 1 67 3.500v7a2.500 2.500 0 0 1-2.500 2.500h-15a2.500 2.500 0 0 1-2.500-2.500v-7A2.500 2.500 0 0 1 49.500 1Zm0 1.200a1.300 1.300 0 0 0-1.300 1.300v7a1.300 1.300 0 0 0 1.300 1.300h15a1.300 1.300 0 0 0 1.300-1.300v-7a1.300 1.300 0 0 0-1.300-1.300ZM49.700 3.500h14.600v7H49.700ZM68 5.200c1.100.3 1.100 3.300 0 3.600Z"
            />
          </svg>
        </div>

        <div
          ref="homeRef"
          class="phone__home"
          :inert="isHome ? undefined : true"
          @click.capture="rememberOrigin"
        >
          <div class="phone__pages">
            <RouterView v-if="isHome" v-slot="{ Component }">
              <component :is="Component" @assignments="assignmentBadge = $event" />
            </RouterView>
            <nav class="phone__grid" aria-label="앱">
              <HomeAppIcon v-for="entry in homeEntries" :key="entry.app.id" v-bind="entry" />
            </nav>
          </div>
          <nav class="phone__dock" aria-label="자주 쓰는 앱" data-testid="terminal-tabs">
            <HomeAppIcon
              v-for="entry in dockEntries"
              :key="entry.app.id"
              v-bind="entry"
              :badge="entry.app.id === 'T3' ? assignmentBadge : 0"
            />
          </nav>
        </div>

        <Transition name="phone-app">
          <div v-if="!isHome" class="phone__app" :style="{ transformOrigin: appOrigin }">
            <header class="phone__nav">
              <RouterLink v-if="homeReady" :to="HOME_PATH" class="phone__back">
                <svg viewBox="0 0 12 20" aria-hidden="true"><path d="M10 2 2 10l8 8" /></svg>
                홈
              </RouterLink>
            </header>
            <div class="phone__content">
              <RouterView />
            </div>
          </div>
        </Transition>

        <component
          :is="homeReady ? RouterLink : 'span'"
          :to="homeReady ? HOME_PATH : undefined"
          class="phone__indicator"
          :class="{ 'phone__indicator--home': isHome }"
          :role="homeReady ? undefined : 'link'"
          :aria-disabled="homeReady ? undefined : 'true'"
          :aria-label="homeReady ? '홈 화면' : '홈 화면 (준비 중)'"
          data-testid="terminal-tab-T1"
        />
      </div>
    </div>

    <button
      type="button"
      class="phone__close"
      aria-label="단말기 닫기"
      data-testid="terminal-close"
      @click="closeTerminal"
    >
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
    </button>
  </aside>
</template>

<style scoped>
.phone {
  position: fixed;
  inset: 0;
  z-index: 1040;
  outline: none;
}

.phone__key {
  display: none;
}

.phone__body {
  height: 100%;
}

.phone__screen {
  position: relative;
  height: 100%;
  overflow: clip;
  background-color: var(--ios-bg);
  isolation: isolate;
}

.phone__status {
  display: none;
}

/* 홈 화면 */
.phone__home {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  padding-top: 3.5rem;
  background: var(--ios-wallpaper);
}

.phone__pages {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 1.25rem;
  min-height: 0;
  padding: 0.5rem 1.25rem 1rem;
  overflow-y: auto;
  scrollbar-width: none;
}

.phone__grid,
.phone__dock {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
}

.phone__grid {
  row-gap: 1rem;
}

.phone__dock {
  flex-shrink: 0;
  margin: 0 0.75rem calc(1.9rem + env(safe-area-inset-bottom));
  padding: 0.8rem 0.5rem 0.6rem;
  background-color: var(--ios-dock);
  border-radius: 2rem;
  backdrop-filter: blur(24px) saturate(1.5);
}

/* 앱 화면 */
.phone__app {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: flex;
  flex-direction: column;
  /* hidden이면 안쪽 이동이 이 칸까지 밀어 올려 위쪽 버튼이 사라진다. */
  overflow: clip;
  background-color: var(--ios-bg);
}

.phone__nav {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  min-height: var(--touch-min);
  padding: 0 0.5rem;
}

.phone__back {
  display: inline-flex;
  gap: 0.35rem;
  align-items: center;
  min-height: var(--touch-min);
  padding: 0 0.5rem;
  color: var(--ios-tint);
  font-size: 1.0625rem;
  text-decoration: none;
}

.phone__back svg {
  height: 1.15rem;
  fill: none;
  stroke: currentcolor;
  stroke-width: 2.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.phone__content {
  flex: 1 1 auto;
  min-height: 0;
  padding: 0.25rem 1rem calc(1.75rem + env(safe-area-inset-bottom));
  overflow-y: auto;
  scrollbar-width: thin;
}

/* 아래쪽 막대: 누르면 홈으로 간다. */
.phone__indicator {
  position: absolute;
  bottom: env(safe-area-inset-bottom);
  left: 50%;
  z-index: 3;
  width: 9rem;
  height: 1.6rem;
  transform: translateX(-50%);
}

.phone__indicator::after {
  position: absolute;
  right: 0;
  bottom: 0.5rem;
  left: 0;
  height: 5px;
  background-color: var(--ios-label);
  border-radius: 999px;
  content: "";
}

.phone__indicator--home::after {
  background-color: var(--ios-on-tint);
}

.phone__close {
  position: absolute;
  top: 0.3rem;
  right: 0.5rem;
  z-index: 4;
  display: grid;
  place-items: center;
  width: var(--touch-min);
  height: var(--touch-min);
  color: var(--color-ink-strong);
  background-color: var(--panel-bg);
  border: 1px solid var(--panel-border);
  border-radius: 50%;
}

.phone__close svg {
  width: 1.15rem;
  fill: none;
  stroke: currentcolor;
  stroke-width: 2.4;
  stroke-linecap: round;
}

.phone-app-enter-active,
.phone-app-leave-active {
  transition:
    transform 320ms cubic-bezier(0.2, 0.9, 0.25, 1),
    border-radius 320ms ease,
    opacity 180ms ease;
}

.phone-app-enter-from,
.phone-app-leave-to {
  border-radius: 5rem;
  opacity: 0;
  transform: scale(0.18);
}

@media (min-width: 768px) {
  .phone {
    --phone-tilt: 7deg;
    inset: auto 2rem 1.5rem auto;
    width: 24.5rem;
    height: min(51rem, calc(100dvh - 3rem));
  }

  .phone__body {
    padding: 4px;
    background: var(--phone-body);
    border-radius: 3.5rem;
    box-shadow: var(--phone-shadow);
  }

  .phone__screen {
    border: 9px solid var(--phone-rim);
    border-radius: 3.25rem;
  }

  .phone__key {
    position: absolute;
    left: -3px;
    display: block;
    width: 4px;
    background-color: var(--phone-key);
    border-radius: 2px 0 0 2px;
  }

  .phone__key--action {
    top: 7rem;
    height: 1.8rem;
  }

  .phone__key--up {
    top: 10.5rem;
    height: 3.6rem;
  }

  .phone__key--down {
    top: 15rem;
    height: 3.6rem;
  }

  .phone__key--power {
    top: 12rem;
    right: -3px;
    left: auto;
    height: 5.5rem;
    border-radius: 0 2px 2px 0;
  }

  .phone__status {
    position: absolute;
    top: 0;
    right: 0;
    left: 0;
    z-index: 3;
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
    padding: 0.7rem 1.4rem 0 1.9rem;
    pointer-events: none;
  }

  .phone__status--home {
    color: var(--ios-on-tint);
  }

  .phone__clock {
    font-size: 1rem;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }

  .phone__island {
    width: 7rem;
    height: 2rem;
    background-color: var(--ios-island);
    border-radius: 999px;
  }

  .phone__signals {
    justify-self: end;
    width: 4.4rem;
    fill: currentcolor;
  }

  .phone__home {
    padding-top: 3.25rem;
  }

  .phone__app {
    padding-top: 2.9rem;
  }

  /* 닫기 버튼은 화면을 가리지 않게 휴대폰 바깥 왼쪽에 둔다. */
  .phone__close {
    top: 1.5rem;
    right: calc(100% + 0.9rem);
    backdrop-filter: blur(12px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .phone-app-enter-active,
  .phone-app-leave-active {
    transition: none;
  }
}
</style>
