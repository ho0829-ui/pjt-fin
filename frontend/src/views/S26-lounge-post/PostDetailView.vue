<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { normalizeApiError, type ApiError } from "@/api/errors";
import {
  acceptComment,
  clearAcceptedComment,
  createComment,
  deleteComment,
  deletePost,
  getPost,
  likePost,
  listComments,
  unlikePost,
  type LoungeComment,
  type PostDetail,
} from "@/api/lounge";
import MarkdownView from "@/components/markdown/MarkdownView.vue";
import Panel from "@/components/Panel.vue";
import RecommendationList from "@/components/recommendation/RecommendationList.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";

import LoungeAuthNotice from "../S22-lounge/LoungeAuthNotice.vue";
import {
  COMMENT_BODY_MAX_LENGTH,
  describeWriteError,
  formatKstDateTime,
  parsePostId,
} from "../S22-lounge/loungeFormat";
import PostCategoryBadge from "../S22-lounge/PostCategoryBadge.vue";
import SimulatorStatePreview from "../S22-lounge/SimulatorStatePreview.vue";
import CommentItem from "./CommentItem.vue";

interface CommentThread {
  comment: LoungeComment;
  replies: LoungeComment[];
}

const route = useRoute();
const router = useRouter();
const authStore = useAuthStore();

const postId = computed(() => parsePostId(route.params.id));

const post = ref<PostDetail | null>(null);
const loading = ref(true);
const notFound = ref(false);
const loadError = ref<ApiError | null>(null);

// 서버 응답 필드는 readonly라 화면에서 바뀌는 값은 따로 둔다.
const liked = ref(false);
const likeCount = ref(0);
const likeBusy = ref(false);
const commentCount = ref(0);
const acceptedId = ref<number | null>(null);
const acceptBusy = ref(false);
const deletingPost = ref(false);

const comments = ref<LoungeComment[]>([]);
const commentsCursor = ref<string | null>(null);
const commentsLoading = ref(false);
const commentsMoreLoading = ref(false);
const commentsError = ref<ApiError | null>(null);

const newComment = ref("");
const submittingComment = ref(false);
const commentFormError = ref<string | null>(null);

const replyTarget = ref<LoungeComment | null>(null);
const replyText = ref("");
const submittingReply = ref(false);
const replyError = ref<string | null>(null);

/** 좋아요·채택·삭제 같은 동작의 안내(비로그인·실패) */
const authPrompt = ref<"login" | "verify" | null>(null);
const actionError = ref<string | null>(null);

let loadSeq = 0;
let disposed = false;

const myNickname = computed(() => authStore.me?.nickname ?? null);
const canWrite = computed(() => authStore.isAuthenticated && authStore.me?.email_verified === true);
const canAccept = computed(
  () => post.value?.category === "question" && post.value.is_mine === true && canWrite.value,
);

const threads = computed<CommentThread[]>(() => {
  const roots: CommentThread[] = [];
  const byId = new Map<number, CommentThread>();
  for (const comment of comments.value) {
    if (comment.parent_id == null) {
      const thread = { comment, replies: [] };
      byId.set(comment.id, thread);
      roots.push(thread);
    }
  }
  for (const comment of comments.value) {
    if (comment.parent_id == null) continue;
    const parent = byId.get(comment.parent_id);
    if (parent) parent.replies.push(comment);
    else roots.push({ comment, replies: [] });
  }
  return roots;
});

function isMine(comment: LoungeComment): boolean {
  return (
    !comment.is_deleted &&
    myNickname.value !== null &&
    comment.author?.nickname === myNickname.value
  );
}

function requireWriter(): boolean {
  if (!authStore.isAuthenticated) {
    authPrompt.value = "login";
    return false;
  }
  if (authStore.me?.email_verified !== true) {
    authPrompt.value = "verify";
    return false;
  }
  authPrompt.value = null;
  return true;
}

