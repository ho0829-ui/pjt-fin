<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import {
  getAdminSubmissions,
  REVIEW_STATUSES,
  reviewSubmission,
  type AdminSubmission,
  type ReviewDecision,
  type ReviewStatus,
} from "@/api/admin";
import { normalizeApiError } from "@/api/errors";
import MarkdownView from "@/components/markdown/MarkdownView.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { isPlaceholderTarget } from "@/router/readiness";
import { buildingColorVar } from "@/styles/tokens";
import { experimentSlugForType } from "@/views/experimentTypePicture";
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";
import LoadMore from "@/views/S20-my-lab/LoadMore.vue";
import { useCursorList } from "@/views/S20-my-lab/useCursorList";
import { formatKstDateTime } from "@/views/S22-lounge/loungeFormat";
import { typeMeta } from "@/views/S23-conference/galleryQuery";

import AdminDialog from "./AdminDialog.vue";
import { describeAdminError } from "./adminErrors";
import { summarizeConfig } from "./configSummary";

/** backend/apps/conference/models.py와 같다(검증 원천은 서버). */
const NOTE_MAX_LENGTH = 1000;

const TABS: Record<ReviewStatus, { label: string; empty: string }> = {
  reviewing: { label: "검수 대기", empty: "검수할 제출물이 없어요" },
  accepted: { label: "채택", empty: "채택한 제출물이 없어요" },
  rejected: { label: "반려", empty: "반려한 제출물이 없어요" },
};

interface Notice {
  text: string;
  postId: number | null;
}

const route = useRoute();
const router = useRouter();

const status = computed<ReviewStatus>(() => {
  const raw = route.query.status;
  return REVIEW_STATUSES.find((s) => s === raw) ?? "reviewing";
});

const { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore } =
  useCursorList<AdminSubmission>(
    (cursor) => getAdminSubmissions({ status: status.value, cursor }),
    (item) => item.id,
  );

const notice = ref<Notice | null>(null);
const noticeBox = ref<HTMLElement | null>(null);

const dialog = ref<InstanceType<typeof AdminDialog> | null>(null);
const target = ref<AdminSubmission | null>(null);
const decision = ref<ReviewDecision>("accepted");
const note = ref("");
const noteError = ref<string | null>(null);
const noteInput = ref<HTMLTextAreaElement | null>(null);
const saving = ref(false);
const saveError = ref<string | null>(null);
let disposed = false;

watch(
  status,
  () => {
    notice.value = null;
    void reload();
  },
  { immediate: true },
);

function selectStatus(next: ReviewStatus): void {
  void router.replace({ query: next === "reviewing" ? {} : { status: next } });
}

const detailReady = (id: number): boolean => !isPlaceholderTarget(router, `/conference/${id}`);

function typeLabel(typeKey: string): string {
  return typeMeta(typeKey)?.label ?? typeKey;
}

function typeColor(typeKey: string): string {
  const meta = typeMeta(typeKey);
  return meta ? buildingColorVar(meta.building) : "var(--color-ink-subtle)";
}

async function openReview(item: AdminSubmission, next: ReviewDecision): Promise<void> {
  // 창을 닫았다가 같은 제출물로 다시 열면 쓰던 의견을 그대로 둔다.
  if (target.value?.id !== item.id) note.value = "";
  target.value = item;
  decision.value = next;
  noteError.value = null;
  saveError.value = null;
  await nextTick();
  dialog.value?.open();
  if (next === "rejected") noteInput.value?.focus();
}

async function showNotice(text: string, postId: number | null = null): Promise<void> {
  notice.value = { text, postId };
  // 누른 버튼이 목록과 함께 사라지므로 키보드 위치를 안내로 옮긴다.
  await nextTick();
  noticeBox.value?.focus();
}

