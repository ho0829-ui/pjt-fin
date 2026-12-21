<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import { getMyLabSummary, type MyLabSummary } from "@/api/myLab";
import Panel from "@/components/Panel.vue";
import { ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";

import AttemptsTab from "./AttemptsTab.vue";
import FollowTab from "./FollowTab.vue";
import PostsTab from "./PostsTab.vue";
import ProgressTab from "./ProgressTab.vue";
import SubmissionsTab from "./SubmissionsTab.vue";
import SummaryPanel from "./SummaryPanel.vue";
import { DEFAULT_TAB, MY_LAB_TABS, parseTab, type MyLabTab } from "./tabs";

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const activeTab = computed<MyLabTab>(() => parseTab(route.query));
const authChecked = ref(false);

const summary = ref<MyLabSummary | null>(null);
const summaryLoading = ref(true);
const summaryError = ref<ApiError | null>(null);
let summarySeq = 0;

const tabButtons = ref<HTMLButtonElement[]>([]);

const loginLink = computed(() => ({ path: "/login", query: { redirect: route.fullPath } }));

async function loadSummary(): Promise<void> {
  const seq = ++summarySeq;
  summaryLoading.value = true;
  summaryError.value = null;
  try {
    const data = await getMyLabSummary();
    if (seq !== summarySeq) return;
    summary.value = data;
  } catch (err) {
    if (seq !== summarySeq) return;
    summary.value = null;
    summaryError.value = normalizeApiError(err);
  } finally {
    if (seq === summarySeq) summaryLoading.value = false;
  }
}

function selectTab(tab: MyLabTab): void {
  if (tab === activeTab.value) return;
  const query = { ...route.query };
  if (tab === DEFAULT_TAB) delete query.tab;
  else query.tab = tab;
  void router.replace({ query });
}

async function onTabKeydown(event: KeyboardEvent, index: number): Promise<void> {
  const last = MY_LAB_TABS.length - 1;
  let next: number | null = null;
  if (event.key === "ArrowRight") next = index === last ? 0 : index + 1;
  else if (event.key === "ArrowLeft") next = index === 0 ? last : index - 1;
  else if (event.key === "Home") next = 0;
  else if (event.key === "End") next = last;
  if (next === null) return;
  event.preventDefault();
  selectTab(MY_LAB_TABS[next].key);
  await nextTick();
  tabButtons.value[next]?.focus();
}

onMounted(async () => {
  await authStore.ready;
  authChecked.value = true;
});

watch(
  () => authChecked.value && authStore.isAuthenticated,
  (loggedIn) => {
    if (loggedIn) void loadSummary();
  },
);

onBeforeUnmount(() => {
  summarySeq += 1;
});
</script>

<template>
  <div class="my-lab-page min-vh-100 py-4" data-testid="view-s20">
    <div class="container-xl d-flex flex-column gap-4">
      <header>
        <p class="small text-ink-muted mb-1">나의 실험 기록과 활동</p>
        <h1 class="h3 mb-0 page-title">내 연구실</h1>
      </header>

      <Panel v-if="!authChecked" accent="my-lab">
        <LoadingState label="로그인 상태를 확인하는 중…" />
      </Panel>

      <Panel v-else-if="!authStore.isAuthenticated" accent="my-lab" data-testid="s20-anonymous">
        <p class="fw-semibold text-ink-strong mb-1">로그인하면 내 연구실을 볼 수 있어요</p>
        <p class="small text-ink-muted mb-3">
          진행도, 풀이 기록, 게시글과 팔로우 목록을 한곳에서 확인해요.
        </p>
        <div class="d-flex flex-wrap gap-2">
          <RouterLink
            :to="loginLink"
            class="btn btn-sm touch-btn login-btn"
            data-testid="s20-login"
          >
            로그인
          </RouterLink>
          <RouterLink to="/campus" class="btn btn-outline-light btn-sm touch-btn"
            >캠퍼스 둘러보기</RouterLink
          >
        </div>
      </Panel>

      <template v-else>
        <Panel accent="my-lab" as="section" aria-label="내 연구실 요약">
          <LoadingState v-if="summaryLoading" label="요약을 불러오는 중…" variant="skeleton" />
          <ErrorState
            v-else-if="summaryError"
            :error="summaryError"
            title="요약을 불러오지 못했어요"
            data-testid="s20-summary-error"
            @retry="loadSummary"
          />
          <SummaryPanel v-else-if="summary" :summary="summary" />
        </Panel>

        <Panel as="section">
          <div class="tabs d-flex flex-nowrap gap-1 mb-4" role="tablist" aria-label="내 연구실 탭">
            <button
              v-for="(tab, index) in MY_LAB_TABS"
              :id="`s20-tab-${tab.key}`"
              :key="tab.key"
              ref="tabButtons"
              type="button"
              role="tab"
              class="btn btn-sm touch-btn tab"
              :class="activeTab === tab.key ? 'is-active' : ''"
              :aria-selected="activeTab === tab.key"
              :aria-controls="`s20-tabpanel-${tab.key}`"
              :tabindex="activeTab === tab.key ? 0 : -1"
              :data-testid="`s20-tab-${tab.key}`"
              @click="selectTab(tab.key)"
              @keydown="onTabKeydown($event, index)"
            >
              {{ tab.label }}
            </button>
          </div>

          <div
            :id="`s20-tabpanel-${activeTab}`"
            role="tabpanel"
            :aria-labelledby="`s20-tab-${activeTab}`"
            tabindex="0"
          >
            <template v-if="activeTab === 'progress'">
              <LoadingState
                v-if="summaryLoading"
                label="진행도를 불러오는 중…"
                variant="skeleton"
              />
              <ErrorState
                v-else-if="summaryError"
                :error="summaryError"
                title="진행도를 불러오지 못했어요"
                @retry="loadSummary"
              />
              <ProgressTab v-else-if="summary" :summary="summary" />
            </template>
            <KeepAlive v-else>
              <AttemptsTab v-if="activeTab === 'attempts'" key="attempts" />
              <PostsTab v-else-if="activeTab === 'posts'" key="posts" />
              <SubmissionsTab v-else-if="activeTab === 'submissions'" key="submissions" />
              <FollowTab v-else key="follow" />
            </KeepAlive>
          </div>
        </Panel>
      </template>
    </div>
  </div>
</template>

<style scoped>
.page-title {
  font-family: var(--font-heading);
  color: var(--color-ink-strong);
}

.login-btn {
  color: var(--color-base);
  background-color: var(--color-building-my-lab);
  border: 1px solid var(--color-building-my-lab);
}

.tabs {
  overflow-x: auto;
  border-bottom: 1px solid var(--color-line);
}

.tab {
  color: var(--color-ink-muted);
  border: 0;
  border-bottom: 2px solid transparent;
  border-radius: 0;
  white-space: nowrap;
}

.tab.is-active {
  color: var(--color-ink-strong);
  border-bottom-color: var(--color-building-my-lab);
}
</style>
