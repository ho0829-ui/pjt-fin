<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { getTodayReviews, listAdvisorAssignments } from "@/api/advisor";
import { normalizeApiError } from "@/api/errors";
import { getGoldenBellEvents, type GbEvent } from "@/api/goldenBell";
import {
  getRecommendations,
  recordRecommendationClick,
  type RecommendationItem,
} from "@/api/recommendations";
import { useAuthStore } from "@/stores/auth";
import { BUILDING_SLUGS, buildingColorVar, type BuildingSlug } from "@/styles/tokens";
import {
  formatKstScheduleLabel,
  pickGoldenBellState,
} from "@/views/S10-campus-map/goldenBellBanner";

/** T1 단말기 홈의 위젯: 오늘의 추천(F1301), 오늘의 복습, 지도교수 과제, 골든벨 */
const emit = defineEmits<{
  /** 진행 중 과제 수. 과제 앱 아이콘의 빨간 숫자로 쓴다. */
  assignments: [count: number];
}>();

const RECOMMENDATION_COUNT = 3;
const ASSIGNMENT_PAGE = 50;

type LoadState = "loading" | "ready" | "error";

const auth = useAuthStore();
const abort = new AbortController();

const recState = ref<LoadState>("loading");
const recommendations = ref<RecommendationItem[]>([]);
const reviewState = ref<LoadState>("loading");
const reviewCount = ref(0);
const reviewName = ref("");
const taskState = ref<LoadState>("loading");
const taskCount = ref(0);
const taskMore = ref(false);
const taskName = ref("");
const events = ref<GbEvent[]>([]);
let sessionSeq = 0;

const loginTo = "/login?redirect=/campus/terminal/home";

const bell = computed(() => {
  const state = pickGoldenBellState(events.value);
  if (!state) return null;
  const when =
    state.kind === "live"
      ? "지금 진행 중"
      : state.kind === "starting"
        ? "곧 시작"
        : `${formatKstScheduleLabel(state.event.scheduled_at, Date.now())} 시작`;
  return { title: state.event.title, when };
});

interface CountWidget {
  id: string;
  title: string;
  state: LoadState;
  count: string;
  detail: string;
  retry: () => Promise<void>;
}

const countWidgets = computed<CountWidget[]>(() => [
  {
    id: "reviews",
    title: "오늘의 복습",
    state: reviewState.value,
    count: String(reviewCount.value),
    detail: reviewCount.value > 0 ? reviewName.value : "복습할 개념이 없어요",
    retry: loadReviews,
  },
  {
    id: "assignments",
    title: "지도교수 과제",
    state: taskState.value,
    count: taskMore.value ? `${taskCount.value}+` : String(taskCount.value),
    detail: taskCount.value > 0 ? taskName.value : "받은 과제가 없어요",
    retry: loadAssignments,
  },
]);

function accent(slug: string): string {
  const known = (BUILDING_SLUGS as readonly string[]).includes(slug);
  return buildingColorVar(known ? (slug as BuildingSlug) : "os");
}

async function loadRecommendations(): Promise<void> {
  const seq = sessionSeq;
  recState.value = "loading";
  try {
    const items = await getRecommendations({ context: "home", limit: RECOMMENDATION_COUNT });
    if (seq !== sessionSeq) return;
    recommendations.value = items;
    recState.value = "ready";
  } catch {
    if (seq === sessionSeq) recState.value = "error";
  }
}

async function loadReviews(): Promise<void> {
  const seq = sessionSeq;
  reviewState.value = "loading";
  try {
    const today = await getTodayReviews(abort.signal);
    if (seq !== sessionSeq) return;
    reviewCount.value = today.total;
    reviewName.value = today.reviews[0]?.concept_name ?? "";
    reviewState.value = "ready";
  } catch (err) {
    if (seq === sessionSeq && normalizeApiError(err).code !== "CANCELED") {
      reviewState.value = "error";
    }
  }
}

