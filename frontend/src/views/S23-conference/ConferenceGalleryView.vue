<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import {
  getGallerySubmissions,
  likeSubmission,
  unlikeSubmission,
  type GallerySort,
  type SubmissionGalleryItem,
  type SubmissionTypeKey,
} from "@/api/conference";
import { normalizeApiError, type ApiError } from "@/api/errors";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";

import { TYPE_FILTERS, buildGalleryQuery, parseSort, parseType } from "./galleryQuery";
import SubmissionCard from "./SubmissionCard.vue";

const SUBMIT_PATH = "/conference/submit";
const NOTICE_MS = 4000;

interface Notice {
  text: string;
  loginRedirect: string | null;
}

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const sort = computed<GallerySort>(() => parseSort(route.query));
const typeKey = computed<SubmissionTypeKey | null>(() => parseType(route.query));

const items = ref<SubmissionGalleryItem[]>([]);
const nextCursor = ref<string | null>(null);
const loading = ref(true);
const loadError = ref<ApiError | null>(null);
const loadingMore = ref(false);
const moreError = ref<ApiError | null>(null);
const pendingLikes = ref(new Set<number>());
const notice = ref<Notice | null>(null);

let loadSeq = 0;
let noticeTimer: ReturnType<typeof setTimeout> | null = null;