async function submitReview(): Promise<void> {
  const item = target.value;
  if (!item || saving.value) return;
  const chosen = decision.value;
  if (chosen === "rejected" && !note.value.trim()) {
    noteError.value = "반려하는 이유를 적어 주세요.";
    noteInput.value?.focus();
    return;
  }
  noteError.value = null;
  saveError.value = null;
  saving.value = true;
  try {
    const saved = await reviewSubmission(item.id, {
      status: chosen,
      // 채택한 뒤에는 작성자에게 의견을 보여 주는 화면이 없어 받지 않는다.
      review_note: chosen === "rejected" ? note.value.trim() : "",
      expected_updated_at: item.updated_at,
    });
    if (disposed) return;
    finishReview();
    if (status.value === "reviewing") {
      items.value = items.value.filter((it) => it.id !== item.id);
      if (items.value.length === 0 && nextCursor.value) void reload();
    } else {
      void reload();
    }
    if (chosen === "accepted") {
      await showNotice(
        `‘${item.title}’ 제출물을 채택했어요. 라운지에 토론 글이 생겼어요.`,
        saved.post_id,
      );
    } else {
      await showNotice(`‘${item.title}’ 제출물을 반려했어요. 작성자는 의견을 보고 고칠 수 있어요.`);
    }
  } catch (err: unknown) {
    if (disposed) return;
    const apiError = normalizeApiError(err);
    if (apiError.status === 409 || apiError.status === 404) {
      // 409면 작성자가 고친 것일 수 있다. 같은 제출물을 다시 열 때 쓰던 의견이 남게 둔다.
      if (apiError.status === 409) dialog.value?.close();
      else finishReview();
      void reload();
      await showNotice(
        apiError.status === 404
          ? "작성자가 지운 제출물이에요. 목록을 새로 읽었어요."
          : `${apiError.message} 목록을 새로 읽었어요.`,
      );
      return;
    }
    saveError.value = describeAdminError(apiError);
  } finally {
    saving.value = false;
  }
}

function finishReview(): void {
  note.value = "";
  target.value = null;
  dialog.value?.close();
}

onBeforeUnmount(() => {
  disposed = true;
});
</script>

