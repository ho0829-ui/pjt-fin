<script setup lang="ts">
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";

import { normalizeApiError } from "@/api/errors";
import { updateComment, type LoungeComment } from "@/api/lounge";
import UserAvatar from "@/components/UserAvatar.vue";

import {
  COMMENT_BODY_MAX_LENGTH,
  describeWriteError,
  formatKstDateTime,
  isEdited,
} from "../S22-lounge/loungeFormat";

const props = withDefaults(
  defineProps<{
    comment: LoungeComment;
    isMine: boolean;
    isReply?: boolean;
    isAccepted?: boolean;
    /** 질문 글 작성자에게만 채택 버튼을 보인다(내 댓글은 채택 불가). */
    canAccept?: boolean;
    canReply?: boolean;
    acceptBusy?: boolean;
  }>(),
  {
    isReply: false,
    isAccepted: false,
    canAccept: false,
    canReply: false,
    acceptBusy: false,
  },
);

const emit = defineEmits<{
  reply: [comment: LoungeComment];
  updated: [comment: LoungeComment];
  delete: [comment: LoungeComment];
  accept: [comment: LoungeComment];
  unaccept: [];
}>();

const editing = ref(false);
const editText = ref("");
const saving = ref(false);
const editError = ref<string | null>(null);

const edited = computed(() => isEdited(props.comment.created_at, props.comment.updated_at));

function startEdit(): void {
  editText.value = props.comment.body;
  editError.value = null;
  editing.value = true;
}

function cancelEdit(): void {
  editing.value = false;
  editError.value = null;
}

async function saveEdit(): Promise<void> {
  if (saving.value) return;
  const body = editText.value;
  if (!body.trim()) {
    editError.value = "내용을 입력해 주세요.";
    return;
  }
  saving.value = true;
  editError.value = null;
  try {
    const updated = await updateComment(props.comment.id, body);
    emit("updated", updated);
    editing.value = false;
  } catch (err: unknown) {
    editError.value = describeWriteError(normalizeApiError(err));
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <article
    class="comment"
    :class="{ 'comment-reply': isReply, 'comment-accepted': isAccepted }"
    :data-testid="`comment-${comment.id}`"
  >
    <UserAvatar
      :nickname="comment.is_deleted ? null : comment.author?.nickname"
      class="comment__avatar"
    />
    <div class="comment__bubble">
      <p v-if="comment.is_deleted" class="small text-ink-subtle mb-0" data-testid="comment-deleted">
        삭제된 댓글입니다
      </p>
      <template v-else>
        <div class="d-flex flex-wrap align-items-center gap-2 mb-1 small">
          <span v-if="isAccepted" class="tag tag--good" data-testid="comment-accepted-badge">
            채택된 답변
          </span>
          <RouterLink
            v-if="comment.author"
            :to="`/researchers/${encodeURIComponent(comment.author.nickname)}`"
            class="author-link fw-semibold"
          >
            {{ comment.author.nickname }}
          </RouterLink>
          <span v-else class="text-ink-muted">탈퇴한 연구원</span>
          <time class="text-ink-muted" :datetime="comment.created_at">
            {{ formatKstDateTime(comment.created_at) }}
          </time>
          <span v-if="edited" class="text-ink-subtle">(수정됨)</span>
        </div>

        <form v-if="editing" class="d-flex flex-column gap-2" @submit.prevent="saveEdit">
          <label :for="`comment-edit-${comment.id}`" class="visually-hidden">댓글 수정</label>
          <textarea
            :id="`comment-edit-${comment.id}`"
            v-model="editText"
            class="form-control"
            rows="3"
            :maxlength="COMMENT_BODY_MAX_LENGTH"
            data-testid="comment-edit-input"
          />
          <p v-if="editError" class="small text-danger mb-0" role="alert">{{ editError }}</p>
          <div class="d-flex gap-2">
            <button
              type="submit"
              class="btn btn-sm btn-light"
              :disabled="saving"
              data-testid="comment-edit-save"
            >
              {{ saving ? "저장 중…" : "저장" }}
            </button>
            <button type="button" class="btn btn-sm btn-outline-light" @click="cancelEdit">
              취소
            </button>
          </div>
        </form>
        <p v-else class="comment-body mb-0 text-ink" data-testid="comment-body">
          {{ comment.body }}
        </p>

        <div v-if="!editing" class="comment__actions">
          <button
            v-if="canReply && !isReply"
            type="button"
            class="btn btn-sm btn-link comment-action"
            data-testid="comment-reply"
            @click="emit('reply', comment)"
          >
            답글
          </button>
          <template v-if="isMine">
            <button
              type="button"
              class="btn btn-sm btn-link comment-action"
              data-testid="comment-edit"
              @click="startEdit"
            >
              수정
            </button>
            <button
              type="button"
              class="btn btn-sm btn-link comment-action"
              data-testid="comment-delete"
              @click="emit('delete', comment)"
            >
              삭제
            </button>
          </template>
          <template v-if="canAccept && !isMine">
            <button
              v-if="isAccepted"
              type="button"
              class="btn btn-sm btn-outline-light"
              :disabled="acceptBusy"
              data-testid="comment-unaccept"
              @click="emit('unaccept')"
            >
              채택 취소
            </button>
            <button
              v-else
              type="button"
              class="btn btn-sm btn-outline-light"
              :disabled="acceptBusy"
              data-testid="comment-accept"
              @click="emit('accept', comment)"
            >
              답변 채택
            </button>
          </template>
        </div>
      </template>
    </div>
  </article>
</template>

<style scoped>
.comment {
  display: flex;
  gap: 0.75rem;
  align-items: flex-start;
}

.comment-reply {
  margin-left: 3.5rem;
}

.comment__avatar {
  --tile-size: 2.75rem;
}

.comment-reply .comment__avatar {
  --tile-size: 2.25rem;
}

/* 말풍선. 채택된 답변은 초록 바탕으로 구분한다. */
.comment__bubble {
  flex: 1 1 auto;
  min-width: 0;
  padding: 0.75rem 1rem;
  background-color: var(--fill);
  border-radius: 0.375rem 1.25rem 1.25rem;
}

.comment-accepted .comment__bubble {
  background-color: color-mix(in srgb, var(--color-live) 16%, transparent);
}

.comment-body {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.author-link {
  color: var(--color-ink-strong);
  text-decoration: none;
}

.author-link:hover {
  text-decoration: underline;
}

.comment__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  margin: 0 0 -0.5rem -0.5rem;
}

.comment__actions:empty {
  display: none;
}

.comment-action {
  padding: 0.25rem 0.5rem;
  color: var(--color-ink-muted);
  text-decoration: none;
}

.comment-action:hover,
.comment-action:focus-visible {
  color: var(--color-ink-strong);
}

@media (max-width: 575.98px) {
  .comment-reply {
    margin-left: 1.5rem;
  }
}
</style>