function applyPost(detail: PostDetail): void {
  post.value = detail;
  liked.value = detail.liked_by_me === true;
  likeCount.value = detail.like_count ?? 0;
  commentCount.value = detail.comment_count ?? 0;
  acceptedId.value = detail.accepted_comment_id;
}

async function loadComments(): Promise<void> {
  const id = postId.value;
  if (id === null) return;
  const mySeq = loadSeq;
  commentsLoading.value = true;
  commentsError.value = null;
  try {
    const page = await listComments(id);
    if (disposed || mySeq !== loadSeq) return;
    comments.value = page.items;
    commentsCursor.value = page.nextCursor;
  } catch (err: unknown) {
    if (disposed || mySeq !== loadSeq) return;
    commentsError.value = normalizeApiError(err);
  } finally {
    if (!disposed && mySeq === loadSeq) commentsLoading.value = false;
  }
}

async function loadMoreComments(): Promise<void> {
  const id = postId.value;
  if (id === null || !commentsCursor.value || commentsMoreLoading.value) return;
  const mySeq = loadSeq;
  commentsMoreLoading.value = true;
  commentsError.value = null;
  try {
    const page = await listComments(id, { cursor: commentsCursor.value });
    if (disposed || mySeq !== loadSeq) return;
    const seen = new Set(comments.value.map((c) => c.id));
    // 그사이 새로 쓴 댓글이 앞 쪽 끝에 붙어 있을 수 있으므로 서버 순서(id 오름차순)로 다시 맞춘다.
    comments.value = [...comments.value, ...page.items.filter((c) => !seen.has(c.id))].sort(
      (a, b) => a.id - b.id,
    );
    commentsCursor.value = page.nextCursor;
  } catch (err: unknown) {
    if (disposed || mySeq !== loadSeq) return;
    commentsError.value = normalizeApiError(err);
  } finally {
    if (!disposed && mySeq === loadSeq) commentsMoreLoading.value = false;
  }
}

async function loadPost(): Promise<void> {
  const mySeq = ++loadSeq;
  loading.value = true;
  notFound.value = false;
  loadError.value = null;
  post.value = null;
  comments.value = [];
  commentsCursor.value = null;
  // 이전 글의 댓글 요청은 seq가 달라 버려지므로 그 플래그도 여기서 내린다.
  commentsLoading.value = false;
  commentsMoreLoading.value = false;
  commentsError.value = null;
  authPrompt.value = null;
  actionError.value = null;
  replyTarget.value = null;

  const id = postId.value;
  if (id === null) {
    notFound.value = true;
    loading.value = false;
    return;
  }

  // liked_by_me·is_mine은 로그인 여부에 따라 달라지므로 세션 복구를 기다린다.
  await authStore.ready;
  if (disposed || mySeq !== loadSeq) return;

  try {
    const detail = await getPost(id);
    if (disposed || mySeq !== loadSeq) return;
    applyPost(detail);
  } catch (err: unknown) {
    if (disposed || mySeq !== loadSeq) return;
    const apiError = normalizeApiError(err);
    if (apiError.status === 404 || apiError.code === "NOT_FOUND") notFound.value = true;
    else loadError.value = apiError;
    return;
  } finally {
    if (!disposed && mySeq === loadSeq) loading.value = false;
  }
  void loadComments();
}

async function toggleLike(): Promise<void> {
  const id = postId.value;
  if (!post.value || id === null || likeBusy.value) return;
  if (!requireWriter()) return;

  likeBusy.value = true;
  actionError.value = null;
  const prevLiked = liked.value;
  const prevCount = likeCount.value;
  liked.value = !prevLiked;
  likeCount.value = Math.max(0, prevCount + (prevLiked ? -1 : 1));
  try {
    if (prevLiked) {
      await unlikePost(id);
    } else {
      const result = await likePost(id);
      liked.value = result.liked;
      likeCount.value = result.like_count;
    }
  } catch (err: unknown) {
    liked.value = prevLiked;
    likeCount.value = prevCount;
    actionError.value = describeWriteError(normalizeApiError(err));
  } finally {
    likeBusy.value = false;
  }
}

