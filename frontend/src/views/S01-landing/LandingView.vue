<script setup lang="ts">
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { normalizeApiError } from "@/api/errors";
import { getGoldenBellEvents, type GbEvent } from "@/api/goldenBell";
import BuildingScene from "@/components/BuildingScene.vue";
import ServiceLogo from "@/components/ServiceLogo.vue";
import { useAuthStore } from "@/stores/auth";
import { useDemoStore } from "@/stores/demo";
import { buildingColorVar } from "@/styles/tokens";
import {
  GOLDEN_BELL_POLL_INTERVAL_MS,
  goldenBellBannerKey,
  pickGoldenBellBanner,
} from "@/views/S10-campus-map/goldenBellBanner";
import GoldenBellBanner from "@/views/S10-campus-map/GoldenBellBanner.vue";

import {
  canPlayIntro,
  type IntroOutcome,
  markIntroAutoPlayed,
  shouldAutoPlayIntro,
} from "./intro/introGate";
import { LANDING_FEATURES, SERVICE_TAGLINE } from "./landingContent";

const LandingIntro = defineAsyncComponent(() => import("./intro/LandingIntro.vue"));

const auth = useAuthStore();

const introAvailable = canPlayIntro();
// 발표 화면에서는 첫 장면을 넘길 때 튼다.
const introOpen = ref(!useDemoStore().active && shouldAutoPlayIntro());
/** 버튼으로 직접 튼 것인지. 이때만 못 튼 까닭을 알려 준다. */
const introRequested = ref(false);
const introProblem = ref<string | null>(null);
if (introOpen.value) markIntroAutoPlayed();

const INTRO_PROBLEMS: Record<Exclude<IntroOutcome, "ended">, string> = {
  unsupported:
    "이 브라우저에서는 3D를 그릴 수 없어 인트로를 틀지 못했어요. 브라우저 설정에서 그래픽 가속을 켜고 다시 열어 주세요.",
  interrupted: "인트로를 불러오지 못했어요. 잠시 뒤 다시 눌러 주세요.",
};

function replayIntro(): void {
  introProblem.value = null;
  introRequested.value = true;
  introOpen.value = true;
}

function closeIntro(outcome: IntroOutcome): void {
  introOpen.value = false;
  if (introRequested.value && outcome !== "ended") introProblem.value = INTRO_PROBLEMS[outcome];
}

const goldenBellEvents = ref<GbEvent[]>([]);
const dismissedBannerKeys = ref<ReadonlySet<string>>(new Set());

let gbAbort: AbortController | null = null;
let pollTimer: ReturnType<typeof setInterval> | null = null;

const activeBanner = computed(() => {
  const banner = pickGoldenBellBanner(goldenBellEvents.value);
  if (!banner || dismissedBannerKeys.value.has(goldenBellBannerKey(banner))) return null;
  return banner;
});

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
    <LandingIntro v-if="introOpen" :requested="introRequested" @done="closeIntro" />
    <section class="s01-hero" aria-labelledby="s01-title">
      <div class="s01-hero__inner page-body d-flex flex-column gap-3">
        <p class="s01-hero__eyebrow small fw-semibold mb-0" data-testid="s01-eyebrow">
          <span class="s01-hero__dot" aria-hidden="true" />
          AI 기반 인터랙티브 CS 실험 캠퍼스
        </p>
        <h1 id="s01-title" class="s01-hero__title mb-0" data-testid="s01-service-name">
          <ServiceLogo class="s01-hero__logo" />
        </h1>
        <p class="s01-hero__tagline mb-0" data-testid="s01-tagline">{{ SERVICE_TAGLINE }}</p>

        <div class="s01-hero__actions d-flex flex-wrap gap-2 mt-2" data-testid="s01-actions">
          <!--
            캠퍼스 링크는 로그인 여부와 상관없이 같으므로 세션 복구를 기다리지 않고 같은 문구로 둔다.
            로그인 버튼만 복구가 끝날 때까지 같은 크기의 숨은 자리로 둔다(떴다 사라지지 않게).
          -->
          <RouterLink to="/campus" class="btn btn-lg s01-cta touch-btn" data-testid="s01-go-campus">
            캠퍼스로 가기
          </RouterLink>
          <span
            v-if="!auth.initialized"
            class="btn btn-lg btn-outline-light touch-btn invisible"
            aria-hidden="true"
            data-testid="s01-auth-placeholder"
          >
            로그인
          </span>
          <RouterLink
            v-else-if="!auth.isAuthenticated"
            to="/login"
            class="btn btn-lg btn-outline-light touch-btn s01-login"
            data-testid="s01-login"
          >
            로그인
          </RouterLink>
          <button
            v-if="introAvailable"
            type="button"
            class="btn btn-lg btn-outline-light touch-btn s01-login"
            data-testid="s01-intro-replay"
            @click="replayIntro"
          >
            ▶ 인트로 보기
          </button>
        </div>
        <p
          v-if="introProblem"
          class="s01-hero__notice mb-0"
          role="alert"
          data-testid="s01-intro-problem"
        >
          {{ introProblem }}
        </p>
      </div>
    </section>

    <div class="page-body d-flex flex-column gap-4">
      <GoldenBellBanner v-if="activeBanner" :banner="activeBanner" @dismiss="dismissBanner" />

      <section aria-labelledby="s01-features-title" data-testid="s01-features">
        <h2 id="s01-features-title" class="section-title mb-3">연구원이 하는 일</h2>
        <ul class="row g-3 list-unstyled mb-0">
          <li
            v-for="feature in LANDING_FEATURES"
            :key="feature.key"
            class="col-12 col-sm-6 col-lg-3"
          >
            <article
              class="s01-feature"
              :style="featureStyle(feature.accent)"
              :aria-labelledby="`s01-feature-${feature.key}-title`"
              :data-testid="`s01-feature-${feature.key}`"
            >
              <div class="s01-feature__picture">
                <BuildingScene :place="feature.accent" variant="card" />
              </div>
              <div class="s01-feature__body">
                <h3 :id="`s01-feature-${feature.key}-title`" class="feed__title">
                  {{ feature.title }}
                </h3>
                <p class="text-ink mb-0 flex-grow-1">{{ feature.description }}</p>
                <RouterLink
                  v-if="feature.to"
                  :to="feature.to"
                  class="s01-feature__link stretched-link"
                  :data-testid="`s01-feature-link-${feature.key}`"
                >
                  {{ feature.linkLabel }}
                </RouterLink>
              </div>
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
  /* 아래 소개 카드가 첫 화면에 함께 보일 만큼만 남긴다. */
  min-height: max(30rem, calc(100dvh - 24rem));
  background-image:
    radial-gradient(
      ellipse 58% 62% at 50% 50%,
      color-mix(in srgb, var(--color-base) 90%, transparent) 0%,
      color-mix(in srgb, var(--color-base) 78%, transparent) 48%,
      transparent 100%
    ),
    var(--campus-poster);
  background-size: cover;
  background-position: center;
  display: flex;
}

