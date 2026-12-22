<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter, type LocationQueryRaw } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import { isPostCategory, listPosts, type PostCategory, type PostListItem } from "@/api/lounge";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";

import LoungeAuthNotice from "./LoungeAuthNotice.vue";
import { firstQueryValue, formatKstDateTime } from "./loungeFormat";
import PostCategoryBadge from "./PostCategoryBadge.vue";

const SEARCH_MAX_LENGTH = 100;

const CATEGORY_TABS: Array<{ key: PostCategory | null; label: string }> = [
  { key: null, label: "전체" },
  { key: "question", label: "질문" },
  { key: "free", label: "자유" },
  { key: "conference", label: "학회" },
];

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

/** URL 쿼리가 필터의 원천이다(새로고침·뒤로 가기 복원). */
const category = computed<PostCategory | null>(() => {
  const raw = firstQueryValue(route.query.category);
  return isPostCategory(raw) ? raw : null;
});
const searchQuery = computed(() =>
  (firstQueryValue(route.query.q) ?? "").trim().slice(0, SEARCH_MAX_LENGTH),
);
const mineRequested = computed(() => firstQueryValue(route.query.mine) === "1");
const mine = computed(() => mineRequested.value && authStore.isAuthenticated);

const searchInput = ref(searchQuery.value);

const posts = ref<PostListItem[]>([]);
const nextCursor = ref<string | null>(null);
const loading = ref(true);
const loadingMore = ref(false);
const loadError = ref<ApiError | null>(null);
const moreError = ref<ApiError | null>(null);

let loadSeq = 0;
let disposed = false;

const writeLink = computed(() =>
  authStore.isAuthenticated
    ? "/lounge/write"
    : { path: "/login", query: { redirect: "/lounge/write" } },
);

const hasFilter = computed(() => category.value !== null || searchQuery.value !== "" || mine.value);

function buildQuery(changes: {
  category?: PostCategory | null;
  q?: string;
  mine?: boolean;
}): LocationQueryRaw {
  const nextCategory = changes.category !== undefined ? changes.category : category.value;
  const nextQ = changes.q !== undefined ? changes.q : searchQuery.value;
  const nextMine = changes.mine !== undefined ? changes.mine : mineRequested.value;
  const query: LocationQueryRaw = {};
  if (nextCategory) query.category = nextCategory;
  if (nextQ) query.q = nextQ;
  if (nextMine) query.mine = "1";
  return query;
}

function selectCategory(key: PostCategory | null): void {
  if (key === category.value) return;
  void router.replace({ query: buildQuery({ category: key }) });
}

function submitSearch(): void {
  const q = searchInput.value.trim().slice(0, SEARCH_MAX_LENGTH);
  searchInput.value = q;
  if (q === searchQuery.value) {
    void loadFirstPage();
    return;
  }
  void router.replace({ query: buildQuery({ q }) });
}

function clearSearch(): void {
  searchInput.value = "";
  if (searchQuery.value) void router.replace({ query: buildQuery({ q: "" }) });
}

function toggleMine(): void {
  void router.replace({ query: buildQuery({ mine: !mineRequested.value }) });
}

function currentFilters() {
  return {
    category: category.value ?? undefined,
    q: searchQuery.value || undefined,
    author: mine.value ? "me" : undefined,
  };
}

async function loadFirstPage(): Promise<void> {
  const mySeq = ++loadSeq;
  loading.value = true;
  // 진행 중이던 "더 보기"는 새 목록과 상관없다. 그 응답은 seq가 달라 버려지므로 여기서 플래그를 내린다.
  loadingMore.value = false;
  loadError.value = null;
  moreError.value = null;
  await authStore.ready;
  if (disposed || mySeq !== loadSeq) return;

  try {
    const page = await listPosts(currentFilters());
    if (disposed || mySeq !== loadSeq) return;
    posts.value = page.items;
    nextCursor.value = page.nextCursor;
  } catch (err: unknown) {
    if (disposed || mySeq !== loadSeq) return;
    posts.value = [];
    nextCursor.value = null;
    loadError.value = normalizeApiError(err);
  } finally {
    if (!disposed && mySeq === loadSeq) loading.value = false;
  }
}

