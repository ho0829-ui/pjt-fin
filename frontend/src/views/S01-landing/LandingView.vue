<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { normalizeApiError } from "@/api/errors";
import { getGoldenBellEvents, type GbEvent } from "@/api/goldenBell";
import aerialUrl from "@/assets/campus/aerial-v1.webp";
import { useAuthStore } from "@/stores/auth";
import { buildingColorVar } from "@/styles/tokens";
import {
  GOLDEN_BELL_POLL_INTERVAL_MS,
  goldenBellBannerKey,
  pickGoldenBellBanner,
} from "@/views/S10-campus-map/goldenBellBanner";
import GoldenBellBanner from "@/views/S10-campus-map/GoldenBellBanner.vue";

import { LANDING_FEATURES, SERVICE_NAME, SERVICE_TAGLINE } from "./landingContent";

const auth = useAuthStore();

const goldenBellEvents = ref<GbEvent[]>([]);
const dismissedBannerKeys = ref<ReadonlySet<string>>(new Set());

let gbAbort: AbortController | null = null;
let pollTimer: ReturnType<typeof setInterval> | null = null;

const activeBanner = computed(() => {
  const banner = pickGoldenBellBanner(goldenBellEvents.value);
  if (!banner || dismissedBannerKeys.value.has(goldenBellBannerKey(banner))) return null;
  return banner;
});

const heroStyle = { "--s01-aerial": `url(${aerialUrl})` };

function featureStyle(accent: (typeof LANDING_FEATURES)[number]["accent"]) {
  return { "--s01-accent": buildingColorVar(accent) };
}

async function loadGoldenBell(): Promise<void> {
  gbAbort?.abort();
  gbAbort = new AbortController();
  try {
    goldenBellEvents.value = await getGoldenBellEvents(gbAbort.signal);
  } catch (err) {
    if (normalizeApiError(err).code === "CANCELED") return;
    // 골든벨 조회가 실패하면 배너만 숨기고 첫 화면은 그대로 보여 준다.
    goldenBellEvents.value = [];
  }
}