async function submitComment(): Promise<void> {
  const id = postId.value;
  if (id === null || submittingComment.value) return;
  if (!requireWriter()) return;
  const body = newComment.value;
  if (!body.trim()) {
    commentFormError.value = "내용을 입력해 주세요.";
    return;
  }
  submittingComment.value = true;
  commentFormError.value = null;
  try {
    const created = await createComment(id, { body });
    comments.value = [...comments.value, created];
    commentCount.value += 1;
    newComment.value = "";
  } catch (err: unknown) {
    commentFormError.value = describeWriteError(normalizeApiError(err));
  } finally {
    submittingComment.value = false;
  }
}

function openReply(comment: LoungeComment): void {
  if (!requireWriter()) return;
  if (replyTarget.value?.id !== comment.id) replyText.value = "";
  replyTarget.value = comment;
  replyError.value = null;
}

function closeReply(): void {
  replyTarget.value = null;
  replyText.value = "";
  replyError.value = null;
}

async function submitReply(): Promise<void> {
  const id = postId.value;
  const target = replyTarget.value;
  if (id === null || !target || submittingReply.value) return;
  if (!requireWriter()) return;
  const body = replyText.value;
  if (!body.trim()) {
    replyError.value = "내용을 입력해 주세요.";
    return;
  }
  submittingReply.value = true;
  replyError.value = null;
  try {
    const created = await createComment(id, { body, parent_id: target.id });
    comments.value = [...comments.value, created];
    commentCount.value += 1;
    closeReply();
  } catch (err: unknown) {
    replyError.value = describeWriteError(normalizeApiError(err));
  } finally {
    submittingReply.value = false;
  }
}

function onCommentUpdated(updated: LoungeComment): void {
  comments.value = comments.value.map((c) => (c.id === updated.id ? updated : c));
}

async function onCommentDelete(comment: LoungeComment): Promise<void> {
  if (!window.confirm("이 댓글을 삭제할까요?")) return;
  actionError.value = null;
  try {
    await deleteComment(comment.id);
  } catch (err: unknown) {
    actionError.value = describeWriteError(normalizeApiError(err));
    return;
  }
  // 서버와 같은 규칙: 살아 있는 답글이 있으면 "삭제된 댓글" 자리만 남기고, 없으면 숨긴다.
  const hasLiveReplies = (parentId: number, list: LoungeComment[]) =>
    list.some((c) => c.parent_id === parentId && !c.is_deleted);
  let next = comments.value.map((c) =>
    c.id === comment.id ? { ...c, is_deleted: true, body: "", author: null } : c,
  );
  next = next.filter((c) => !c.is_deleted || hasLiveReplies(c.id, next));
  comments.value = next;
  commentCount.value = Math.max(0, commentCount.value - 1);
  if (acceptedId.value === comment.id) acceptedId.value = null;
  if (replyTarget.value?.id === comment.id) closeReply();
}

async function onAccept(comment: LoungeComment): Promise<void> {
  const id = postId.value;
  if (id === null || acceptBusy.value) return;
  acceptBusy.value = true;
  actionError.value = null;
  try {
    const detail = await acceptComment(id, comment.id);
    acceptedId.value = detail.accepted_comment_id;
  } catch (err: unknown) {
    actionError.value = describeWriteError(normalizeApiError(err));
  } finally {
    acceptBusy.value = false;
  }
}

async function onUnaccept(): Promise<void> {
  const id = postId.value;
  if (id === null || acceptBusy.value) return;
  acceptBusy.value = true;
  actionError.value = null;
  try {
    await clearAcceptedComment(id);
    acceptedId.value = null;
  } catch (err: unknown) {
    actionError.value = describeWriteError(normalizeApiError(err));
  } finally {
    acceptBusy.value = false;
  }
}

