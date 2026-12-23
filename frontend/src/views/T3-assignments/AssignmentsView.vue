<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import {
  completeAdvisorAssignment,
  listAdvisorAssignments,
  type AdvisorAssignmentItem,
  type AdvisorAssignmentStatus,
} from "@/api/advisor";
import { normalizeApiError, type ApiError } from "@/api/errors";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";

import AssignmentCard from "./AssignmentCard.vue";
import { ASSIGNMENT_TABS, ASSIGNMENTS_PAGE_SIZE, isAssignmentStatus } from "./assignmentHelpers";
import TodayReviewsPanel from "./TodayReviewsPanel.vue";
import { useNewAssignmentWait } from "./useNewAssignmentWait";

/** 기한 표시(D-n·오늘 마감·기한 지남)를 자정·기한을 넘겨도 맞게 다시 계산하는 간격. */
const NOW_TICK_MS = 60_000;

const EMPTY_COPY: Record<AdvisorAssignmentStatus, { title: string; description: string }> = {
  assigned: {
    title: "진행 중인 과제가 없어요",
    description:
      "실험 퀴즈를 틀리면 지도교수가 그 오개념을 재현하는 과제를 보내 줘요. 연구동에서 실험을 하나 해 볼까요?",
  },
  done: {
    title: "아직 완료한 과제가 없어요",
    description: "진행 중 탭에서 과제를 시작하고, 마치면 완료로 표시하세요.",
  },
  expired: {
    title: "만료된 과제가 없어요",
    description:
      "기한을 넘긴 과제가 여기에 모여요. 만료된 과제도 다시 풀고 완료로 표시할 수 있어요.",
  },
};

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const items = ref<AdvisorAssignmentItem[]>([]);
const nextCursor = ref<string | null>(null);
const loading = ref(false);
const loadError = ref<ApiError | null>(null);
const loadingMore = ref(false);
const moreError = ref<ApiError | null>(null);
/** 완료 요청 중인 과제 id. 중복 클릭을 무시한다. */
const pendingIds = ref<ReadonlySet<number>>(new Set());
const completeErrors = ref<Record<number, string>>({});

let listAbort: AbortController | null = null;
let loadSeq = 0;

const rootRef = ref<HTMLElement | null>(null);
/** 완료 결과를 화면 낭독기에 알리는 문구(`role="status"`). */
const announcement = ref("");
const nowMs = ref(Date.now());
let nowTimer: ReturnType<typeof setInterval> | null = null;

function refreshNow(): void {
  nowMs.value = Date.now();
}

function onVisibilityChange(): void {
  if (document.visibilityState === "visible") refreshNow();
}

async function announce(message: string): Promise<void> {
  // 같은 문구를 다시 알려도 읽히도록 비웠다가 채운다.
  announcement.value = "";
  await nextTick();
  announcement.value = message;
}

/** 카드 안 요소로 포커스를 옮긴다. 버튼이 사라져 포커스가 body로 떨어지지 않게 한다. */
async function focusInCard(testId: string): Promise<void> {
  await nextTick();
  const el = rootRef.value?.querySelector<HTMLElement>(`[data-testid='${testId}']`);
  el?.focus();
}

const activeStatus = computed<AdvisorAssignmentStatus>(() => {
  const raw = route.query.status;
  const value = Array.isArray(raw) ? raw[0] : raw;
  return isAssignmentStatus(value) ? value : "assigned";
});

const emailVerified = computed(() => Boolean(auth.me?.email_verified));
// 탭(?status)까지 그대로 돌아오도록 현재 경로 전체를 넘긴다(로그인 화면의 safeRedirect가 거른다).
const loginLink = computed(() => ({ path: "/login", query: { redirect: route.fullPath } }));
const emptyCopy = computed(() => EMPTY_COPY[activeStatus.value]);

const {
  waiting: waitingForNew,
  start: startWaitForNew,
  stop: stopWaitForNew,
} = useNewAssignmentWait((arrived) => {
  items.value = [...arrived, ...items.value];
  void announce("새 과제가 도착했어요.");
});

