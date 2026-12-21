<script setup lang="ts">
import { computed, ref } from "vue";
import { RouterLink } from "vue-router";

import { normalizeApiError } from "@/api/errors";
import { updateComment, type LoungeComment } from "@/api/lounge";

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
    class="comment p-3"
    :class="{ 'comment-reply': isReply, 'comment-accepted': isAccepted }"
    :data-testid="`comment-${comment.id}`"
  >
    <p v-if="comment.is_deleted" class="small text-ink-subtle mb-0" data-testid="comment-deleted">
      삭제된 댓글입니다
    </p>
    <template v-else>
      <div class="d-flex flex-wrap align-items-center gap-2 mb-2 small">
        <span v-if="isAccepted" class="badge accepted-badge" data-testid="comment-accepted-badge">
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
          class="form-control lounge-input"
          rows="3"
          :maxlength="COMMENT_BODY_MAX_LENGTH"
          data-testid="comment-edit-input"
        />
        <p v-if="editError" class="small text-danger mb-0" role="alert">{{ editError }}</p>
        <div class="d-flex gap-2">
          <button
            type="submit"
            class="btn btn-sm lounge-btn touch-btn"
            :disabled="saving"
            data-testid="comment-edit-save"
          >
            {{ saving ? "저장 중…" : "저장" }}
          </button>
          <button type="button" class="btn btn-sm btn-outline-light touch-btn" @click="cancelEdit">
            취소
          </button>
        </div>
      </form>
      <p v-else class="comment-body mb-0 text-ink" data-testid="comment-body">{{ comment.body }}</p>

      <div v-if="!editing" class="d-flex flex-wrap align-items-center gap-2 mt-2">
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
  </article>
</template>

<style scoped>
.comment {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.comment-reply {
  margin-left: 1.5rem;
  background-color: var(--color-device);
}

.comment-accepted {
  border-color: var(--color-live);
  box-shadow: inset 3px 0 0 var(--color-live);
}

.accepted-badge {
  background-color: color-mix(in srgb, var(--color-live) 22%, transparent);
  border: 1px solid var(--color-live);
  color: var(--color-ink-strong);
}

.comment-body {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.author-link {
  color: var(--color-ink-strong);
}

/* 링크형 버튼: 테두리·배경이 없으므로 보기 크기는 그대로 두고 누르는 영역만 44px로 맞춘다. */
.comment-action {
  color: var(--color-ink-muted);
  padding: 0.25rem 0.6rem;
  min-height: 44px;
  min-width: 44px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.comment-action:hover,
.comment-action:focus-visible {
  color: var(--color-ink-strong);
}

.lounge-input {
  background-color: var(--color-device);
  border-color: var(--color-line);
  color: var(--color-ink-strong);
}

.lounge-btn {
  background-color: var(--color-building-lounge);
  border-color: var(--color-building-lounge);
  color: var(--color-base);
  font-weight: 700;
}

.touch-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
</style>