async function loadMore(): Promise<void> {
  if (!nextCursor.value || loadingMore.value || loading.value) return;
  const mySeq = loadSeq;
  loadingMore.value = true;
  moreError.value = null;
  try {
    const page = await listPosts({ ...currentFilters(), cursor: nextCursor.value });
    if (disposed || mySeq !== loadSeq) return;
    const seen = new Set(posts.value.map((post) => post.id));
    posts.value = [...posts.value, ...page.items.filter((post) => !seen.has(post.id))];
    nextCursor.value = page.nextCursor;
  } catch (err: unknown) {
    if (disposed || mySeq !== loadSeq) return;
    moreError.value = normalizeApiError(err);
  } finally {
    if (!disposed && mySeq === loadSeq) loadingMore.value = false;
  }
}

watch(searchQuery, (value) => {
  searchInput.value = value;
});

watch(
  () => [category.value, searchQuery.value, mine.value] as const,
  () => {
    void loadFirstPage();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  disposed = true;
});
</script>

<template>
  <div class="lounge-page min-vh-100 py-4" data-testid="view-s22">
    <div class="container-xl d-flex flex-column gap-4">
      <header class="d-flex flex-wrap align-items-center justify-content-between gap-3">
        <div class="d-flex flex-column gap-1">
          <div class="d-flex align-items-center gap-2">
            <span class="lounge-dot" aria-hidden="true" />
            <h1 class="h3 mb-0 text-ink-strong">연구원 라운지</h1>
          </div>
          <p class="small text-ink-muted mb-0">
            실험하다 막힌 점을 묻고, 알게 된 것을 나누는 곳이에요.
          </p>
        </div>
        <RouterLink :to="writeLink" class="btn lounge-btn touch-btn" data-testid="s22-write">
          글쓰기
        </RouterLink>
      </header>

      <LoungeAuthNotice
        v-if="authStore.initialized && !authStore.isAuthenticated"
        reason="login"
        :message="
          mineRequested
            ? '내 글을 보려면 로그인해 주세요.'
            : '로그인하면 글을 쓰고 댓글·좋아요를 남길 수 있어요.'
        "
      />

      <section class="d-flex flex-column gap-3" aria-label="라운지 필터">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
          <div class="nav nav-pills lounge-tabs gap-1" role="group" aria-label="카테고리">
            <button
              v-for="tab in CATEGORY_TABS"
              :key="tab.key ?? 'all'"
              type="button"
              class="nav-link touch-btn"
              :class="{ active: category === tab.key }"
              :aria-pressed="category === tab.key"
              :data-testid="`s22-tab-${tab.key ?? 'all'}`"
              @click="selectCategory(tab.key)"
            >
              {{ tab.label }}
            </button>
          </div>
          <button
            v-if="authStore.isAuthenticated"
            type="button"
            class="btn btn-sm touch-btn"
            :class="mine ? 'lounge-btn' : 'btn-outline-light'"
            :aria-pressed="mine"
            data-testid="s22-mine"
            @click="toggleMine"
          >
            내 글
          </button>
        </div>

        <form
          class="d-flex gap-2"
          role="search"
          data-testid="s22-search"
          @submit.prevent="submitSearch"
        >
          <label for="s22-search-input" class="visually-hidden">제목·본문 검색</label>
          <input
            id="s22-search-input"
            v-model="searchInput"
            type="search"
            class="form-control lounge-input"
            placeholder="제목·본문 검색"
            :maxlength="SEARCH_MAX_LENGTH"
            data-testid="s22-search-input"
          />
          <button
            type="submit"
            class="btn btn-outline-light touch-btn text-nowrap"
            data-testid="s22-search-submit"
          >
            검색
          </button>
          <button
            v-if="searchQuery"
            type="button"
            class="btn btn-outline-light touch-btn text-nowrap"
            data-testid="s22-search-clear"
            @click="clearSearch"
          >
            지우기
          </button>
        </form>
      </section>

      <Panel v-if="loading" data-testid="s22-loading">
        <LoadingState label="라운지 글을 불러오는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="loadError" data-testid="s22-error">
        <ErrorState
          :error="loadError"
          title="라운지 글을 불러오지 못했어요"
          @retry="loadFirstPage"
        />
      </Panel>

      <Panel v-else-if="posts.length === 0" data-testid="s22-empty">
        <EmptyState
          :title="hasFilter ? '조건에 맞는 글이 없어요' : '아직 라운지에 글이 없어요'"
          :description="
            hasFilter
              ? '다른 카테고리나 검색어로 찾아보세요.'
              : '실험하다 궁금한 점이 생기면 첫 질문을 남겨 보세요.'
          "
        >
          <template #action>
            <RouterLink :to="writeLink" class="btn btn-outline-light btn-sm touch-btn">
              글쓰기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <section v-else class="d-flex flex-column gap-3" aria-label="라운지 글 목록">
        <ul class="list-unstyled d-flex flex-column gap-2 mb-0" data-testid="s22-list">
          <li v-for="post in posts" :key="post.id" class="post-card p-3" data-testid="s22-post">
            <div class="d-flex flex-wrap align-items-center gap-2 mb-1">
              <PostCategoryBadge :category="post.category" />
              <span
                v-if="post.category === 'question' && post.is_answered"
                class="badge answered-badge"
                data-testid="s22-answered"
              >
                채택 완료
              </span>
              <span v-if="post.has_simulator_state" class="badge sim-badge" data-testid="s22-sim">
                시뮬레이터 첨부
              </span>
            </div>
            <RouterLink
              :to="`/lounge/posts/${post.id}`"
              class="post-title h6 d-block mb-1 text-ink-strong text-decoration-none"
              data-testid="s22-post-link"
            >
              {{ post.title }}
            </RouterLink>
            <p v-if="post.excerpt" class="small text-ink-muted mb-2 post-excerpt">
              {{ post.excerpt }}
            </p>
            <div class="d-flex flex-wrap align-items-center gap-3 small text-ink-muted">
              <RouterLink
                v-if="post.author"
                :to="`/researchers/${encodeURIComponent(post.author.nickname)}`"
                class="author-link"
                data-testid="s22-author"
              >
                {{ post.author.nickname }}
              </RouterLink>
              <span v-else data-testid="s22-author-gone">탈퇴한 연구원</span>
              <time :datetime="post.created_at">{{ formatKstDateTime(post.created_at) }}</time>
              <span class="ms-auto d-flex gap-3" data-testid="s22-counts">
                <span
                  >좋아요 <span class="font-mono">{{ post.like_count ?? 0 }}</span></span
                >
                <span
                  >댓글 <span class="font-mono">{{ post.comment_count ?? 0 }}</span></span
                >
                <span
                  >조회 <span class="font-mono">{{ post.view_count ?? 0 }}</span></span
                >
              </span>
            </div>
          </li>
        </ul>

        <div v-if="moreError" class="more-error" data-testid="s22-more-error">
          <ErrorState :error="moreError" title="다음 글을 불러오지 못했어요" @retry="loadMore" />
        </div>
        <button
          v-else-if="nextCursor"
          type="button"
          class="btn btn-outline-light touch-btn align-self-center"
          :disabled="loadingMore"
          data-testid="s22-more"
          @click="loadMore"
        >
          {{ loadingMore ? "불러오는 중…" : "더 보기" }}
        </button>
      </section>
    </div>
  </div>