function selectTab(status: AdvisorAssignmentStatus): void {
  if (status === activeStatus.value) return;
  void router.replace({ query: { ...route.query, status } });
}

function onTabKeydown(event: KeyboardEvent, index: number): void {
  let nextIndex: number | null = null;
  if (event.key === "ArrowRight") nextIndex = (index + 1) % ASSIGNMENT_TABS.length;
  else if (event.key === "ArrowLeft")
    nextIndex = (index - 1 + ASSIGNMENT_TABS.length) % ASSIGNMENT_TABS.length;
  if (nextIndex === null) return;
  event.preventDefault();
  const next = ASSIGNMENT_TABS[nextIndex]!;
  selectTab(next.status);
  const el = document.getElementById(`t3-tab-${next.status}`);
  el?.focus();
}

async function loadFirstPage(): Promise<void> {
  const mySeq = ++loadSeq;
  listAbort?.abort();
  listAbort = new AbortController();
  stopWaitForNew();

  loading.value = true;
  loadError.value = null;
  moreError.value = null;
  loadingMore.value = false;
  items.value = [];
  nextCursor.value = null;
  completeErrors.value = {};

  try {
    const page = await listAdvisorAssignments(
      { status: activeStatus.value, limit: ASSIGNMENTS_PAGE_SIZE },
      listAbort.signal,
    );
    if (mySeq !== loadSeq) return;
    items.value = page.assignments;
    nextCursor.value = page.nextCursor;
    if (activeStatus.value === "assigned" && emailVerified.value) {
      void startWaitForNew(page.assignments);
    }
  } catch (err) {
    if (mySeq !== loadSeq) return;
    const apiErr = normalizeApiError(err);
    if (apiErr.code === "CANCELED") return;
    loadError.value = apiErr;
  } finally {
    if (mySeq === loadSeq) loading.value = false;
  }
}

async function loadMore(): Promise<void> {
  if (loadingMore.value || !nextCursor.value) return;
  const mySeq = loadSeq;
  const status = activeStatus.value;
  const cursor = nextCursor.value;
  loadingMore.value = true;
  moreError.value = null;
  try {
    const page = await listAdvisorAssignments(
      { status, cursor, limit: ASSIGNMENTS_PAGE_SIZE },
      listAbort?.signal,
    );
    if (mySeq !== loadSeq) return;
    const seen = new Set(items.value.map((item) => item.id));
    items.value = [...items.value, ...page.assignments.filter((item) => !seen.has(item.id))];
    nextCursor.value = page.nextCursor;
  } catch (err) {
    if (mySeq !== loadSeq) return;
    const apiErr = normalizeApiError(err);
    if (apiErr.code === "CANCELED") return;
    moreError.value = apiErr;
  } finally {
    if (mySeq === loadSeq) loadingMore.value = false;
  }
}

function replaceItem(id: number, patch: (item: AdvisorAssignmentItem) => AdvisorAssignmentItem) {
  items.value = items.value.map((item) => (item.id === id ? patch(item) : item));
}

function setPending(id: number, on: boolean): void {
  const next = new Set(pendingIds.value);
  if (on) next.add(id);
  else next.delete(id);
  pendingIds.value = next;
}