<template>
  <div class="d-flex flex-column gap-3">
    <div class="segment align-self-start" role="group" aria-label="검수 상태">
      <button
        v-for="key in REVIEW_STATUSES"
        :key="key"
        type="button"
        :class="status === key ? 'is-active' : ''"
        :aria-pressed="status === key"
        :data-testid="`a2-tab-${key}`"
        @click="selectStatus(key)"
      >
        {{ TABS[key].label }}
      </button>
    </div>

    <div role="status" aria-live="polite" class="live-region">
      <div
        v-if="notice"
        ref="noticeBox"
        tabindex="-1"
        class="tint-box d-flex flex-wrap align-items-center justify-content-between gap-2 px-4 py-3"
        data-testid="a2-notice"
      >
        <span>{{ notice.text }}</span>
        <RouterLink
          v-if="notice.postId !== null"
          :to="`/lounge/posts/${notice.postId}`"
          class="btn btn-outline-light btn-sm"
          data-testid="a2-notice-post"
        >
          토론 글 보기
        </RouterLink>
      </div>
    </div>

    <Panel v-if="loading">
      <LoadingState label="제출물을 불러오는 중…" variant="skeleton" />
    </Panel>
    <Panel v-else-if="error">
      <ErrorState :error="error" title="제출물을 불러오지 못했어요" @retry="reload" />
    </Panel>
    <Panel v-else-if="items.length === 0">
      <EmptyState :title="TABS[status].empty" />
    </Panel>
    <template v-else>
      <ul class="list-unstyled d-flex flex-column gap-3 mb-0">
        <li v-for="item in items" :key="item.id">
          <Panel as="article" :data-testid="`a2-item-${item.id}`">
            <div class="d-flex gap-3 align-items-start">
              <span class="tile" :style="{ '--tile': typeColor(item.type_key) }">
                <ExperimentPicture :slug="experimentSlugForType(item.type_key)" />
              </span>
              <div class="feed__text">
                <h3 class="feed__title">{{ item.title }}</h3>
                <div class="feed__meta">
                  <span class="tag">{{ typeLabel(item.type_key) }}</span>
                  <RouterLink
                    v-if="item.author"
                    :to="`/researchers/${encodeURIComponent(item.author.nickname)}`"
                    class="touch-target"
                    >{{ item.author.nickname }}</RouterLink
                  >
                  <span v-else>탈퇴한 연구원</span>
                  <span>{{ formatKstDateTime(item.created_at) }}</span>
                </div>
              </div>
            </div>

            <MarkdownView :source="item.abstract" class="mt-3" />

            <dl class="soft-box config-list px-3 py-2 mt-3 mb-0">
              <div
                v-for="row in summarizeConfig(item.type_key, item.config)"
                :key="row.label"
                :class="{ 'config-list__wide': row.value.length > 20 }"
              >
                <dt>{{ row.label }}</dt>
                <dd>{{ row.value }}</dd>
              </div>
            </dl>

            <p
              v-if="item.status !== 'reviewing' && item.review_note"
              class="text-ink mt-3 mb-0 review-note"
              :data-testid="`a2-note-${item.id}`"
            >
              <strong>검수 의견</strong> {{ item.review_note }}
            </p>

            <div class="d-flex flex-wrap gap-2 mt-3">
              <template v-if="item.status === 'reviewing'">
                <button
                  type="button"
                  class="btn btn-light"
                  :data-testid="`a2-accept-${item.id}`"
                  @click="openReview(item, 'accepted')"
                >
                  채택
                </button>
                <button
                  type="button"
                  class="btn btn-outline-light"
                  :data-testid="`a2-reject-${item.id}`"
                  @click="openReview(item, 'rejected')"
                >
                  반려
                </button>
              </template>
              <RouterLink
                v-if="detailReady(item.id)"
                :to="`/conference/${item.id}`"
                class="btn btn-outline-light"
                :data-testid="`a2-open-${item.id}`"
              >
                실험 돌려 보기
              </RouterLink>
              <RouterLink
                v-if="item.post_id !== null"
                :to="`/lounge/posts/${item.post_id}`"
                class="btn btn-outline-light"
                :data-testid="`a2-post-${item.id}`"
              >
                토론 글 보기
              </RouterLink>
            </div>
          </Panel>
        </li>
      </ul>
      <LoadMore
        :has-more="nextCursor !== null"
        :loading="loadingMore"
        :error="moreError"
        testid="a2"
        @more="loadMore"
      />
    </template>

    <AdminDialog
      ref="dialog"
      :title="decision === 'accepted' ? '이 제출물을 채택할까요?' : '이 제출물을 반려할까요?'"
      :confirm-label="decision === 'accepted' ? '채택하기' : '반려하기'"
      :busy="saving"
      :error="saveError"
      @confirm="submitReview"
    >
      <p class="fw-bold text-ink-strong mb-1">{{ target?.title }}</p>
      <p :class="decision === 'accepted' ? 'mb-0' : 'mb-3'">
        {{
          decision === "accepted"
            ? "학회장에 공개되고 라운지에 토론 글이 생겨요. 되돌릴 수 없어요."
            : "작성자에게 의견이 보여요. 작성자가 고쳐서 다시 제출하기 전에는 되돌릴 수 없어요."
        }}
      </p>
      <template v-if="decision === 'rejected'">
        <label for="a2-note" class="form-label fw-bold text-ink-strong">의견</label>
        <textarea
          id="a2-note"
          ref="noteInput"
          v-model="note"
          class="form-control"
          :class="{ 'is-invalid': noteError }"
          rows="4"
          :maxlength="NOTE_MAX_LENGTH"
          :disabled="saving"
          :aria-invalid="noteError ? 'true' : undefined"
          :aria-describedby="noteError ? 'a2-note-error' : undefined"
          data-testid="a2-note"
        />
        <p
          v-if="noteError"
          id="a2-note-error"
          class="invalid-feedback d-block mb-0"
          role="alert"
          data-testid="a2-note-error"
        >
          {{ noteError }}
        </p>
      </template>
    </AdminDialog>
  </div>
</template>

<style scoped>
/* 알릴 것이 없을 때 빈 줄 간격을 남기지 않는다. */
.live-region:empty {
  margin-bottom: -1rem;
}

.config-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 14rem), 1fr));
  gap: 0.25rem 1.5rem;
}

.config-list > div {
  display: flex;
  gap: 0.5rem;
  min-width: 0;
}

.config-list > .config-list__wide {
  grid-column: 1 / -1;
}

.config-list dt {
  flex-shrink: 0;
  color: var(--color-ink-muted);
  font-weight: 600;
}

.config-list dd {
  min-width: 0;
  margin: 0;
  color: var(--color-ink-strong);
}

.review-note {
  white-space: pre-wrap;
}
</style>
