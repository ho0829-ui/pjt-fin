<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import {
  deleteSubmission,
  getSubmission,
  likeSubmission,
  unlikeSubmission,
  type SubmissionDetail,
} from "@/api/conference";
import { normalizeApiError, type ApiError } from "@/api/errors";
import AppIcon from "@/components/AppIcon.vue";
import MarkdownView from "@/components/markdown/MarkdownView.vue";
import PageBar from "@/components/PageBar.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import UserAvatar from "@/components/UserAvatar.vue";
import { useAuthStore } from "@/stores/auth";
import { buildingColorVar } from "@/styles/tokens";
import LoungeAuthNotice from "@/views/S22-lounge/LoungeAuthNotice.vue";
import { formatKstDateTime, parsePostId } from "@/views/S22-lounge/loungeFormat";
import { typeMeta } from "@/views/S23-conference/galleryQuery";

import ConfigSimulator from "./ConfigSimulator.vue";
import { canEdit, describeSubmissionError, REVIEW_NOTICE } from "./submissionFormat";

const MY_SUBMISSIONS = { path: "/my-lab", query: { tab: "submissions" } };

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const submissionId = computed(() => parsePostId(route.params.id));

const submission = ref<SubmissionDetail | null>(null);
const loading = ref(true);
const notFound = ref(false);
const loadError = ref<ApiError | null>(null);

// 서버 응답 필드는 readonly라 화면에서 바뀌는 값은 따로 둔다.
const liked = ref(false);
const likeCount = ref(0);
const likeBusy = ref(false);
const deleting = ref(false);
const loginPrompt = ref(false);
const actionError = ref<string | null>(null);

let loadSeq = 0;

const meta = computed(() => typeMeta(submission.value?.type_key ?? ""));
const typeTagStyle = computed(() =>
  meta.value ? { "--tag": buildingColorVar(meta.value.building) } : undefined,
);
const accepted = computed(() => submission.value?.status === "accepted");
const isMine = computed(() => {
  const nickname = authStore.me?.nickname;
  return nickname !== undefined && submission.value?.author?.nickname === nickname;
});
const editable = computed(
  () => submission.value !== null && isMine.value && canEdit(submission.value.status),
);