function stopPolling(): void {
  if (pollTimer !== null) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function startPolling(): void {
  stopPolling();
  if (document.hidden) return;
  pollTimer = setInterval(() => {
    if (!document.hidden) void loadGoldenBell();
  }, GOLDEN_BELL_POLL_INTERVAL_MS);
}

function handleVisibilityChange(): void {
  if (document.hidden) {
    stopPolling();
  } else {
    void loadGoldenBell();
    startPolling();
  }
}

function dismissBanner(): void {
  const banner = activeBanner.value;
  if (!banner) return;
  dismissedBannerKeys.value = new Set([...dismissedBannerKeys.value, goldenBellBannerKey(banner)]);
}

onMounted(() => {
  void loadGoldenBell();
  startPolling();
  document.addEventListener("visibilitychange", handleVisibilityChange);
});

onBeforeUnmount(() => {
  stopPolling();
  document.removeEventListener("visibilitychange", handleVisibilityChange);
  gbAbort?.abort();
});
</script>

<template>
  <div class="s01 d-flex flex-column flex-grow-1" data-testid="view-s01">
    <section class="s01-hero" :style="heroStyle" aria-labelledby="s01-title">
      <div class="container-xl s01-hero__inner d-flex flex-column justify-content-end gap-3">
        <p class="s01-hero__eyebrow small fw-semibold mb-0" data-testid="s01-eyebrow">
          <span class="s01-hero__dot" aria-hidden="true" />
          AI 기반 인터랙티브 CS 실험 캠퍼스
        </p>
        <h1 id="s01-title" class="s01-hero__title mb-0" data-testid="s01-service-name">
          {{ SERVICE_NAME }}
        </h1>
        <p class="s01-hero__tagline mb-0" data-testid="s01-tagline">{{ SERVICE_TAGLINE }}</p>

        <div class="d-flex flex-wrap gap-2 mt-2" data-testid="s01-actions">
          <!--
            세션 복구가 끝나기 전에는 두 버튼 모두 같은 크기의 숨은 자리만 둔다.
            "캠퍼스 둘러보기" → "캠퍼스로 가기"로 문구가 바뀌며 깜빡이지 않게 한다.
          -->
          <template v-if="!auth.initialized">
            <span
              class="btn btn-lg s01-cta touch-btn invisible"
              aria-hidden="true"
              data-testid="s01-cta-placeholder"
            >
              캠퍼스 둘러보기
            </span>
            <span
              class="btn btn-lg btn-outline-light touch-btn invisible"
              aria-hidden="true"
              data-testid="s01-auth-placeholder"
            >
              로그인
            </span>
          </template>
          <template v-else-if="auth.isAuthenticated">
            <RouterLink
              to="/campus"
              class="btn btn-lg s01-cta touch-btn"
              data-testid="s01-go-campus"
            >
              캠퍼스로 가기
            </RouterLink>
          </template>
          <template v-else>
            <RouterLink to="/campus" class="btn btn-lg s01-cta touch-btn" data-testid="s01-explore">
              캠퍼스 둘러보기
            </RouterLink>
            <RouterLink
              to="/login"
              class="btn btn-lg btn-outline-light touch-btn s01-login"
              data-testid="s01-login"
            >
              로그인
            </RouterLink>
          </template>
        </div>
      </div>
    </section>

    <div class="container-xl d-flex flex-column gap-4 py-4 py-md-5">
      <GoldenBellBanner v-if="activeBanner" :banner="activeBanner" @dismiss="dismissBanner" />

      <section aria-labelledby="s01-features-title" data-testid="s01-features">
        <h2 id="s01-features-title" class="h4 text-ink-strong mb-3">연구원이 하는 일</h2>
        <ul class="row g-3 list-unstyled mb-0">
          <li
            v-for="feature in LANDING_FEATURES"
            :key="feature.key"
            class="col-12 col-sm-6 col-lg-3"
          >
            <article
              class="s01-feature h-100 p-3 p-md-4 d-flex flex-column gap-2"
              :style="featureStyle(feature.accent)"
              :aria-labelledby="`s01-feature-${feature.key}-title`"
              :data-testid="`s01-feature-${feature.key}`"
            >
              <span class="s01-feature__bar" aria-hidden="true" />
              <h3 :id="`s01-feature-${feature.key}-title`" class="h6 mb-0 text-ink-strong">
                {{ feature.title }}
              </h3>
              <p class="small text-ink mb-0 flex-grow-1">{{ feature.description }}</p>
              <RouterLink
                v-if="feature.to"
                :to="feature.to"
                class="s01-feature__link small fw-semibold align-self-start"
                :data-testid="`s01-feature-link-${feature.key}`"
              >
                {{ feature.linkLabel }} →
              </RouterLink>
            </article>
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>

<style scoped>
.s01 {
  background-color: var(--color-base);
}

.s01-hero {
  position: relative;
  min-height: min(78vh, 680px);
  background-image:
    linear-gradient(
      180deg,
      color-mix(in srgb, var(--color-base) 35%, transparent) 0%,
      color-mix(in srgb, var(--color-base) 55%, transparent) 45%,
      var(--color-base) 100%
    ),
    var(--s01-aerial);
  background-size: cover;
  background-position: center;
  display: flex;
}

.s01-hero__inner {
  padding-top: 4rem;
  padding-bottom: 3rem;
}

/* 조감도의 밝은 부분 위에서도 대비가 4.5 이상이 되도록 어두운 바탕을 깐다. */
.s01-hero__eyebrow {
  color: var(--color-ink-strong);
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 0.5rem;
  padding: 0.25rem 0.75rem;
  border-radius: 999px;
  background-color: color-mix(in srgb, var(--color-base) 80%, transparent);
}

.s01-hero__dot {
  width: 0.6rem;
  height: 0.6rem;
  border-radius: 50%;
  background-color: var(--color-live);
}

.s01-hero__title {
  font-family: var(--font-heading);
  font-weight: 700;
  font-size: clamp(2.25rem, 6vw, 4rem);
  line-height: 1.1;
  color: var(--color-ink-strong);
}

.s01-hero__tagline {
  max-width: 36rem;
  font-size: clamp(1.05rem, 2.4vw, 1.3rem);
  color: var(--color-ink-strong);
  word-break: keep-all;
}

.s01-cta {
  background-color: var(--color-building-hall);
  border-color: var(--color-building-hall);
  color: var(--color-base);
  font-weight: 700;
}

.s01-cta:hover,
.s01-cta:focus-visible {
  color: var(--color-base);
  opacity: 0.9;
}

.s01-login {
  background-color: color-mix(in srgb, var(--color-base) 55%, transparent);
}

.s01-feature {
  position: relative;
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
  overflow: hidden;
}

.s01-feature__bar {
  position: absolute;
  inset: 0 0 auto 0;
  height: 3px;
  background-color: var(--s01-accent);
}

.s01-feature h3 {
  word-break: keep-all;
}

.s01-feature p {
  word-break: keep-all;
}

.s01-feature__link {
  color: var(--color-ink-strong);
  min-height: var(--touch-min);
  display: inline-flex;
  align-items: center;
}

.touch-btn {
  min-height: var(--touch-min);
  display: inline-flex;
  align-items: center;
}
</style>