async function onDeletePost(): Promise<void> {
  const id = postId.value;
  if (id === null || !post.value || deletingPost.value) return;
  if (!window.confirm("이 글을 삭제할까요? 삭제하면 되돌릴 수 없어요.")) return;
  deletingPost.value = true;
  actionError.value = null;
  try {
    await deletePost(id);
    void router.replace("/lounge");
  } catch (err: unknown) {
    actionError.value = describeWriteError(normalizeApiError(err));
  } finally {
    deletingPost.value = false;
  }
}

watch(
  postId,
  () => {
    void loadPost();
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  disposed = true;
});
</script>

<template>
  <div class="lounge-page min-vh-100 py-4" data-testid="view-s26">
    <div class="container-xl d-flex flex-column gap-4">
      <div>
        <RouterLink
          to="/lounge"
          class="btn btn-outline-light btn-sm touch-btn"
          data-testid="s26-back"
        >
          ← 라운지
        </RouterLink>
      </div>

      <Panel v-if="loading" data-testid="s26-loading">
        <LoadingState label="글을 불러오는 중…" variant="skeleton" />
      </Panel>

      <Panel v-else-if="notFound" data-testid="s26-not-found">
        <EmptyState title="글을 찾을 수 없어요" description="삭제됐거나 주소가 잘못된 글이에요.">
          <template #action>
            <RouterLink to="/lounge" class="btn btn-outline-light btn-sm touch-btn">
              라운지로 돌아가기
            </RouterLink>
          </template>
        </EmptyState>
      </Panel>

      <Panel v-else-if="loadError" data-testid="s26-error">
        <ErrorState :error="loadError" title="글을 불러오지 못했어요" @retry="loadPost" />
      </Panel>

      <template v-else-if="post">
        <Panel as="article" accent="lounge" class="d-flex flex-column gap-3" data-testid="s26-post">
          <header class="d-flex flex-column gap-2">
            <div class="d-flex flex-wrap align-items-center gap-2">
              <PostCategoryBadge :category="post.category" />
              <span
                v-if="post.category === 'question' && acceptedId !== null"
                class="badge answered-badge"
                data-testid="s26-answered"
              >
                채택 완료
              </span>
            </div>
            <h1 class="h3 mb-0 text-ink-strong post-title" data-testid="s26-title">
              {{ post.title }}
            </h1>
            <div class="d-flex flex-wrap align-items-center gap-3 small text-ink-muted">
              <RouterLink
                v-if="post.author"
                :to="`/researchers/${encodeURIComponent(post.author.nickname)}`"
                class="author-link fw-semibold"
                data-testid="s26-author"
              >
                {{ post.author.nickname }}
              </RouterLink>
              <span v-else>탈퇴한 연구원</span>
              <time :datetime="post.created_at">{{ formatKstDateTime(post.created_at) }}</time>
              <span
                >조회 <span class="font-mono">{{ post.view_count }}</span></span
              >
            </div>
          </header>

          <SimulatorStatePreview v-if="post.simulator_state" :state="post.simulator_state" />

          <MarkdownView :source="post.body" class="post-body" />

          <div
            class="d-flex flex-wrap align-items-center justify-content-between gap-2 pt-2 post-actions"
          >
            <button
              type="button"
              class="btn touch-btn like-btn"
              :class="{ 'like-btn-on': liked }"
              :aria-pressed="liked"
              :disabled="likeBusy"
              data-testid="s26-like"
              @click="toggleLike"
            >
              <span aria-hidden="true">{{ liked ? "♥" : "♡" }}</span>
              좋아요 <span class="font-mono" data-testid="s26-like-count">{{ likeCount }}</span>
            </button>
            <div v-if="post.is_mine" class="d-flex gap-2">
              <RouterLink
                :to="`/lounge/posts/${post.id}/edit`"
                class="btn btn-outline-light btn-sm touch-btn"
                data-testid="s26-edit"
              >
                수정
              </RouterLink>
              <button
                v-if="post.category !== 'conference'"
                type="button"
                class="btn btn-outline-light btn-sm touch-btn"
                :disabled="deletingPost"
                data-testid="s26-delete"
                @click="onDeletePost"
              >
                삭제
              </button>
            </div>
          </div>

          <LoungeAuthNotice
            v-if="authPrompt"
            :reason="authPrompt"
            :message="
              authPrompt === 'login'
                ? '좋아요·댓글은 로그인한 연구원만 남길 수 있어요.'
                : '이메일 인증을 마치면 좋아요·댓글을 남길 수 있어요.'
            "
          />
          <p
            v-if="actionError"
            class="small text-danger mb-0"
            role="alert"
            data-testid="s26-action-error"
          >
            {{ actionError }}
          </p>
        </Panel>

        <Panel
          as="section"
          class="d-flex flex-column gap-3"
          aria-label="댓글"
          data-testid="s26-comments"
        >
          <h2 class="h5 mb-0 text-ink-strong">
            댓글 <span class="font-mono" data-testid="s26-comment-count">{{ commentCount }}</span>
          </h2>

          <p v-if="canAccept" class="small text-ink-muted mb-0" data-testid="s26-accept-hint">
            도움이 된 답변을 채택하면 다른 연구원도 빨리 찾을 수 있어요.
          </p>

          <LoadingState v-if="commentsLoading" label="댓글을 불러오는 중…" />
          <ErrorState
            v-else-if="commentsError && comments.length === 0"
            :error="commentsError"
            title="댓글을 불러오지 못했어요"
            @retry="loadComments"
          />
          <p
            v-else-if="threads.length === 0"
            class="small text-ink-muted mb-0"
            data-testid="s26-no-comments"
          >
            아직 댓글이 없어요. 첫 댓글을 남겨 보세요.
          </p>
          <ul
            v-else
            class="list-unstyled d-flex flex-column gap-2 mb-0"
            data-testid="s26-comment-list"
          >
            <li v-for="thread in threads" :key="thread.comment.id" class="d-flex flex-column gap-2">
              <CommentItem
                :comment="thread.comment"
                :is-mine="isMine(thread.comment)"
                :is-reply="thread.comment.parent_id != null"
                :is-accepted="acceptedId === thread.comment.id"
                :can-accept="canAccept"
                :can-reply="!thread.comment.is_deleted && canWrite"
                :accept-busy="acceptBusy"
                @reply="openReply"
                @updated="onCommentUpdated"
                @delete="onCommentDelete"
                @accept="onAccept"
                @unaccept="onUnaccept"
              />
              <CommentItem
                v-for="reply in thread.replies"
                :key="reply.id"
                :comment="reply"
                :is-mine="isMine(reply)"
                is-reply
                :is-accepted="acceptedId === reply.id"
                :can-accept="canAccept"
                :accept-busy="acceptBusy"
                @updated="onCommentUpdated"
                @delete="onCommentDelete"
                @accept="onAccept"
                @unaccept="onUnaccept"
              />
              <form
                v-if="replyTarget?.id === thread.comment.id"
                class="reply-form d-flex flex-column gap-2"
                data-testid="s26-reply-form"
                @submit.prevent="submitReply"
              >
                <label :for="`reply-${thread.comment.id}`" class="small text-ink-muted">
                  {{ thread.comment.author?.nickname ?? "댓글" }}에 답글
                </label>
                <textarea
                  :id="`reply-${thread.comment.id}`"
                  v-model="replyText"
                  class="form-control lounge-input"
                  rows="2"
                  :maxlength="COMMENT_BODY_MAX_LENGTH"
                  data-testid="s26-reply-input"
                />
                <p v-if="replyError" class="small text-danger mb-0" role="alert">
                  {{ replyError }}
                </p>
                <div class="d-flex gap-2">
                  <button
                    type="submit"
                    class="btn btn-sm lounge-btn touch-btn"
                    :disabled="submittingReply"
                    data-testid="s26-reply-submit"
                  >
                    {{ submittingReply ? "등록 중…" : "답글 등록" }}
                  </button>
                  <button
                    type="button"
                    class="btn btn-sm btn-outline-light touch-btn"
                    @click="closeReply"
                  >
                    취소
                  </button>
                </div>
              </form>
            </li>
          </ul>

          <div v-if="commentsError && comments.length > 0" class="small text-danger" role="alert">
            다음 댓글을 불러오지 못했어요.
          </div>
          <button
            v-if="commentsCursor && !commentsLoading"
            type="button"
            class="btn btn-outline-light btn-sm touch-btn align-self-center"
            :disabled="commentsMoreLoading"
            data-testid="s26-comments-more"
            @click="loadMoreComments"
          >
            {{ commentsMoreLoading ? "불러오는 중…" : "댓글 더 보기" }}
          </button>

          <form
            v-if="canWrite"
            class="d-flex flex-column gap-2"
            data-testid="s26-comment-form"
            @submit.prevent="submitComment"
          >
            <label for="s26-comment-input" class="visually-hidden">댓글 쓰기</label>
            <textarea
              id="s26-comment-input"
              v-model="newComment"
              class="form-control lounge-input"
              rows="3"
              placeholder="댓글을 남겨 주세요"
              :maxlength="COMMENT_BODY_MAX_LENGTH"
              data-testid="s26-comment-input"
            />
            <p
              v-if="commentFormError"
              class="small text-danger mb-0"
              role="alert"
              data-testid="s26-comment-error"
            >
              {{ commentFormError }}
            </p>
            <button
              type="submit"
              class="btn lounge-btn touch-btn align-self-end"
              :disabled="submittingComment"
              data-testid="s26-comment-submit"
            >
              {{ submittingComment ? "등록 중…" : "댓글 등록" }}
            </button>
          </form>
          <LoungeAuthNotice
            v-else-if="authStore.isAuthenticated"
            reason="verify"
            message="이메일 인증을 마치면 댓글을 남길 수 있어요."
          />
          <LoungeAuthNotice v-else reason="login" message="댓글을 남기려면 로그인해 주세요." />
        </Panel>

        <RecommendationList context="post" :post="post.id" :limit="3" title="관련 실험 추천" />
      </template>
    </div>
  </div>