async function loadAssignments(): Promise<void> {
  const seq = sessionSeq;
  taskState.value = "loading";
  try {
    const page = await listAdvisorAssignments(
      { status: "assigned", limit: ASSIGNMENT_PAGE },
      abort.signal,
    );
    if (seq !== sessionSeq) return;
    taskCount.value = page.assignments.length;
    taskMore.value = page.nextCursor !== null;
    taskName.value = page.assignments[0]?.experiment_title ?? "";
    taskState.value = "ready";
    emit("assignments", taskCount.value);
  } catch (err) {
    if (seq === sessionSeq && normalizeApiError(err).code !== "CANCELED") {
      taskState.value = "error";
    }
  }
}

async function loadGoldenBell(): Promise<void> {
  try {
    events.value = await getGoldenBellEvents(abort.signal);
  } catch {
    // 골든벨을 못 불러오면 알림만 숨긴다.
    events.value = [];
  }
}

// --- 추천 카드 넘기기 ---
const recsRef = ref<HTMLElement | null>(null);
const recIndex = ref(0);
watch(recommendations, () => (recIndex.value = 0));

function recCards(): HTMLElement[] {
  return [...(recsRef.value?.children ?? [])] as HTMLElement[];
}

/** 밀어서 넘겨도 점이 따라오게, 지금 위치에서 가장 가까운 카드를 고른다. */
function syncRecIndex(): void {
  const cards = recCards();
  const start = cards[0]?.offsetLeft ?? 0;
  const left = recsRef.value?.scrollLeft ?? 0;
  const distances = cards.map((card) => Math.abs(card.offsetLeft - start - left));
  recIndex.value = Math.max(0, distances.indexOf(Math.min(...distances)));
}

/** 끝에서 더 넘기면 반대쪽 끝으로 돈다. */
function showRec(index: number): void {
  const cards = recCards();
  const card = cards[(index + cards.length) % cards.length];
  if (!card) return;
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  recsRef.value?.scrollTo({
    left: card.offsetLeft - cards[0]!.offsetLeft,
    behavior: reduced ? "auto" : "smooth",
  });
}

function recordClick(item: RecommendationItem): void {
  void recordRecommendationClick(item.log_id).catch(() => {
    // 클릭 기록 실패가 실험 이동을 막지 않는다.
  });
}

void loadGoldenBell();
// 추천은 로그인 여부에 따라 달라지므로 세션 확인이 끝난 뒤에 부른다.
watch(
  [() => auth.initialized, () => auth.isAuthenticated],
  ([ready, authed]) => {
    if (!ready) return;
    sessionSeq += 1;
    void loadRecommendations();
    if (!authed) {
      emit("assignments", 0);
      return;
    }
    void loadReviews();
    void loadAssignments();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  sessionSeq += 1;
  abort.abort();
});
</script>

