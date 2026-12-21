<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute } from "vue-router";

import {
  followResearcher,
  getPostsByAuthor,
  getResearcherProfile,
  unfollowResearcher,
  type LoungePostListItem,
  type ResearcherProfile,
} from "@/api/conference";
import { normalizeApiError, type ApiError } from "@/api/errors";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";
import { buildingColorVar } from "@/styles/tokens";
import { typeMeta } from "@/views/S23-conference/galleryQuery";

const MAX_SUBMISSIONS = 6;
const MAX_POSTS = 5;
const NOTICE_MS = 4000;
const CATEGORY_LABEL: Record<string, string> = {
  question: "질문",
  free: "자유",
  conference: "학회",
};

const route = useRoute();
const authStore = useAuthStore();

const nickname = computed(() => String(route.params.nickname ?? ""));

const profile = ref<ResearcherProfile | null>(null);
const loading = ref(true);
const notFound = ref(false);
const loadError = ref<ApiError | null>(null);

const posts = ref<LoungePostListItem[]>([]);
const postsState = ref<"loading" | "ready" | "unavailable" | "error">("loading");

const followPending = ref(false);
const notice = ref<{ text: string; login: boolean } | null>(null);

let loadSeq = 0;
let noticeTimer: ReturnType<typeof setTimeout> | null = null;

const submissions = computed(() =>
  (profile.value?.accepted_submissions ?? []).slice(0, MAX_SUBMISSIONS),
);
const progressPercent = computed(() => {
  const p = profile.value?.progress;
  if (!p || p.total <= 0) return 0;
  return Math.min(100, Math.round((p.completed / p.total) * 100));
});
const JOINED_FORMAT = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
const joinedLabel = computed(() => {
  const raw = profile.value?.joined_at;
  if (!raw) return "";
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return "";
  const parts = Object.fromEntries(JOINED_FORMAT.formatToParts(d).map((p) => [p.type, p.value]));
  return `${parts.year}.${parts.month}.${parts.day} 합류`;
});
const loginLink = computed(() => ({ path: "/login", query: { redirect: route.fullPath } }));

function badgeStyle(typeKey: string) {
  const meta = typeMeta(typeKey);
  return {
    "--badge-color": meta ? buildingColorVar(meta.building) : "var(--color-ink-muted)",
  };
}

async function loadPosts(seq: number, name: string): Promise<void> {
  postsState.value = "loading";
  try {
    const list = await getPostsByAuthor(name, MAX_POSTS);
    if (seq !== loadSeq) return;
    posts.value = list;
    postsState.value = "ready";
  } catch (err) {
    if (seq !== loadSeq) return;
    const e = normalizeApiError(err);
    posts.value = [];
    postsState.value = e.status === 404 || e.status === 501 ? "unavailable" : "error";
  }
}

