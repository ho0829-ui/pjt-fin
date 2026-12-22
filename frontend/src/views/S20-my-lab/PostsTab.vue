<script setup lang="ts">
import { computed, onMounted } from "vue";
import { RouterLink } from "vue-router";

import { getMyPostsPage, type MyPostItem } from "@/api/myLab";
import AppIcon from "@/components/AppIcon.vue";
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
      <ul class="feed">
        <li v-for="p in items" :key="p.id">
          <RouterLink
            :to="`/lounge/posts/${p.id}`"
            class="feed__row"
            :data-testid="`s20-post-${p.id}`"
          >
            <span class="tile" :class="`tile--${p.category}`"><AppIcon name="comment" /></span>
            <span class="feed__text">
              <span class="feed__title">{{ p.title }}</span>
              <span class="feed__meta">
                <span>{{ CATEGORY_LABEL[p.category] ?? p.category }}</span>
                <span>댓글 {{ p.comment_count ?? 0 }}</span>
                <span>{{ formatKst(p.created_at) }}</span>
              </span>
            </span>
            <span class="feed__chevron" aria-hidden="true" />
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
.tile--question {
  --tile: var(--color-building-lounge);
}

.tile--free {
  --tile: var(--color-building-network);
}

.tile--conference {
  --tile: var(--color-building-conference);
}
</style>