<template>
  <section class="t1" aria-labelledby="t1-title" data-testid="view-t1">
    <h2 id="t1-title" class="visually-hidden">단말기 홈</h2>

    <div v-if="bell" class="t1-notice" data-testid="t1-golden-bell">
      <span class="t1-notice__icon" aria-hidden="true">
        <svg viewBox="0 0 24 24">
          <path d="M6 16V11a6 6 0 0 1 12 0v5l1.500 2h-15ZM10 20.500a2.200 2.200 0 0 0 4 0" />
        </svg>
      </span>
      <span class="t1-notice__text">
        <strong>골든벨 · {{ bell.when }}</strong>
        <span>{{ bell.title }}</span>
      </span>
    </div>

    <div class="t1-recs-wrap">
      <div
        ref="recsRef"
        class="t1-recs"
        data-testid="t1-recommendations"
        @scroll.passive="syncRecIndex"
      >
        <div v-if="recState === 'loading'" class="t1-widget t1-rec" role="status">
          <span class="t1-widget__title">오늘의 추천</span>
          <span class="t1-widget__note">추천을 불러오는 중…</span>
        </div>
        <div v-else-if="recState === 'error'" class="t1-widget t1-rec" data-testid="t1-rec-error">
          <span class="t1-widget__title">오늘의 추천</span>
          <span class="t1-widget__note">추천을 불러오지 못했어요.</span>
          <button type="button" class="t1-retry" @click="loadRecommendations">다시 시도</button>
        </div>
        <RouterLink
          v-else-if="recommendations.length === 0"
          to="/campus/terminal/onboarding"
          class="t1-widget t1-rec"
          data-testid="t1-rec-empty"
        >
          <span class="t1-widget__title">오늘의 추천</span>
          <span class="t1-rec__name">관심사를 알려 주세요</span>
          <span class="t1-widget__note">세 가지만 답하면 맞는 실험을 골라 드려요.</span>
        </RouterLink>
        <template v-else>
          <RouterLink
            v-for="item in recommendations"
            :key="item.log_id"
            :to="`/experiments/${encodeURIComponent(item.experiment.slug)}`"
            class="t1-widget t1-rec t1-rec--filled"
            :style="{ '--rec-color': accent(item.experiment.building_slug) }"
            :data-testid="`t1-rec-${item.experiment.slug}`"
            @click="recordClick(item)"
          >
            <span class="t1-widget__title">오늘의 추천</span>
            <span class="t1-rec__name">{{ item.experiment.title }}</span>
            <span class="t1-widget__note">{{ item.reason }}</span>
          </RouterLink>
        </template>
      </div>
      <template v-if="recState === 'ready' && recommendations.length > 1">
        <button
          type="button"
          class="t1-recs__arrow t1-recs__arrow--prev"
          aria-label="이전 추천"
          data-testid="t1-rec-prev"
          @click="showRec(recIndex - 1)"
        />
        <button
          type="button"
          class="t1-recs__arrow t1-recs__arrow--next"
          aria-label="다음 추천"
          data-testid="t1-rec-next"
          @click="showRec(recIndex + 1)"
        />
        <div class="t1-recs__dots" role="group" aria-label="추천 고르기">
          <button
            v-for="(item, index) in recommendations"
            :key="item.log_id"
            type="button"
            class="t1-recs__dot"
            :aria-label="`추천 ${index + 1} / ${recommendations.length}: ${item.experiment.title}`"
            :aria-current="index === recIndex ? 'true' : undefined"
            data-testid="t1-rec-dot"
            @click="showRec(index)"
          />
        </div>
      </template>
    </div>

    <div class="t1-counts">
      <template v-for="widget in countWidgets" :key="widget.id">
        <RouterLink
          v-if="auth.initialized && !auth.isAuthenticated"
          :to="loginTo"
          class="t1-widget t1-count"
          :data-testid="`t1-${widget.id}-login`"
        >
          <span class="t1-widget__title">{{ widget.title }}</span>
          <span class="t1-widget__note">로그인하면 볼 수 있어요</span>
        </RouterLink>
        <div
          v-else-if="widget.state === 'error'"
          class="t1-widget t1-count"
          :data-testid="`t1-${widget.id}-error`"
        >
          <span class="t1-widget__title">{{ widget.title }}</span>
          <button type="button" class="t1-retry" @click="widget.retry">다시 불러오기</button>
        </div>
        <RouterLink
          v-else
          to="/campus/terminal/assignments"
          class="t1-widget t1-count"
          :aria-busy="widget.state === 'loading' ? 'true' : undefined"
          :data-testid="`t1-${widget.id}`"
        >
          <span class="t1-widget__title">{{ widget.title }}</span>
          <span v-if="widget.state === 'loading'" class="t1-widget__note">불러오는 중…</span>
          <template v-else>
            <span class="t1-count__number">{{ widget.count }}</span>
            <span class="t1-widget__note">{{ widget.detail }}</span>
          </template>
        </RouterLink>
      </template>
    </div>
  </section>
</template>

<style scoped>
.t1 {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}

.t1-widget,
.t1-notice {
  color: var(--ios-label);
  text-decoration: none;
  background-color: var(--ios-material);
  border-radius: 1.4rem;
  backdrop-filter: blur(24px) saturate(1.6);
}

.t1-widget {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 0.85rem 1rem;
}

.t1-widget__title {
  font-size: 0.8125rem;
  font-weight: 700;
}