async function completeAssignment(target: AdvisorAssignmentItem): Promise<void> {
  const id = target.id;
  if (pendingIds.value.has(id) || target.status === "done") return;

  const previousStatus = target.status;
  const mySeq = loadSeq;
  // 키보드로 눌렀거나(버튼에 포커스) 클릭이 포커스를 옮기지 않는 브라우저(body)일 때만 옮긴다.
  const active = document.activeElement;
  const startedWithFocus =
    !active ||
    active === document.body ||
    (active instanceof HTMLElement && active.dataset.testid === `t3-complete-${id}`);
  setPending(id, true);
  const restErrors = { ...completeErrors.value };
  delete restErrors[id];
  completeErrors.value = restErrors;
  // 낙관적 갱신: 서버 응답 전에 완료로 보여 준다.
  replaceItem(id, (item) => ({ ...item, status: "done" }));
  // "완료로 표시" 버튼이 사라지므로 같은 카드의 "다시 실험하기" 링크로 포커스를 옮긴다.
  let refocusButton = false;
  const focusMoved = startedWithFocus ? focusInCard(`t3-start-${id}`) : Promise.resolve();

  try {
    const updated = await completeAdvisorAssignment(id);
    if (mySeq !== loadSeq) return;
    replaceItem(id, () => updated);
    void announce(`‘${target.experiment_title}’ 과제를 완료로 표시했어요.`);
  } catch (err) {
    // 응답 전에 탭을 바꿨으면 새 목록의 같은 카드를 되돌리지 않는다.
    if (mySeq !== loadSeq) return;
    const apiErr = normalizeApiError(err);
    replaceItem(id, (item) => ({ ...item, status: previousStatus }));
    await focusMoved;
    // 사용자가 그새 다른 곳으로 옮기지 않았으면 되살아난 버튼으로 돌려준다(pending이 풀린 뒤).
    refocusButton =
      document.activeElement instanceof HTMLElement &&
      document.activeElement.dataset.testid === `t3-start-${id}`;
    if (apiErr.code !== "CANCELED") {
      completeErrors.value = {
        ...completeErrors.value,
        [id]:
          apiErr.code === "NOT_FOUND"
            ? "과제를 찾을 수 없어요. 목록을 새로 고쳐 주세요."
            : "완료로 표시하지 못했어요. 잠시 후 다시 시도해 주세요.",
      };
    }
  } finally {
    setPending(id, false);
  }
  if (refocusButton) void focusInCard(`t3-complete-${id}`);
}

watch(
  [activeStatus, () => auth.initialized, () => auth.isAuthenticated],
  ([, ready, authed]) => {
    if (!ready || !authed) {
      loadSeq += 1;
      listAbort?.abort();
      stopWaitForNew();
      items.value = [];
      nextCursor.value = null;
      loading.value = false;
      return;
    }
    void loadFirstPage();
  },
  { immediate: true },
);

onMounted(() => {
  nowTimer = setInterval(refreshNow, NOW_TICK_MS);
  document.addEventListener("visibilitychange", onVisibilityChange);
});

onBeforeUnmount(() => {
  loadSeq += 1;
  listAbort?.abort();
  if (nowTimer !== null) clearInterval(nowTimer);
  document.removeEventListener("visibilitychange", onVisibilityChange);
});
</script>