</template>

<style scoped>
.lounge-page {
  background:
    radial-gradient(
      circle at 82% 6%,
      color-mix(in srgb, var(--color-building-lounge) 14%, transparent),
      transparent 50%
    ),
    var(--color-base);
}

.lounge-dot {
  width: 0.7rem;
  height: 0.7rem;
  border-radius: 999px;
  background-color: var(--color-building-lounge);
  flex-shrink: 0;
}

.touch-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.lounge-btn {
  background-color: var(--color-building-lounge);
  border-color: var(--color-building-lounge);
  color: var(--color-base);
  font-weight: 700;
}

.lounge-tabs .nav-link {
  color: var(--color-ink-muted);
  border: 1px solid var(--color-line);
  background-color: var(--color-card);
}

.lounge-tabs .nav-link.active {
  color: var(--color-base);
  background-color: var(--color-building-lounge);
  border-color: var(--color-building-lounge);
  font-weight: 700;
}

.lounge-input {
  background-color: var(--color-device);
  border-color: var(--color-line);
  color: var(--color-ink-strong);
  min-height: 44px;
}

.lounge-input::placeholder {
  color: var(--color-ink-subtle);
}

.post-card,
.more-error {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.post-card:hover,
.post-card:focus-within {
  border-color: var(--color-building-lounge);
}

.post-title {
  word-break: keep-all;
  overflow-wrap: anywhere;
}

.post-title:hover,
.post-title:focus-visible {
  text-decoration: underline !important;
}

.post-excerpt {
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.author-link {
  color: var(--color-ink);
}

.answered-badge {
  background-color: color-mix(in srgb, var(--color-live) 20%, transparent);
  border: 1px solid var(--color-live);
  color: var(--color-ink-strong);
}

.sim-badge {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  color: var(--color-ink-muted);
}
</style>
