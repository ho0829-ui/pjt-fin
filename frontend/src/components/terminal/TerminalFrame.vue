<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink, RouterView, useRoute, useRouter } from "vue-router";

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
        <RouterLink
          v-for="link in quickLinks"
          :key="link.id"
          :to="link.to"
          class="btn btn-sm btn-outline-secondary terminal-quick-link"
          :class="{ active: route.path === link.to }"
        >
          {{ link.label }}
        </RouterLink>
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
      <RouterLink
        v-for="tab in bottomTabs"
        :key="tab.id"
        :to="tab.to"
        class="terminal-tab touch-target text-decoration-none small"
        :class="{ 'terminal-tab-active': route.path === tab.to }"
      >
        {{ tab.label }}
      </RouterLink>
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