async function loadProfile(): Promise<void> {
  const seq = ++loadSeq;
  const name = nickname.value;
  loading.value = true;
  notFound.value = false;
  loadError.value = null;
  profile.value = null;
  followPending.value = false;
  try {
    const data = await getResearcherProfile(name);
    if (seq !== loadSeq) return;
    profile.value = data;
    void loadPosts(seq, data.nickname);
  } catch (err) {
    if (seq !== loadSeq) return;
    const e = normalizeApiError(err);
    if (e.status === 404) notFound.value = true;
    else loadError.value = e;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

watch(nickname, () => void loadProfile(), { immediate: true });

function showNotice(text: string, login = false): void {
  notice.value = { text, login };
  if (noticeTimer) clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => {
    notice.value = null;
    noticeTimer = null;
  }, NOTICE_MS);
}

async function toggleFollow(): Promise<void> {
  const current = profile.value;
  if (!current || current.is_me) return;
  if (!authStore.isAuthenticated) {
    showNotice("로그인하면 연구원을 팔로우할 수 있어요.", true);
    return;
  }
  if (followPending.value) return;

  const before = {
    is_following: current.is_following,
    followers_count: current.followers_count,
  };
  const willFollow = !current.is_following;
  // 요청 중에 다른 프로필로 옮겨 가면(같은 컴포넌트 재사용) 응답을 새 프로필에 반영하지 않는다.
  const seq = loadSeq;
  followPending.value = true;
  profile.value = {
    ...current,
    is_following: willFollow,
    followers_count: Math.max(0, current.followers_count + (willFollow ? 1 : -1)),
  };
  try {
    if (willFollow) {
      const result = await followResearcher(current.nickname);
      if (seq !== loadSeq) return;
      if (profile.value) {
        profile.value = {
          ...profile.value,
          is_following: result.following,
          followers_count: result.followers_count,
        };
      }
    } else {
      await unfollowResearcher(current.nickname);
    }
  } catch (err) {
    if (seq !== loadSeq) return;
    if (profile.value) profile.value = { ...profile.value, ...before };
    const e = normalizeApiError(err);
    if (e.status === 401) showNotice("로그인이 필요해요. 다시 로그인해 주세요.", true);
    else showNotice("팔로우를 반영하지 못했어요. 잠시 후 다시 시도해 주세요.");
  } finally {
    if (seq === loadSeq) followPending.value = false;
  }
}

onBeforeUnmount(() => {
  loadSeq += 1;
  if (noticeTimer) clearTimeout(noticeTimer);
});
</script>

<template>
  <div class="researcher-page min-vh-100 py-4" data-testid="view-s30">
    <div class="container-xl d-flex flex-column gap-4">
      <Panel v-if="loading" data-testid="s30-loading">
        <LoadingState label="연구원 정보를 불러오는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s30-not-found">
        <EmptyState
          title="없는 연구원이에요"
          description="닉네임이 바뀌었거나 탈퇴한 연구원일 수 있어요."
        >
          <template #action>
            <RouterLink
              to="/lounge"
              class="btn btn-outline-light btn-sm touch-btn"
              data-testid="s30-back-lounge"
            >
              라운지로 가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s30-error">
        <ErrorState
          :error="loadError"
          title="연구원 정보를 불러오지 못했어요"
          @retry="loadProfile"
        />
      </Panel>

      <template v-else-if="profile">
        <Panel class="p-4" data-testid="s30-header">
          <div class="d-flex flex-wrap align-items-start justify-content-between gap-3">
            <div class="d-flex flex-column gap-1">
              <p class="small text-ink-muted mb-0">연구원</p>
              <h1 class="h3 mb-0 page-title" data-testid="s30-nickname">{{ profile.nickname }}</h1>
              <p v-if="joinedLabel" class="small text-ink-subtle mb-0">{{ joinedLabel }}</p>
            </div>
            <RouterLink
              v-if="profile.is_me"
              to="/my-lab"
              class="btn btn-outline-light btn-sm touch-btn"
              data-testid="s30-my-lab"
            >
              내 연구실로
            </RouterLink>
            <button
              v-else
              type="button"
              class="btn btn-sm touch-btn follow-btn"
              :class="profile.is_following ? 'is-following' : ''"
              :aria-pressed="profile.is_following === true"
              :aria-busy="followPending"
              data-testid="s30-follow"
              @click="toggleFollow"
            >
              {{ profile.is_following ? "팔로잉" : "팔로우" }}
            </button>
          </div>

          <dl class="d-flex flex-wrap gap-4 mt-3 mb-0">
            <div>
              <dt class="small text-ink-muted fw-normal">팔로워</dt>
              <dd class="h5 mb-0 text-ink-strong" data-testid="s30-followers">
                {{ profile.followers_count }}
              </dd>
            </div>
            <div>
              <dt class="small text-ink-muted fw-normal">팔로잉</dt>
              <dd class="h5 mb-0 text-ink-strong" data-testid="s30-following">
                {{ profile.following_count }}
              </dd>
            </div>
            <div class="flex-grow-1 progress-box">
              <dt class="small text-ink-muted fw-normal">실험 진행</dt>
              <dd class="mb-0" data-testid="s30-progress">
                <span class="small text-ink">
                  완료 {{ profile.progress.completed }} / 전체 {{ profile.progress.total }}
                </span>
                <div
                  class="progress mt-1 progress-track"
                  role="progressbar"
                  :aria-valuenow="progressPercent"
                  aria-valuemin="0"
                  aria-valuemax="100"
                  aria-label="실험 진행률"
                >
                  <div
                    class="progress-bar progress-fill"
                    :style="{ width: `${progressPercent}%` }"
                  />
                </div>
              </dd>
            </div>
          </dl>
        </Panel>

        <section class="d-flex flex-column gap-3" aria-labelledby="s30-submissions-title">
          <h2 id="s30-submissions-title" class="h5 mb-0 text-ink-strong">채택된 실험</h2>
          <Panel v-if="submissions.length === 0" data-testid="s30-submissions-empty">
            <EmptyState title="아직 채택된 실험이 없어요" />
          </Panel>
          <div v-else class="row row-cols-1 row-cols-md-2 row-cols-lg-3 g-3">
            <div v-for="sub in submissions" :key="sub.id" class="col">
              <RouterLink
                :to="`/conference/${sub.id}`"
                class="card h-100 text-decoration-none sub-card"
                :data-testid="`s30-submission-${sub.id}`"
              >
                <div class="card-body d-flex flex-column gap-2">
                  <span
                    class="type-badge align-self-start small fw-semibold"
                    :style="badgeStyle(sub.type_key)"
                  >
                    {{ typeMeta(sub.type_key)?.label ?? sub.type_key }}
                  </span>
                  <span class="fw-semibold text-ink-strong">{{ sub.title }}</span>
                  <span class="small text-ink-muted">좋아요 {{ sub.like_count }}</span>
                </div>
              </RouterLink>
            </div>
          </div>
        </section>

        <section class="d-flex flex-column gap-3" aria-labelledby="s30-posts-title">
          <h2 id="s30-posts-title" class="h5 mb-0 text-ink-strong">라운지 글</h2>
          <Panel v-if="postsState === 'loading'" data-testid="s30-posts-loading">
            <LoadingState label="글을 불러오는 중…" />
          </Panel>
          <Panel v-else-if="postsState === 'unavailable'" data-testid="s30-posts-unavailable">
            <EmptyState title="라운지 글 목록은 준비 중이에요" />
          </Panel>
          <Panel v-else-if="postsState === 'error'" data-testid="s30-posts-error">
            <EmptyState title="글을 불러오지 못했어요" description="잠시 후 다시 열어 주세요." />
          </Panel>
          <Panel v-else-if="posts.length === 0" data-testid="s30-posts-empty">
            <EmptyState title="아직 쓴 글이 없어요" />
          </Panel>
          <Panel v-else class="p-0">
            <ul class="list-unstyled mb-0" data-testid="s30-posts">
              <li v-for="post in posts" :key="post.id" class="post-row">
                <RouterLink
                  :to="`/lounge/posts/${post.id}`"
                  class="d-flex align-items-center gap-3 px-3 py-2 text-decoration-none"
                  :data-testid="`s30-post-${post.id}`"
                >
                  <span class="small text-ink-muted category flex-shrink-0">
                    {{ CATEGORY_LABEL[post.category] ?? post.category }}
                  </span>
                  <span class="text-ink flex-grow-1 text-truncate">{{ post.title }}</span>
                  <span class="small text-ink-subtle text-nowrap flex-shrink-0"
                    >댓글 {{ post.comment_count ?? 0 }}</span
                  >
                </RouterLink>
              </li>
            </ul>
          </Panel>
        </section>
      </template>
    </div>

    <div
      v-if="notice"
      class="s30-notice panel px-3 py-2 d-flex align-items-center gap-3"
      role="status"
      aria-live="polite"
      data-testid="s30-notice"
    >
      <span class="small text-ink">{{ notice.text }}</span>
      <RouterLink
        v-if="notice.login"
        :to="loginLink"
        class="btn btn-outline-light btn-sm touch-btn"
        data-testid="s30-login-link"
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

.follow-btn {
  color: var(--color-base);
  background-color: var(--color-building-conference);
  border: 1px solid var(--color-building-conference);
  min-width: 6rem;
}

.follow-btn.is-following {
  color: var(--color-building-conference);
  background-color: transparent;
}

.progress-box {
  min-width: 12rem;
  max-width: 24rem;
}

.progress-track {
  height: 0.5rem;
  background-color: var(--color-line);
}

.progress-fill {
  background-color: var(--color-building-conference);
}

.type-badge {
  color: var(--badge-color);
  border: 1px solid var(--badge-color);
  border-radius: var(--panel-radius-sm);
  padding: 0.1rem 0.5rem;
}

.sub-card:hover,
.sub-card:focus-visible {
  border-color: var(--color-building-conference);
}

.post-row + .post-row {
  border-top: 1px solid var(--color-line);
}

.post-row a:hover .text-ink,
.post-row a:focus-visible .text-ink {
  color: var(--color-ink-strong);
  text-decoration: underline;
}

.category {
  min-width: 2.5rem;
}

.s30-notice {
  position: fixed;
  left: 50%;
  bottom: 1.5rem;
  transform: translateX(-50%);
  z-index: 1080;
  max-width: calc(100vw - 2rem);
}
</style>