async function load(): Promise<void> {
  const seq = ++loadSeq;
  loading.value = true;
  notFound.value = false;
  loadError.value = null;
  submission.value = null;
  loginPrompt.value = false;
  actionError.value = null;
  likeBusy.value = false;
  deleting.value = false;

  const id = submissionId.value;
  if (id === null) {
    notFound.value = true;
    loading.value = false;
    return;
  }

  // 미채택 제출물은 작성자에게만 보이므로 세션 복구를 기다린다.
  await authStore.ready;
  if (seq !== loadSeq) return;
  try {
    const detail = await getSubmission(id);
    if (seq !== loadSeq) return;
    submission.value = detail;
    liked.value = detail.liked_by_me;
    likeCount.value = detail.like_count;
  } catch (err: unknown) {
    if (seq !== loadSeq) return;
    const apiError = normalizeApiError(err);
    if (apiError.status === 404) notFound.value = true;
    else loadError.value = apiError;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

/** 동작 실패 안내. 로그인이 풀렸으면 로그인 링크를 보여 준다. */
function showActionError(err: unknown): void {
  const apiError = normalizeApiError(err);
  if (apiError.status === 401) loginPrompt.value = true;
  else actionError.value = describeSubmissionError(apiError);
}

async function toggleLike(): Promise<void> {
  const id = submissionId.value;
  if (id === null || likeBusy.value) return;
  actionError.value = null;
  loginPrompt.value = !authStore.isAuthenticated;
  if (loginPrompt.value) return;

  const seq = loadSeq;
  const before = { liked: liked.value, count: likeCount.value };
  likeBusy.value = true;
  liked.value = !before.liked;
  likeCount.value = Math.max(0, before.count + (before.liked ? -1 : 1));
  try {
    if (before.liked) {
      await unlikeSubmission(id);
    } else {
      const result = await likeSubmission(id);
      if (seq !== loadSeq) return;
      liked.value = result.liked;
      likeCount.value = result.like_count;
    }
  } catch (err: unknown) {
    if (seq !== loadSeq) return;
    liked.value = before.liked;
    likeCount.value = before.count;
    showActionError(err);
  } finally {
    if (seq === loadSeq) likeBusy.value = false;
  }
}

async function onDelete(): Promise<void> {
  const id = submissionId.value;
  if (id === null || deleting.value) return;
  if (!window.confirm("이 제출물을 삭제할까요? 삭제하면 되돌릴 수 없어요.")) return;
  const seq = loadSeq;
  deleting.value = true;
  actionError.value = null;
  try {
    await deleteSubmission(id);
    if (seq === loadSeq) void router.replace(MY_SUBMISSIONS);
  } catch (err: unknown) {
    if (seq !== loadSeq) return;
    if (normalizeApiError(err).status === 409) {
      // 보는 사이에 채택됐다. 새 상태를 다시 읽고 이유를 알린다.
      await load();
      actionError.value = "그사이 채택돼서 삭제할 수 없어요.";
      return;
    }
    showActionError(err);
  } finally {
    if (seq === loadSeq) deleting.value = false;
  }
}

watch(submissionId, () => void load(), { immediate: true });

onBeforeUnmount(() => {
  loadSeq += 1;
});
</script>

<template>
  <div class="page-shell accent-conference" data-testid="view-s28">
    <PageBar
      title="학회장"
      title-as="p"
      accent="var(--color-building-conference)"
      back-to="/conference"
      back-label="학회장"
      back-testid="s28-back"
    />

    <div class="page-body d-flex flex-column gap-4">
      <Panel v-if="loading" data-testid="s28-loading">
        <LoadingState label="제출물을 불러오는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s28-not-found">
        <EmptyState
          title="제출물을 찾을 수 없어요"
          description="삭제됐거나 아직 공개되지 않은 제출물이에요."
        >
          <template #action>
            <RouterLink to="/conference" class="btn btn-outline-light btn-sm">
              학회장으로 돌아가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s28-error">
        <ErrorState :error="loadError" title="제출물을 불러오지 못했어요" @retry="load" />
      </Panel>

      <template v-else-if="submission">
        <Panel as="article" class="d-flex flex-column gap-3" data-testid="s28-submission">
          <div
            v-if="!accepted"
            class="tint-box d-flex flex-column gap-1 px-4 py-3"
            role="status"
            data-testid="s28-status"
          >
            <p class="mb-0 d-flex flex-wrap align-items-center gap-2">
              <span
                class="tag"
                :class="submission.status === 'rejected' ? 'tag--bad' : 'tag--wait'"
              >
                {{ submission.status === "rejected" ? "반려" : "검수 중" }}
              </span>
              <span class="small text-ink">
                {{
                  submission.status === "rejected"
                    ? "고쳐서 다시 내면 한 번 더 검수해요."
                    : REVIEW_NOTICE
                }}
              </span>
              <RouterLink
                v-if="isMine"
                :to="MY_SUBMISSIONS"
                class="notice-link small"
                data-testid="s28-my-submissions"
              >
                내 제출물 보기
              </RouterLink>
            </p>
            <p
              v-if="submission.review_note"
              class="small text-ink mb-0"
              data-testid="s28-review-note"
            >
              검수 의견: <span class="review-note">{{ submission.review_note }}</span>
            </p>
          </div>

          <header class="d-flex flex-wrap align-items-start justify-content-between gap-3">
            <div class="d-flex flex-column gap-2 head-text">
              <span class="tag align-self-start" :style="typeTagStyle" data-testid="s28-type">
                {{ meta?.label ?? submission.type_key }}
              </span>
              <h1 class="submission-title mb-0" data-testid="s28-title">{{ submission.title }}</h1>
              <div class="d-flex align-items-center gap-3">
                <UserAvatar :nickname="submission.author?.nickname" />
                <div class="feed__text">
                  <RouterLink
                    v-if="submission.author"
                    :to="`/researchers/${encodeURIComponent(submission.author.nickname)}`"
                    class="author-link fw-bold"
                    data-testid="s28-author"
                  >
                    {{ submission.author.nickname }}
                  </RouterLink>
                  <span v-else>탈퇴한 연구원</span>
                  <span class="feed__meta">
                    <time :datetime="submission.created_at">
                      {{ formatKstDateTime(submission.created_at) }}
                    </time>
                  </span>
                </div>
              </div>
            </div>

            <div class="d-flex flex-wrap gap-2">
              <button
                v-if="accepted"
                type="button"
                class="btn gap-2"
                :class="liked ? 'btn-light' : 'btn-outline-light'"
                :aria-pressed="liked"
                :aria-busy="likeBusy"
                data-testid="s28-like"
                @click="toggleLike"
              >
                <AppIcon :name="liked ? 'heart-fill' : 'heart'" />
                좋아요 <span data-testid="s28-like-count">{{ likeCount }}</span>
              </button>
              <RouterLink
                v-if="submission.post_id !== null"
                :to="`/lounge/posts/${submission.post_id}`"
                class="btn btn-outline-light gap-2"
                data-testid="s28-discussion"
              >
                <AppIcon name="comment" />
                라운지 토론 보기
              </RouterLink>
              <template v-if="editable">
                <RouterLink
                  :to="{ path: '/conference/submit', query: { edit: String(submission.id) } }"
                  class="btn btn-outline-light"
                  data-testid="s28-edit"
                >
                  수정
                </RouterLink>
                <button
                  type="button"
                  class="btn btn-outline-light"
                  :disabled="deleting"
                  data-testid="s28-delete"
                  @click="onDelete"
                >
                  {{ deleting ? "삭제 중…" : "삭제" }}
                </button>
              </template>
            </div>
          </header>

          <LoungeAuthNotice
            v-if="loginPrompt"
            reason="login"
            message="로그인하면 좋아요를 누를 수 있어요."
          />
          <p
            v-if="actionError"
            class="small text-danger mb-0"
            role="alert"
            data-testid="s28-action-error"
          >
            {{ actionError }}
          </p>

          <MarkdownView :source="submission.abstract" class="abstract" data-testid="s28-abstract" />
        </Panel>

        <ConfigSimulator
          :key="`${submission.id}-${submission.updated_at}`"
          :type-key="submission.type_key"
          :config="submission.config"
          reset-label="제출한 설정으로 되돌리기"
        >
          <div>
            <h2 class="section-title">바로 실행해 보기</h2>
            <p class="small text-ink-muted mb-0">값을 바꿔 봐도 제출한 설정은 그대로예요.</p>
          </div>
        </ConfigSimulator>
      </template>
    </div>
  </div>
</template>

<style scoped>
.head-text {
  flex: 1 1 24rem;
  min-width: 0;
}

.submission-title {
  color: var(--color-ink-strong);
  font-family: var(--font-body);
  font-size: 1.5rem;
  font-weight: 800;
  line-height: 1.4;
  word-break: keep-all;
  overflow-wrap: anywhere;
}

.author-link {
  color: var(--color-ink-strong);
  text-decoration: none;
}

.author-link:hover {
  text-decoration: underline;
}

.abstract {
  max-width: 60rem;
}

.abstract :deep(> :last-child) {
  margin-bottom: 0;
}

.review-note {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
