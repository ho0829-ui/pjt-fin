<script setup lang="ts">
import { onMounted } from "vue";
import { RouterLink } from "vue-router";

import { getMySubmissionsPage, type MySubmissionItem } from "@/api/myLab";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { buildingColorVar } from "@/styles/tokens";
import { experimentSlugForType } from "@/views/experimentTypePicture";
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";
import { typeMeta } from "@/views/S23-conference/galleryQuery";

import LoadMore from "./LoadMore.vue";
import { SUBMISSION_STATUS_LABEL, canEditSubmission, formatKst } from "./tabs";
import { useCursorList } from "./useCursorList";

const { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore } =
  useCursorList<MySubmissionItem>(
    (cursor) => getMySubmissionsPage({ cursor }),
    (it) => it.id,
  );

onMounted(() => void reload());

const STATUS_TAG: Record<string, string> = {
  reviewing: "tag--wait",
  accepted: "tag--good",
  rejected: "tag--bad",
};

function typeColor(typeKey: string): string {
  const meta = typeMeta(typeKey);
  return meta ? buildingColorVar(meta.building) : "var(--color-ink-subtle)";
}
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
      <ul class="feed">
        <li v-for="sub in items" :key="sub.id" :data-testid="`s20-submission-${sub.id}`">
          <div class="feed__row">
            <span class="tile" :style="{ '--tile': typeColor(sub.type_key) }">
              <ExperimentPicture :slug="experimentSlugForType(sub.type_key)" />
            </span>
            <div class="feed__text">
              <RouterLink :to="`/conference/${sub.id}`" class="feed__title stretched-link">{{
                sub.title
              }}</RouterLink>
              <p
                v-if="sub.status === 'rejected' && sub.review_note"
                class="small text-ink mb-0"
                :data-testid="`s20-submission-note-${sub.id}`"
              >
                반려 사유: {{ sub.review_note }}
              </p>
              <div class="feed__meta">
                <span
                  class="tag"
                  :class="STATUS_TAG[sub.status]"
                  :data-testid="`s20-submission-status-${sub.id}`"
                >
                  {{ SUBMISSION_STATUS_LABEL[sub.status] ?? sub.status }}
                </span>
                <span>{{ formatKst(sub.updated_at) }}</span>
                <span>좋아요 {{ sub.like_count }}</span>
              </div>
            </div>
            <RouterLink
              v-if="canEditSubmission(sub.status)"
              :to="{ path: '/conference/submit', query: { edit: String(sub.id) } }"
              class="btn btn-outline-light btn-sm above-link"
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
