<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, RouterView, useRoute, useRouter } from "vue-router";

import { firstReadyTarget, isPlaceholderTarget } from "@/router/readiness";

const router = useRouter();
const route = useRoute();
const frameRef = ref<HTMLElement | null>(null);
let previousFocus: HTMLElement | null = null;

const quickLinks = [
  { id: "T2", label: "조교", to: "/campus/terminal/ta" },
  { id: "T3", label: "과제", to: "/campus/terminal/assignments" },
] as const;

const bottomTabs = [
  { id: "T1", label: "홈", to: "/campus/terminal/home" },
  { id: "T4", label: "노선도", to: "/campus/terminal/metro" },
  { id: "T5", label: "내 연구실", to: "/campus/terminal/my-lab" },
  { id: "T6", label: "설정", to: "/campus/terminal/settings" },
] as const;

/** 아직 자리표시인 화면은 링크 대신 비활성 "준비 중" 항목으로 그린다. */
const quickLinkItems = computed(() =>
  quickLinks.map((link) => ({ ...link, ready: !isPlaceholderTarget(router, link.to) })),
);
/** 단말기 요약(T5)이 자리표시인 동안 "내 연구실" 탭은 전체 화면(S20)으로 보낸다. */
const MY_LAB_FALLBACK = "/my-lab";
const bottomTabItems = computed(() =>
  bottomTabs.map((tab) => {
    const target =
      tab.id === "T5"
        ? firstReadyTarget<string>(router, [tab.to, MY_LAB_FALLBACK], tab.to)
        : tab.to;
    return { ...tab, target, ready: !isPlaceholderTarget(router, target) };
  }),
);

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

onMounted(() => {
  previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  frameRef.value?.focus();
  window.addEventListener("keydown", handleKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleKeydown);
  if (previousFocus && previousFocus.isConnected) {
    previousFocus.focus({ preventScroll: true });
  }
});
</script>

<template>
  <aside
    ref="frameRef"
    class="terminal-frame d-flex flex-column"
    role="dialog"
    aria-modal="true"
    aria-label="연구원 단말기"
    tabindex="-1"
    data-testid="terminal-frame"
  >
    <header
      class="terminal-header d-flex align-items-center justify-content-between px-3 py-2 border-bottom border-line"
    >
      <div class="d-flex align-items-center gap-2">
        <span class="terminal-live-dot" aria-hidden="true" />
        <span class="fw-semibold small text-ink-strong">연구원 단말기</span>
      </div>
      <div class="d-flex align-items-center gap-1">
        <template v-for="link in quickLinkItems" :key="link.id">
          <RouterLink
            v-if="link.ready"
            :to="link.to"
            class="btn btn-sm btn-outline-secondary terminal-quick-link"
            :class="{ active: route.path === link.to }"
            :data-testid="`terminal-link-${link.id}`"
          >
            {{ link.label }}
          </RouterLink>
          <span
            v-else
            role="link"
            aria-disabled="true"
            class="btn btn-sm btn-outline-secondary terminal-quick-link terminal-item--disabled"
            :aria-label="`${link.label} (준비 중)`"
            :data-testid="`terminal-link-${link.id}`"
            data-ready="false"
          >
            {{ link.label }}
            <span class="terminal-soon" aria-hidden="true">준비 중</span>
          </span>
        </template>
        <button
          type="button"
          class="btn btn-sm btn-outline-secondary"
          aria-label="단말기 닫기"
          data-testid="terminal-close"
          @click="closeTerminal"
        >
          닫기
        </button>
      </div>
    </header>

    <div class="terminal-body flex-grow-1 overflow-auto p-3">
      <RouterView />
    </div>

    <nav
      class="terminal-tabs d-grid border-top border-line"
      aria-label="단말기 하단 탐색"
      data-testid="terminal-tabs"
    >
      <template v-for="tab in bottomTabItems" :key="tab.id">
        <RouterLink
          v-if="tab.ready"
          :to="tab.target"
          class="terminal-tab touch-target text-decoration-none small"
          :class="{ 'terminal-tab-active': route.path === tab.to }"
          :data-testid="`terminal-tab-${tab.id}`"
        >
          {{ tab.label }}
        </RouterLink>
        <span
          v-else
          role="link"
          aria-disabled="true"
          class="terminal-tab touch-target small terminal-item--disabled d-flex flex-column align-items-center justify-content-center"
          :class="{ 'terminal-tab-active': route.path === tab.to }"
          :aria-label="`${tab.label} (준비 중)`"
          :data-testid="`terminal-tab-${tab.id}`"
          data-ready="false"
        >
          <span aria-hidden="true">{{ tab.label }}</span>
          <span class="terminal-soon" aria-hidden="true">준비 중</span>
        </span>
      </template>
    </nav>
  </aside>
</template>

<style scoped>
.terminal-frame {
  position: fixed;
  inset: 0;
  z-index: 1040;
  background-color: var(--color-device);
  color: var(--color-ink-strong);
  overflow: hidden;
}

.terminal-live-dot {
  width: 8px;
  height: 8px;
  border-radius: 9999px;
  background-color: var(--color-live);
  display: inline-block;
}

.terminal-quick-link.active {
  background-color: var(--color-card);
  color: var(--color-ink-strong);
}

.terminal-tabs {
  grid-template-columns: repeat(4, 1fr);
  background-color: var(--color-card);
}

.terminal-tab {
  color: var(--color-ink-muted);
  padding: 0.5rem 0.25rem;
  text-align: center;
}

.terminal-item--disabled {
  opacity: 0.55;
  cursor: not-allowed;
  user-select: none;
}

.terminal-soon {
  display: block;
  font-size: 0.65rem;
  line-height: 1.1;
  color: var(--color-ink-subtle);
}

.terminal-quick-link .terminal-soon {
  display: inline;
  margin-left: 0.25rem;
}

.terminal-tab-active {
  color: var(--color-ink-strong);
  font-weight: 600;
}

@media (min-width: 768px) {
  .terminal-frame {
    inset: auto 1.5rem 1.5rem auto;
    width: 390px;
    height: min(740px, calc(100vh - 3rem));
    border: 4px solid var(--color-device-frame);
    border-radius: 24px;
  }
}
</style>