/* 좁은 화면에서는 글자가 폭을 다 쓰므로 아래쪽을 덮는다. */
@media (max-width: 767.98px) {
  .s01-hero {
    background-image:
      linear-gradient(
        0deg,
        color-mix(in srgb, var(--color-base) 96%, transparent) 0%,
        color-mix(in srgb, var(--color-base) 88%, transparent) 42%,
        transparent 66%
      ),
      var(--campus-poster);
  }
}

.s01-hero__inner {
  justify-content: flex-end;
  padding-top: 4rem;
  padding-bottom: 3rem;
}

/* 넓은 화면에서는 인트로의 로고가 있던 가운데에서 이어진다. */
@media (min-width: 768px) {
  .s01-hero__inner {
    align-items: center;
    justify-content: center;
    padding-bottom: 4rem;
    text-align: center;
  }

  .s01-hero__inner .s01-hero__eyebrow,
  .s01-hero__inner .s01-hero__notice {
    align-self: center;
  }

  .s01-hero__inner .s01-hero__title {
    font-size: clamp(4rem, 8vw, 7rem);
  }

  .s01-hero__inner .s01-hero__tagline {
    font-size: clamp(1.3rem, 2vw, 1.75rem);
  }

  .s01-hero__actions {
    justify-content: center;
  }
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

/* 캠퍼스 그림 위라서 글자색을 진하게 쓴다. */
.s01-hero__title .s01-hero__logo {
  color: var(--color-ink-strong);
}

.s01-hero__tagline {
  max-width: 36rem;
  font-size: clamp(1.05rem, 2.4vw, 1.3rem);
  color: var(--color-ink-strong);
  word-break: keep-all;
}

.s01-hero__notice {
  align-self: flex-start;
  max-width: 36rem;
  padding: 0.5rem 0.875rem;
  color: var(--color-ink-strong);
  word-break: keep-all;
  background-color: color-mix(in srgb, var(--color-base) 85%, transparent);
  border-radius: 0.75rem;
}

.s01-cta {
  background-color: var(--color-building-hall);
  border-color: var(--color-building-hall);
  color: var(--color-on-accent);
  font-weight: 700;
}

.s01-cta:hover,
.s01-cta:focus-visible {
  color: var(--color-on-accent);
  opacity: 0.9;
}

.s01-login {
  background-color: color-mix(in srgb, var(--color-base) 55%, transparent);
}

.s01-feature {
  position: relative;
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
  word-break: keep-all;
  background-color: var(--color-card);
  border-radius: 1.5rem;
  box-shadow: var(--card-shadow);
}

.s01-feature__picture {
  height: 11rem;
}

.s01-feature__body {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 0.5rem;
  padding: 1.25rem;
}

.s01-feature__body p {
  font-size: 0.9375rem;
}

.s01-feature__link {
  display: grid;
  place-items: center;
  min-height: var(--touch-min);
  margin-top: 0.5rem;
  color: var(--color-ink-strong);
  font-weight: 700;
  text-decoration: none;
  background-color: color-mix(in srgb, var(--s01-accent) 20%, transparent);
  border-radius: 0.875rem;
}

.s01-feature__link:hover {
  color: var(--color-on-accent);
  background-color: var(--s01-accent);
}

.touch-btn {
  min-height: var(--touch-min);
  display: inline-flex;
  align-items: center;
}
</style>