<template>
  <div ref="rootRef" class="t3-view d-flex flex-column gap-3" data-testid="view-t3">
    <!-- 단말기는 S10(h1) 위에 열리는 대화 상자라 화면 제목은 h2부터 쓴다. -->
    <header class="d-flex flex-column gap-1">
      <h2 class="ios-title">지도교수 과제함</h2>
      <p class="small text-ink-muted mb-0">
        틀린 퀴즈의 오개념을 시뮬레이터로 다시 재현해 보는 과제예요.
      </p>
    </header>

    <LoadingState v-if="!auth.initialized" label="로그인 상태를 확인하는 중…" />

    <section
      v-else-if="!auth.isAuthenticated"
      class="t3-notice p-3 d-flex flex-column gap-2"
      aria-labelledby="t3-login-title"
      data-testid="t3-login-required"
    >
      <h3 id="t3-login-title" class="h6 mb-0 text-ink-strong">로그인이 필요해요</h3>
      <p class="small text-ink mb-0">
        로그인하면 지도교수가 퀴즈 오답을 보고 보낸 과제와 오늘의 복습을 볼 수 있어요.
      </p>
      <div>
        <RouterLink
          :to="loginLink"
          class="btn btn-outline-light btn-sm touch-btn"
          data-testid="t3-login-link"
        >
          로그인하기
        </RouterLink>
      </div>
    </section>

    <template v-else>
      <section
        v-if="!emailVerified"
        class="t3-notice p-3 d-flex flex-column gap-2"
        aria-labelledby="t3-verify-title"
        data-testid="t3-verify-required"
      >
        <h3 id="t3-verify-title" class="h6 mb-0 text-ink-strong">이메일 인증이 필요해요</h3>
        <p class="small text-ink mb-0">
          이메일 인증을 하면 지도교수가 퀴즈 오답을 보고 과제를 보내요.
        </p>
        <div>
          <RouterLink
            to="/auth/verify-email"
            class="btn btn-outline-light btn-sm touch-btn"
            data-testid="t3-verify-link"
          >
            이메일 인증하기
          </RouterLink>
        </div>
      </section>

      <TodayReviewsPanel />

      <div class="ios-segments" role="tablist" aria-label="과제 상태" data-testid="t3-tabs">
        <button
          v-for="(tab, index) in ASSIGNMENT_TABS"
          :id="`t3-tab-${tab.status}`"
          :key="tab.status"
          type="button"
          role="tab"
          class="t3-tab"
          :aria-selected="activeStatus === tab.status ? 'true' : 'false'"
          aria-controls="t3-tabpanel"
          :tabindex="activeStatus === tab.status ? 0 : -1"
          :data-testid="`t3-tab-${tab.status}`"
          @click="selectTab(tab.status)"
          @keydown="onTabKeydown($event, index)"
        >
          {{ tab.label }}
        </button>
      </div>

      <div
        id="t3-tabpanel"
        role="tabpanel"
        :aria-labelledby="`t3-tab-${activeStatus}`"
        class="d-flex flex-column gap-2"
        data-testid="t3-tabpanel"
      >
        <LoadingState
          v-if="waitingForNew"
          class="t3-box"
          label="지도교수가 과제를 준비하고 있어요"
          data-testid="t3-waiting"
        />

        <LoadingState
          v-if="loading"
          variant="skeleton"
          label="과제를 불러오는 중…"
          data-testid="t3-loading"
        />

        <div v-else-if="loadError" class="t3-box" data-testid="t3-error">
          <ErrorState :error="loadError" title="과제를 불러오지 못했어요" @retry="loadFirstPage" />
        </div>

        <div v-else-if="items.length === 0 && !waitingForNew" class="t3-box" data-testid="t3-empty">
          <EmptyState :title="emptyCopy.title" :description="emptyCopy.description">
            <template v-if="activeStatus === 'assigned'" #action>
              <RouterLink
                to="/campus"
                class="btn btn-outline-light btn-sm touch-btn"
                data-testid="t3-empty-campus"
              >
                캠퍼스에서 실험 고르기
              </RouterLink>
            </template>
          </EmptyState>
        </div>

        <template v-else-if="items.length > 0">
          <h3 class="visually-hidden">과제 목록</h3>
          <AssignmentCard
            v-for="item in items"
            :key="item.id"
            :item="item"
            :pending="pendingIds.has(item.id)"
            :error="completeErrors[item.id] ?? null"
            :now-ms="nowMs"
            @complete="completeAssignment"
          />

          <div v-if="moreError" class="t3-box" data-testid="t3-more-error">
            <ErrorState
              :error="moreError"
              title="다음 과제를 불러오지 못했어요"
              @retry="loadMore"
            />
          </div>
          <button
            v-else-if="nextCursor"
            type="button"
            class="btn btn-outline-light btn-sm touch-btn justify-content-center"
            :disabled="loadingMore"
            data-testid="t3-load-more"
            @click="loadMore"
          >
            {{ loadingMore ? "불러오는 중…" : "더 보기" }}
          </button>
        </template>
      </div>
    </template>

    <p class="visually-hidden" role="status" aria-live="polite" data-testid="t3-announcer">
      {{ announcement }}
    </p>
  </div>
</template>

<style scoped>
.t3-notice,
.t3-box {
  background-color: var(--color-card);
  border-radius: var(--ios-radius);
}

.t3-tab:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.touch-btn {
  min-height: var(--touch-min);
  display: inline-flex;
  align-items: center;
}
</style>
