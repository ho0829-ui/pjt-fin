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
import AppIcon from "@/components/AppIcon.vue";
import BuildingScene from "@/components/BuildingScene.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import UserAvatar from "@/components/UserAvatar.vue";
import { avatarColor } from "@/components/avatarColor";
import { useAuthStore } from "@/stores/auth";
import { buildingColorVar } from "@/styles/tokens";
import { experimentSlugForType } from "@/views/experimentTypePicture";
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";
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
    "--tile": meta ? buildingColorVar(meta.building) : "var(--color-ink-muted)",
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
  <div class="page-shell accent-conference" data-testid="view-s30">
    <PageBar title="연구원 프로필" title-as="p" accent="var(--color-building-conference)" />

    <BuildingScene place="lounge" />
    <div class="page-body page-body--scene d-flex flex-column gap-4">
      <Panel v-if="loading" data-testid="s30-loading">
        <LoadingState label="연구원 정보를 불러오는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s30-not-found">
        <EmptyState
          title="없는 연구원이에요"
          description="닉네임이 바뀌었거나 탈퇴한 연구원일 수 있어요."
        >
          <template #action>
            <RouterLink to="/lounge" class="btn btn-outline-light" data-testid="s30-back-lounge">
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
        <header
          class="color-banner profile"
          :style="{ '--tile': avatarColor(profile.nickname) }"
          data-testid="s30-header"
        >
          <div class="d-flex flex-wrap align-items-center gap-3">
            <UserAvatar :nickname="profile.nickname" class="profile__avatar" />
            <div class="me-auto">
              <h1 class="profile__name mb-0" data-testid="s30-nickname">{{ profile.nickname }}</h1>
              <p v-if="joinedLabel" class="mb-0">{{ joinedLabel }}</p>
            </div>
            <RouterLink
              v-if="profile.is_me"
              to="/my-lab"
              class="btn btn-outline-light px-4"
              data-testid="s30-my-lab"
            >
              내 연구실로
            </RouterLink>
            <button
              v-else
              type="button"
              class="btn px-4"
              :class="profile.is_following ? 'btn-outline-light' : 'profile__follow'"
              :aria-pressed="profile.is_following === true"
              :aria-busy="followPending"
              data-testid="s30-follow"
              @click="toggleFollow"
            >
              {{ profile.is_following ? "팔로잉" : "팔로우" }}
            </button>
          </div>

          <dl class="profile__stats mb-0">
            <div>
              <dt>팔로워</dt>
              <dd class="profile__number" data-testid="s30-followers">
                {{ profile.followers_count }}
              </dd>
            </div>
            <div>
              <dt>팔로잉</dt>
              <dd class="profile__number" data-testid="s30-following">
                {{ profile.following_count }}
              </dd>
            </div>
            <div class="profile__progress">
              <dt>실험 진행</dt>
              <dd class="mb-0" data-testid="s30-progress">
                <strong>
                  완료 {{ profile.progress.completed }} / 전체 {{ profile.progress.total }}
                </strong>
                <div
                  class="profile__track"
                  role="progressbar"
                  :aria-valuenow="progressPercent"
                  aria-valuemin="0"
                  aria-valuemax="100"
                  aria-label="실험 진행률"
                >
                  <div :style="{ width: `${progressPercent}%` }" />
                </div>
              </dd>
            </div>
          </dl>
        </header>

        <section class="d-flex flex-column gap-3" aria-labelledby="s30-submissions-title">
          <h2 id="s30-submissions-title" class="section-title">채택된 실험</h2>
          <Panel v-if="submissions.length === 0" data-testid="s30-submissions-empty">
            <EmptyState title="아직 채택된 실험이 없어요" />
          </Panel>
          <ul v-else class="pic-grid">
            <li v-for="sub in submissions" :key="sub.id">
              <RouterLink
                :to="`/conference/${sub.id}`"
                class="pic-card"
                :style="badgeStyle(sub.type_key)"
                :data-testid="`s30-submission-${sub.id}`"
              >
                <span class="color-banner pic-card__banner">
                  <span class="pic-card__label">
                    {{ typeMeta(sub.type_key)?.label ?? sub.type_key }}
                  </span>
                  <ExperimentPicture :slug="experimentSlugForType(sub.type_key)" />
                </span>
                <span class="pic-card__body">
                  <span class="feed__title flex-grow-1">{{ sub.title }}</span>
                  <span class="count small text-ink-muted">
                    <AppIcon name="heart" />
                    <span class="visually-hidden">좋아요</span> {{ sub.like_count }}
                  </span>
                </span>
              </RouterLink>
            </li>
          </ul>
        </section>

        <section class="d-flex flex-column gap-3" aria-labelledby="s30-posts-title">
          <h2 id="s30-posts-title" class="section-title">라운지 글</h2>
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
          <ul v-else class="feed" data-testid="s30-posts">
            <li v-for="post in posts" :key="post.id">
              <RouterLink
                :to="`/lounge/posts/${post.id}`"
                class="feed__row post-row"
                :data-testid="`s30-post-${post.id}`"
              >
                <span
                  class="tag post-row__category"
                  :class="`post-row__category--${post.category}`"
                >
                  {{ CATEGORY_LABEL[post.category] ?? post.category }}
                </span>
                <span class="feed__title flex-grow-1">{{ post.title }}</span>
                <span class="count small text-ink-muted">
                  <AppIcon name="comment" />
                  <span class="visually-hidden">댓글</span> {{ post.comment_count ?? 0 }}
                </span>
                <span class="feed__chevron" aria-hidden="true" />
              </RouterLink>
            </li>
          </ul>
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
        class="btn btn-outline-light"
        data-testid="s30-login-link"
      >
        로그인
      </RouterLink>
    </div>
  </div>
</template>

<style scoped>
.profile {
  display: flex;
  flex-direction: column;
  gap: 1.75rem;
  padding: 1.5rem;
  border-radius: 1.5rem;
}

.profile__avatar {
  --tile-size: 5rem;

  color: var(--color-ink-strong);
  background: var(--color-card);
}

.profile__name {
  font-family: var(--font-body);
  font-size: 1.875rem;
  font-weight: 800;
  overflow-wrap: anywhere;
}

.profile__follow,
.profile__follow:hover {
  color: var(--color-card);
  font-weight: 700;
  background-color: var(--color-ink-strong);
}

.profile__stats {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem 2.5rem;
}

.profile__stats dt {
  font-size: 0.875rem;
  font-weight: 600;
}

.profile__number {
  margin: 0;
  font-size: 1.75rem;
  font-weight: 800;
  line-height: 1.2;
}

.profile__progress {
  flex: 1 1 14rem;
}

.profile__track {
  height: 0.625rem;
  margin-top: 0.625rem;
  overflow: hidden;
  background-color: color-mix(in srgb, var(--color-on-accent) 20%, transparent);
  border-radius: 999px;
}

.profile__track > div {
  height: 100%;
  background-color: var(--color-on-accent);
  border-radius: inherit;
}

.post-row.feed__row {
  min-height: 3.75rem;
}

.post-row__category--question {
  --tag: var(--color-building-lounge);
}

.post-row__category--free {
  --tag: var(--color-building-network);
}

.post-row__category--conference {
  --tag: var(--color-building-conference);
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