async function loadFirstPage(): Promise<void> {
  const seq = ++loadSeq;
  loading.value = true;
  loadError.value = null;
  moreError.value = null;
  try {
    const page = await getGallerySubmissions({ sort: sort.value, typeKey: typeKey.value });
    if (seq !== loadSeq) return;
    items.value = page.submissions;
    nextCursor.value = page.nextCursor;
  } catch (err) {
    if (seq !== loadSeq) return;
    items.value = [];
    nextCursor.value = null;
    loadError.value = normalizeApiError(err);
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

async function loadMore(): Promise<void> {
  if (!nextCursor.value || loadingMore.value) return;
  const seq = loadSeq;
  loadingMore.value = true;
  moreError.value = null;
  try {
    const page = await getGallerySubmissions({
      sort: sort.value,
      typeKey: typeKey.value,
      cursor: nextCursor.value,
    });
    if (seq !== loadSeq) return;
    const seen = new Set(items.value.map((it) => it.id));
    items.value = [...items.value, ...page.submissions.filter((it) => !seen.has(it.id))];
    nextCursor.value = page.nextCursor;
  } catch (err) {
    if (seq !== loadSeq) return;
    moreError.value = normalizeApiError(err);
  } finally {
    loadingMore.value = false;
  }
}

watch([sort, typeKey], () => void loadFirstPage(), { immediate: true });

function updateQuery(nextSort: GallerySort, nextType: SubmissionTypeKey | null): void {
  void router.replace({ query: buildGalleryQuery(nextSort, nextType) });
}

function showNotice(text: string, loginRedirect: string | null = null): void {
  notice.value = { text, loginRedirect };
  if (noticeTimer) clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => {
    notice.value = null;
    noticeTimer = null;
  }, NOTICE_MS);
}

function loginLink(redirect: string) {
  return { path: "/login", query: { redirect } };
}

function patchItem(id: number, patch: Partial<SubmissionGalleryItem>): void {
  items.value = items.value.map((it) => (it.id === id ? { ...it, ...patch } : it));
}

async function toggleLike(item: SubmissionGalleryItem): Promise<void> {
  if (!authStore.isAuthenticated) {
    showNotice("로그인하면 좋아요를 누를 수 있어요.", route.fullPath);
    return;
  }
  if (pendingLikes.value.has(item.id)) return;

  const before = { liked_by_me: item.liked_by_me, like_count: item.like_count };
  const willLike = !item.liked_by_me;
  pendingLikes.value = new Set(pendingLikes.value).add(item.id);
  patchItem(item.id, {
    liked_by_me: willLike,
    like_count: Math.max(0, item.like_count + (willLike ? 1 : -1)),
  });
  try {
    if (willLike) {
      const result = await likeSubmission(item.id);
      patchItem(item.id, { liked_by_me: result.liked, like_count: result.like_count });
    } else {
      await unlikeSubmission(item.id);
    }
  } catch (err) {
    patchItem(item.id, before);
    const apiError = normalizeApiError(err);
    if (apiError.status === 401) {
      showNotice("로그인이 필요해요. 다시 로그인해 주세요.", route.fullPath);
    } else {
      showNotice("좋아요를 반영하지 못했어요. 잠시 후 다시 시도해 주세요.");
    }
  } finally {
    const next = new Set(pendingLikes.value);
    next.delete(item.id);
    pendingLikes.value = next;
  }
}

function goSubmit(): void {
  if (!authStore.isAuthenticated) {
    showNotice("로그인하면 실험 설정을 제출할 수 있어요.", SUBMIT_PATH);
    return;
  }
  void router.push(SUBMIT_PATH);
}

onBeforeUnmount(() => {
  loadSeq += 1;
  if (noticeTimer) clearTimeout(noticeTimer);
});
</script>

<template>
  <div class="conference-page min-vh-100 py-4" data-testid="view-s23">
    <div class="container-xl d-flex flex-column gap-4">
      <header class="d-flex flex-wrap align-items-end justify-content-between gap-3">
        <div>
          <p class="small text-ink-muted mb-1">연구원들이 공유한 실험 설정</p>
          <h1 class="h3 mb-0 page-title">학회장</h1>
        </div>
        <button
          type="button"
          class="btn btn-sm touch-btn submit-btn"
          data-testid="s23-submit"
          @click="goSubmit"
        >
          실험 설정 제출하기
        </button>
      </header>

      <div class="d-flex flex-wrap align-items-center justify-content-between gap-3">
        <div class="d-flex flex-wrap gap-2" role="group" aria-label="실험 타입 필터">
          <button
            type="button"
            class="btn btn-sm touch-btn chip"
            :class="typeKey === null ? 'is-active' : ''"
            :aria-pressed="typeKey === null"
            data-testid="s23-filter-all"
            @click="updateQuery(sort, null)"
          >
            전체
          </button>
          <button
            v-for="f in TYPE_FILTERS"
            :key="f.key"
            type="button"
            class="btn btn-sm touch-btn chip"
            :class="typeKey === f.key ? 'is-active' : ''"
            :aria-pressed="typeKey === f.key"
            :data-testid="`s23-filter-${f.key}`"
            @click="updateQuery(sort, f.key)"
          >
            {{ f.label }}
          </button>
        </div>
        <div class="btn-group" role="group" aria-label="정렬">
          <button
            type="button"
            class="btn btn-sm touch-btn chip"
            :class="sort === 'latest' ? 'is-active' : ''"
            :aria-pressed="sort === 'latest'"
            data-testid="s23-sort-latest"
            @click="updateQuery('latest', typeKey)"
          >
            최신 순
          </button>
          <button
            type="button"
            class="btn btn-sm touch-btn chip"
            :class="sort === 'likes' ? 'is-active' : ''"
            :aria-pressed="sort === 'likes'"
            data-testid="s23-sort-likes"
            @click="updateQuery('likes', typeKey)"
          >
            좋아요 순
          </button>
        </div>
      </div>

      <Panel v-if="loading" data-testid="s23-loading">
        <LoadingState label="학회 제출물을 불러오는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="loadError" data-testid="s23-error">
        <ErrorState
          :error="loadError"
          title="학회 제출물을 불러오지 못했어요"
          @retry="loadFirstPage"
        />
      </Panel>

      <Panel v-else-if="items.length === 0" data-testid="s23-empty">
        <EmptyState
          title="아직 채택된 실험이 없어요"
          description="시뮬레이터에서 찾은 흥미로운 설정을 첫 번째로 제출해 보세요."
        >
          <template #action>
            <button
              type="button"
              class="btn btn-sm touch-btn submit-btn"
              data-testid="s23-empty-submit"
              @click="goSubmit"
            >
              실험 설정 제출하기
            </button>
          </template>
        </EmptyState>
      </Panel>

      <template v-else>
        <div class="row row-cols-1 row-cols-md-2 row-cols-lg-3 g-3" data-testid="s23-grid">
          <div v-for="item in items" :key="item.id" class="col">
            <SubmissionCard
              :item="item"
              :like-pending="pendingLikes.has(item.id)"
              @toggle-like="toggleLike"
            />
          </div>
        </div>

        <div class="d-flex flex-column align-items-center gap-2">
          <p
            v-if="moreError"
            class="small text-ink-muted mb-0"
            role="alert"
            data-testid="s23-more-error"
          >
            더 불러오지 못했어요.
          </p>
          <button
            v-if="nextCursor"
            type="button"
            class="btn btn-outline-light btn-sm touch-btn"
            :disabled="loadingMore"
            data-testid="s23-more"
            @click="loadMore"
          >
            {{ loadingMore ? "불러오는 중…" : moreError ? "다시 시도" : "더 보기" }}
          </button>
        </div>
      </template>
    </div>

    <div
      v-if="notice"
      class="s23-notice panel px-3 py-2 d-flex align-items-center gap-3"
      role="status"
      aria-live="polite"
      data-testid="s23-notice"
    >
      <span class="small text-ink">{{ notice.text }}</span>
      <RouterLink
        v-if="notice.loginRedirect"
        :to="loginLink(notice.loginRedirect)"
        class="btn btn-outline-light btn-sm touch-btn"
        data-testid="s23-login-link"
      >
        로그인
      </RouterLink>
    </div>
  </div>
</template>

<style scoped>
.page-title {
  font-family: var(--font-heading);
  color: var(--color-ink-strong);
}

.submit-btn {
  color: var(--color-base);
  background-color: var(--color-building-conference);
  border: 1px solid var(--color-building-conference);
}

.chip {
  color: var(--color-ink);
  border: 1px solid var(--color-line);
}

.chip.is-active {
  color: var(--color-ink-strong);
  border-color: var(--color-building-conference);
  box-shadow: inset 0 0 0 1px var(--color-building-conference);
}

.s23-notice {
  position: fixed;
  left: 50%;
  bottom: 1.5rem;
  transform: translateX(-50%);
  z-index: 1080;
  max-width: calc(100vw - 2rem);
}
</style>
