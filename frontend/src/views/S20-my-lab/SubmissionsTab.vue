<script setup lang="ts">
import { onMounted } from "vue";
import { RouterLink } from "vue-router";

import { getMySubmissionsPage, type MySubmissionItem } from "@/api/myLab";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";

import LoadMore from "./LoadMore.vue";
import { SUBMISSION_STATUS_LABEL, canEditSubmission, formatKst } from "./tabs";
import { useCursorList } from "./useCursorList";

const { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore } =
  useCursorList<MySubmissionItem>(
    (cursor) => getMySubmissionsPage({ cursor }),
    (it) => it.id,
  );

onMounted(() => void reload());
</script>

<template>
  <div data-testid="s20-submissions">
    <LoadingState v-if="loading" label="학회 제출물을 불러오는 중…" variant="skeleton" />
    <ErrorState
      v-else-if="error"
      :error="error"
      title="학회 제출물을 불러오지 못했어요"
      @retry="reload"
    />
    <EmptyState
      v-else-if="items.length === 0"
      title="아직 제출한 실험 설정이 없어요"
      description="시뮬레이터에서 찾은 설정을 학회에 제출해 보세요."
    >
      <template #action>
        <RouterLink
          to="/conference/submit"
          class="btn btn-outline-light btn-sm"
          data-testid="s20-submissions-submit"
        >
          학회 제출
        </RouterLink>
      </template>
    </EmptyState>
    <template v-else>
      <ul class="list-unstyled d-flex flex-column gap-2 mb-0">
        <li
          v-for="sub in items"
          :key="sub.id"
          class="item"
          :data-testid="`s20-submission-${sub.id}`"
        >
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
            <RouterLink :to="`/conference/${sub.id}`" class="text-ink-strong">{{
              sub.title
            }}</RouterLink>
            <span
              class="badge status"
              :class="`is-${sub.status}`"
              :data-testid="`s20-submission-status-${sub.id}`"
            >
              {{ SUBMISSION_STATUS_LABEL[sub.status] ?? sub.status }}
            </span>
          </div>
          <p
            v-if="sub.status === 'rejected' && sub.review_note"
            class="small text-ink mb-1 mt-1"
            :data-testid="`s20-submission-note-${sub.id}`"
          >
            반려 사유: {{ sub.review_note }}
          </p>
          <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mt-1">
            <span class="small text-ink-muted"
              >{{ formatKst(sub.updated_at) }} · 좋아요 {{ sub.like_count }}</span
            >
            <RouterLink
              v-if="canEditSubmission(sub.status)"
              :to="{ path: '/conference/submit', query: { edit: String(sub.id) } }"
              class="btn btn-outline-light btn-sm touch-btn"
              :data-testid="`s20-submission-edit-${sub.id}`"
            >
              수정
            </RouterLink>
          </div>
        </li>
      </ul>
      <LoadMore
        :has-more="nextCursor !== null"
        :loading="loadingMore"
        :error="moreError"
        testid="s20-submissions"
        @more="loadMore"
      />
    </template>
  </div>
</template>

<style scoped>
.item {
  padding: 0.75rem 1rem;
  border: 1px solid var(--panel-border);
  border-radius: var(--panel-radius-sm);
}

.status {
  border: 1px solid currentcolor;
  background: transparent;
  color: var(--color-ink-muted);
}

.status.is-reviewing {
  color: var(--color-building-hall);
}

.status.is-accepted {
  color: var(--color-live);
}

.status.is-rejected {
  color: var(--color-building-lounge);
}
</style>
