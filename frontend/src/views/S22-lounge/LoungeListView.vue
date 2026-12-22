<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter, type LocationQueryRaw } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import { isPostCategory, listPosts, type PostCategory, type PostListItem } from "@/api/lounge";
import AppIcon from "@/components/AppIcon.vue";
import BuildingScene from "@/components/BuildingScene.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import UserAvatar from "@/components/UserAvatar.vue";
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
  <div class="page-shell accent-lounge" data-testid="view-s22">
    <PageBar
      title="연구원 라운지"
      eyebrow="실험하다 막힌 점을 묻고, 알게 된 것을 나누는 곳이에요."
      accent="var(--color-building-lounge)"
    >
      <RouterLink :to="writeLink" class="btn btn-light" data-testid="s22-write">
        글쓰기
      </RouterLink>
    </PageBar>

    <BuildingScene place="lounge" />
    <div class="page-body page-body--scene d-flex flex-column gap-4">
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
          <div class="segment" role="group" aria-label="카테고리">
            <button
              v-for="tab in CATEGORY_TABS"
              :key="tab.key ?? 'all'"
              type="button"
              :class="{ 'is-active': category === tab.key }"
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
            class="btn"
            :class="mine ? 'btn-light' : 'btn-outline-light'"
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
          <span class="search-field">
            <AppIcon name="search" />
            <input
              id="s22-search-input"
              v-model="searchInput"
              type="search"
              class="form-control"
              placeholder="제목·본문 검색"
              :maxlength="SEARCH_MAX_LENGTH"
              data-testid="s22-search-input"
            />
          </span>
          <button
            type="submit"
            class="btn btn-outline-light text-nowrap"
            data-testid="s22-search-submit"
          >
            검색
          </button>
          <button
            v-if="searchQuery"
            type="button"
            class="btn btn-outline-light text-nowrap"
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
            <RouterLink :to="writeLink" class="btn btn-light"> 글쓰기 </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <section v-else class="d-flex flex-column gap-3" aria-label="라운지 글 목록">
        <ul class="feed" data-testid="s22-list">
          <li v-for="post in posts" :key="post.id" data-testid="s22-post">
            <div class="feed__row post-row">
              <UserAvatar :nickname="post.author?.nickname" />
              <div class="feed__text">
                <RouterLink
                  :to="`/lounge/posts/${post.id}`"
                  class="feed__title stretched-link"
                  data-testid="s22-post-link"
                >
                  {{ post.title }}
                </RouterLink>
                <p v-if="post.excerpt" class="post-excerpt text-ink mb-0">{{ post.excerpt }}</p>
                <div class="feed__meta mt-1">
                  <PostCategoryBadge :category="post.category" />
                  <span
                    v-if="post.category === 'question' && post.is_answered"
                    class="tag tag--good"
                    data-testid="s22-answered"
                  >
                    채택 완료
                  </span>
                  <span v-if="post.has_simulator_state" class="tag" data-testid="s22-sim">
                    시뮬레이터 첨부
                  </span>
                  <RouterLink
                    v-if="post.author"
                    :to="`/researchers/${encodeURIComponent(post.author.nickname)}`"
                    class="author-link above-link"
                    data-testid="s22-author"
                  >
                    {{ post.author.nickname }}
                  </RouterLink>
                  <span v-else data-testid="s22-author-gone">탈퇴한 연구원</span>
                  <time :datetime="post.created_at">{{ formatKstDateTime(post.created_at) }}</time>
                </div>
              </div>
              <span class="post-counts" data-testid="s22-counts">
                <span class="count">
                  <AppIcon name="heart" />
                  <span class="visually-hidden">좋아요</span> {{ post.like_count ?? 0 }}
                </span>
                <span class="count">
                  <AppIcon name="comment" />
                  <span class="visually-hidden">댓글</span> {{ post.comment_count ?? 0 }}
                </span>
                <span class="post-counts__views">조회 {{ post.view_count ?? 0 }}</span>
              </span>
            </div>
          </li>
        </ul>

        <div v-if="moreError" class="panel" data-testid="s22-more-error">
          <ErrorState :error="moreError" title="다음 글을 불러오지 못했어요" @retry="loadMore" />
        </div>
        <button
          v-else-if="nextCursor"
          type="button"
          class="btn btn-outline-light align-self-center px-4"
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
.search-field {
  position: relative;
  flex: 1 1 auto;
}

.search-field > svg {
  position: absolute;
  top: 50%;
  left: 1rem;
  color: var(--color-ink-subtle);
  translate: 0 -50%;
}

.search-field > input {
  padding-left: 2.75rem;
  background-color: var(--color-card);
}

.post-row {
  align-items: flex-start;
  padding-block: 1.125rem;
}

.post-excerpt {
  display: -webkit-box;
  overflow: hidden;
  font-size: 0.9375rem;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow-wrap: anywhere;
}

.author-link {
  color: var(--color-ink);
  font-weight: 600;
  text-decoration: none;
}

.author-link:hover {
  text-decoration: underline;
}

.post-counts {
  display: grid;
  flex-shrink: 0;
  grid-template-columns: repeat(2, 2.75rem);
  gap: 0.375rem 0.5rem;
  align-items: center;
  color: var(--color-ink-muted);
  font-size: 0.875rem;
  font-weight: 600;
}

.post-counts__views {
  grid-column: 1 / -1;
  font-size: 0.8125rem;
  font-weight: 400;
}

@media (max-width: 575.98px) {
  .post-row {
    flex-wrap: wrap;
  }

  .post-row > .feed__text {
    flex-basis: calc(100% - 4rem);
  }

  .post-counts {
    display: flex;
    gap: 1rem;
    margin-left: 3.875rem;
  }
}
</style>