.t1-widget__note {
  display: -webkit-box;
  overflow: hidden;
  font-size: 0.8125rem;
  line-height: 1.4;
  word-break: keep-all;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

/* 오늘의 추천: 한 장씩 옆으로 넘기는 카드. 옆 카드가 잘린 채 보이지 않게 양옆 여백보다 넓게 띄운다. */
.t1-recs-wrap {
  position: relative;
}

.t1-recs {
  display: flex;
  gap: 1.5rem;
  margin-inline: -1.25rem;
  padding-inline: 1.25rem;
  overflow-x: auto;
  scroll-padding-inline: 1.25rem;
  scroll-snap-type: x mandatory;
  scrollbar-width: none;
}

.t1-rec {
  flex: 0 0 100%;
  min-height: 8.25rem;
  scroll-snap-align: start;
}

/* 마우스를 쓰는 화면에서만 가리키면 나온다. 손가락으로는 밀어서 넘긴다. 카드 글자를 가리지 않게 바깥으로 뺀다. */
.t1-recs__arrow {
  position: absolute;
  top: 4.125rem;
  display: none;
  place-items: center;
  width: 2rem;
  height: 2rem;
  padding: 0;
  color: var(--ios-label);
  background-color: var(--ios-card);
  border: 0;
  border-radius: 50%;
  box-shadow: 0 2px 8px color-mix(in srgb, black 30%, transparent);
  opacity: 0;
  transform: translateY(-50%);
  transition: opacity 120ms ease;
}

.t1-recs__arrow--prev {
  left: -1.15rem;
}

.t1-recs__arrow--next {
  right: -1.15rem;
}

.t1-recs__arrow::before {
  width: 0.55rem;
  height: 0.55rem;
  border: solid currentcolor;
  border-width: 2px 2px 0 0;
  transform: translateX(-0.1rem) rotate(45deg);
  content: "";
}

.t1-recs__arrow--prev::before {
  transform: translateX(0.1rem) rotate(-135deg);
}

@media (hover: hover) {
  .t1-recs__arrow {
    display: grid;
  }

  .t1-recs-wrap:hover .t1-recs__arrow,
  .t1-recs__arrow:focus-visible {
    opacity: 1;
  }
}

.t1-recs__dots {
  display: flex;
  justify-content: center;
  margin-bottom: -0.75rem;
}

/* 점은 작게 보이지만 누르는 자리는 넓게 둔다. */
.t1-recs__dot {
  display: grid;
  place-items: center;
  width: 1.75rem;
  height: 1.75rem;
  padding: 0;
  background: none;
  border: 0;
}

.t1-recs__dot::before {
  width: 0.5rem;
  height: 0.5rem;
  background-color: var(--ios-home-label);
  border-radius: 999px;
  opacity: 0.35;
  transition:
    width 160ms ease,
    opacity 160ms ease;
  content: "";
}

.t1-recs__dot[aria-current="true"]::before {
  width: 1.125rem;
  opacity: 1;
}

@media (prefers-reduced-motion: reduce) {
  .t1-recs__arrow,
  .t1-recs__dot::before {
    transition: none;
  }
}

.t1-rec--filled {
  color: var(--color-on-accent);
  background: linear-gradient(
    145deg,
    color-mix(in srgb, var(--rec-color) 70%, white),
    var(--rec-color)
  );
}

.t1-rec__name {
  margin-top: auto;
  font-size: 1.1875rem;
  font-weight: 800;
  line-height: 1.3;
  word-break: keep-all;
}

.t1-counts {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
}

.t1-count {
  min-height: 7.5rem;
}

.t1-count .t1-widget__note {
  margin-top: auto;
}

.t1-count__number {
  font-size: 2.25rem;
  font-weight: 700;
  line-height: 1.15;
}

.t1-count__number + .t1-widget__note {
  -webkit-line-clamp: 1;
}

.t1-retry {
  align-self: flex-start;
  min-height: var(--touch-min);
  margin-top: auto;
  padding: 0;
  color: var(--ios-tint);
  font-weight: 600;
  background: none;
  border: 0;
}

/* 골든벨 알림 */
.t1-notice {
  display: flex;
  gap: 0.7rem;
  align-items: center;
  padding: 0.65rem 0.8rem;
}

.t1-notice__icon {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 2.4rem;
  height: 2.4rem;
  color: var(--color-on-accent);
  background-color: var(--color-building-hall);
  border-radius: 23%;
}

.t1-notice__icon svg {
  width: 62%;
  fill: none;
  stroke: currentcolor;
  stroke-width: 1.8;
  stroke-linejoin: round;
}

.t1-notice__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  font-size: 0.875rem;
  line-height: 1.35;
}

.t1-notice__text > span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
