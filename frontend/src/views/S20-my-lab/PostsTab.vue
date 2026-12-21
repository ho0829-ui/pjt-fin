<script setup lang="ts">
import { computed, onMounted } from "vue";
import { RouterLink } from "vue-router";

import { getMyPostsPage, type MyPostItem } from "@/api/myLab";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";

import LoadMore from "./LoadMore.vue";
import { formatKst } from "./tabs";
import { useCursorList } from "./useCursorList";

const CATEGORY_LABEL: Record<string, string> = {
  question: "질문",
  free: "자유",
  conference: "학회",
};

const { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore } =
  useCursorList<MyPostItem>(
    (cursor) => getMyPostsPage({ cursor }),
    (it) => it.id,
  );

/** 라운지 API가 아직 없으면(404) 이 탭만 "준비 중"으로 둔다. */
const notReady = computed(() => error.value?.status === 404);

onMounted(() => void reload());
</script>

<template>
  <div data-testid="s20-posts">
    <LoadingState v-if="loading" label="내 게시글을 불러오는 중…" variant="skeleton" />
    <EmptyState
      v-else-if="notReady"
      title="라운지는 준비 중이에요"
      description="라운지가 열리면 내가 쓴 글을 여기서 볼 수 있어요."
      data-testid="s20-posts-not-ready"
    />
    <ErrorState
      v-else-if="error"
      :error="error"
      title="내 게시글을 불러오지 못했어요"
      @retry="reload"
    />
    <EmptyState
      v-else-if="items.length === 0"
      title="아직 쓴 글이 없어요"
      description="라운지에서 질문하거나 실험 이야기를 나눠 보세요."
    >
      <template #action>
        <RouterLink
          to="/lounge/write"
          class="btn btn-outline-light btn-sm"
          data-testid="s20-posts-write"
        >
          글 쓰기
        </RouterLink>
      </template>
    </EmptyState>
    <template v-else>
      <ul class="list-unstyled d-flex flex-column gap-2 mb-0">
        <li v-for="p in items" :key="p.id">
          <RouterLink
            :to="`/lounge/posts/${p.id}`"
            class="item d-block"
            :data-testid="`s20-post-${p.id}`"
          >
            <span class="d-flex justify-content-between gap-2">
              <span class="text-ink-strong">{{ p.title }}</span>
              <span class="small text-ink-muted flex-shrink-0">{{ formatKst(p.created_at) }}</span>
            </span>
            <span class="small text-ink-muted">
              {{ CATEGORY_LABEL[p.category] ?? p.category }} · 댓글 {{ p.comment_count ?? 0 }}
            </span>
          </RouterLink>
        </li>
      </ul>
      <LoadMore
        :has-more="nextCursor !== null"
        :loading="loadingMore"
        :error="moreError"
        testid="s20-posts"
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
  text-decoration: none;
}

.item:hover,
.item:focus-visible {
  border-color: var(--color-ink-subtle);
}
</style>
