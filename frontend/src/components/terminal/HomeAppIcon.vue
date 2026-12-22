<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { TerminalApp } from "./terminalApps";

/** 단말기 홈 화면의 앱 아이콘. 아직 만들지 않은 화면은 링크 대신 "준비 중"으로 그린다. */
const props = withDefaults(
  defineProps<{ app: TerminalApp; ready: boolean; testid: string; badge?: number }>(),
  { badge: 0 },
);

const badgeText = computed(() => (props.badge > 99 ? "99+" : String(props.badge)));
const label = computed(() => {
  if (!props.ready) return `${props.app.label} (준비 중)`;
  return props.badge > 0 ? `${props.app.label}, 새 항목 ${badgeText.value}개` : props.app.label;
});
</script>

<template>
  <component
    :is="ready ? RouterLink : 'span'"
    :to="ready ? app.to : undefined"
    class="home-app"
    :class="{ 'terminal-item--disabled': !ready }"
    :role="ready ? undefined : 'link'"
    :aria-disabled="ready ? undefined : 'true'"
    :aria-label="label"
    :data-ready="ready ? undefined : 'false'"
    :data-testid="testid"
  >
    <span class="home-app__tile" :style="{ background: app.tile, color: app.ink }">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="app.glyph" /></svg>
      <span v-if="!ready" class="home-app__soon" aria-hidden="true">준비 중</span>
      <span v-if="ready && badge > 0" class="home-app__badge" aria-hidden="true">
        {{ badgeText }}
      </span>
    </span>
    <span class="home-app__label" aria-hidden="true">{{ app.label }}</span>
  </component>
</template>

<style scoped>
.home-app {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  align-items: center;
  min-width: 0;
  color: var(--ios-on-tint);
  text-decoration: none;
  border-radius: 16px;
}

.home-app__tile {
  position: relative;
  display: grid;
  place-items: center;
  width: 3.75rem;
  height: 3.75rem;
  color: var(--ios-on-tint);
  border-radius: 23%;
  transition: filter 120ms ease;
}

.home-app:active .home-app__tile {
  filter: brightness(0.75);
}

.home-app__tile svg {
  width: 62%;
  fill: none;
  stroke: currentcolor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.home-app__label {
  max-width: 100%;
  overflow: hidden;
  color: var(--ios-home-label);
  font-size: 0.75rem;
  font-weight: 500;
  line-height: 1.2;
  white-space: nowrap;
  text-shadow: var(--ios-home-label-shadow);
}

.home-app__soon {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  color: white;
  font-size: 0.6875rem;
  font-weight: 700;
  line-height: 1.25rem;
  text-align: center;
  background-color: color-mix(in srgb, black 72%, transparent);
  border-radius: 0 0 0.85rem 0.85rem;
}

.home-app__badge {
  position: absolute;
  top: -0.4rem;
  right: -0.4rem;
  min-width: 1.375rem;
  padding: 0 0.35rem;
  color: var(--ios-on-tint);
  font-size: 0.8125rem;
  font-weight: 600;
  line-height: 1.375rem;
  text-align: center;
  background-color: var(--ios-red);
  border-radius: 999px;
}

.terminal-item--disabled {
  cursor: not-allowed;
  user-select: none;
}

.terminal-item--disabled svg {
  margin-bottom: 0.7rem;
  opacity: 0.55;
}
</style>
