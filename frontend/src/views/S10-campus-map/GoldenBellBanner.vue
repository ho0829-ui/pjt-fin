<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { placeholderCheckFor } from "@/router/readiness";

import { GOLDEN_BELL_SCREEN_NOT_READY, type GoldenBellBannerModel } from "./goldenBellBanner";

interface Props {
  banner: GoldenBellBannerModel;
}

const props = defineProps<Props>();
const isPlaceholder = placeholderCheckFor(useRouter());

/** 진행 중 배너의 입장 화면(G1)이 아직 자리표시면 입장 버튼 대신 안내만 보인다. */
const canEnter = computed(() => props.banner.kind === "live" && !isPlaceholder(props.banner.to));

const emit = defineEmits<{
  dismiss: [];
}>();
</script>

<template>
  <aside
    class="gb-banner panel px-3 py-2 d-flex flex-wrap align-items-center justify-content-between gap-2"
    :class="`gb-banner--${banner.kind}`"
    role="region"
    aria-label="골든벨 안내"
    data-testid="golden-bell-banner"
    :data-kind="banner.kind"
  >
    <div class="d-flex align-items-center gap-2 flex-grow-1 min-w-0">
      <span
        class="gb-banner__dot"
        :class="banner.kind === 'live' ? 'gb-banner__dot--live' : 'gb-banner__dot--scheduled'"
        aria-hidden="true"
      />
      <p v-if="banner.kind === 'live'" class="mb-0 small fw-semibold text-ink-strong">
        골든벨 진행 중 · {{ banner.event.title }} · 참가 {{ banner.event.participant_count }}명
      </p>
      <p v-else-if="banner.kind === 'starting'" class="mb-0 small fw-semibold text-ink-strong">
        골든벨 곧 시작 · {{ banner.event.title }}
      </p>
      <p v-else class="mb-0 small fw-semibold text-ink-strong">
        골든벨 {{ banner.kstTime }} 시작 예정 · {{ banner.event.title }}
      </p>
    </div>

    <div class="d-flex align-items-center gap-2">
      <span
        v-if="banner.kind === 'live' && !canEnter"
        class="small text-ink-muted"
        data-testid="golden-bell-not-ready"
      >
        {{ GOLDEN_BELL_SCREEN_NOT_READY }}
      </span>
      <RouterLink
        v-else-if="banner.kind === 'live'"
        :to="banner.to"
        class="btn btn-sm gb-banner__cta px-3"
        data-testid="golden-bell-enter"
      >
        입장하기
      </RouterLink>
      <button
        type="button"
        class="btn btn-outline-light btn-sm px-2"
        aria-label="골든벨 배너 닫기"
        data-testid="golden-bell-banner-close"
        @click="emit('dismiss')"
      >
        닫기
      </button>
    </div>
  </aside>
</template>

<style scoped>
.gb-banner {
  border-color: var(--color-building-hall);
  background-color: var(--panel-bg);
}

.gb-banner--live,
.gb-banner--starting {
  border-width: 1.5px;
}

.gb-banner__dot {
  width: 0.6rem;
  height: 0.6rem;
  border-radius: 50%;
  flex-shrink: 0;
}

.gb-banner__dot--live {
  background-color: var(--color-live);
  animation: gb-live-pulse 1.5s ease-in-out infinite;
}

.gb-banner__dot--scheduled {
  background-color: var(--color-building-hall);
}

.gb-banner__cta {
  background-color: var(--color-building-hall);
  border-color: var(--color-building-hall);
  color: var(--color-base);
  font-weight: 700;
}

.gb-banner__cta:hover {
  opacity: 0.9;
  color: var(--color-base);
}

@keyframes gb-live-pulse {
  0%,
  100% {
    opacity: 0.55;
    transform: scale(0.95);
  }
  50% {
    opacity: 1;
    transform: scale(1.1);
  }
}

@media (prefers-reduced-motion: reduce) {
  .gb-banner__dot--live {
    animation: none;
  }
}
</style>