</template>

<style scoped>
.lounge-page {
  background:
    radial-gradient(
      circle at 82% 6%,
      color-mix(in srgb, var(--color-building-lounge) 12%, transparent),
      transparent 50%
    ),
    var(--color-base);
}

.touch-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.35rem;
}

.post-title,
.post-body {
  overflow-wrap: anywhere;
}

.post-title {
  word-break: keep-all;
}

/* 본문 이미지·표·코드가 좁은 화면에서 가로로 넘치지 않게 한다. */
.post-body :deep(img) {
  max-width: 100%;
  height: auto;
}

.post-body :deep(pre) {
  max-width: 100%;
  overflow-x: auto;
}

.post-actions {
  border-top: 1px solid var(--color-line);
}

.author-link {
  color: var(--color-ink-strong);
}

.answered-badge {
  background-color: color-mix(in srgb, var(--color-live) 20%, transparent);
  border: 1px solid var(--color-live);
  color: var(--color-ink-strong);
}

.like-btn {
  border: 1px solid var(--color-line);
  background-color: var(--color-device);
  color: var(--color-ink);
}

.like-btn-on {
  border-color: var(--color-building-lounge);
  background-color: color-mix(in srgb, var(--color-building-lounge) 20%, transparent);
  color: var(--color-ink-strong);
}

.lounge-btn {
  background-color: var(--color-building-lounge);
  border-color: var(--color-building-lounge);
  color: var(--color-base);
  font-weight: 700;
}

.lounge-input {
  background-color: var(--color-device);
  border-color: var(--color-line);
  color: var(--color-ink-strong);
}

.lounge-input::placeholder {
  color: var(--color-ink-subtle);
}

.reply-form {
  margin-left: 1.5rem;
}
</style>
