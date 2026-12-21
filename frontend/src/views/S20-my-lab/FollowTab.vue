<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { getMyFollowPage, type FollowDirection, type FollowResearcherItem } from "@/api/myLab";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";

import LoadMore from "./LoadMore.vue";
import { useCursorList } from "./useCursorList";

const direction = ref<FollowDirection>("following");

const { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore } =
  useCursorList<FollowResearcherItem>(
    (cursor) => getMyFollowPage(direction.value, { cursor }),
    (it) => it.nickname,
  );

function setDirection(next: FollowDirection): void {
  if (direction.value === next) return;
  direction.value = next;
  void reload();
}

onMounted(() => void reload());
</script>

<template>
  <div data-testid="s20-follow">
    <div class="d-flex gap-2 mb-3" role="group" aria-label="팔로우 목록 종류">
      <button
        type="button"
        class="btn btn-sm touch-btn chip"
        :class="direction === 'following' ? 'is-active' : ''"
        :aria-pressed="direction === 'following'"
        data-testid="s20-follow-following"
        @click="setDirection('following')"
      >
        팔로잉
      </button>
      <button
        type="button"
        class="btn btn-sm touch-btn chip"
        :class="direction === 'followers' ? 'is-active' : ''"
        :aria-pressed="direction === 'followers'"
        data-testid="s20-follow-followers"
        @click="setDirection('followers')"
      >
        팔로워
      </button>
    </div>

    <LoadingState v-if="loading" label="팔로우 목록을 불러오는 중…" variant="skeleton" />
    <ErrorState
      v-else-if="error"
      :error="error"
      title="팔로우 목록을 불러오지 못했어요"
      @retry="reload"
    />
    <EmptyState
      v-else-if="items.length === 0"
      :title="
        direction === 'following'
          ? '아직 팔로우한 연구원이 없어요'
          : '아직 나를 팔로우한 연구원이 없어요'
      "
      description="라운지에서 관심 가는 연구원을 찾아보세요."
    >
      <template #action>
        <RouterLink to="/lounge" class="btn btn-outline-light btn-sm" data-testid="s20-follow-find">
          연구원 찾기
        </RouterLink>
      </template>
    </EmptyState>
    <template v-else>
      <ul class="list-unstyled d-flex flex-wrap gap-2 mb-0">
        <li v-for="r in items" :key="r.nickname">
          <RouterLink
            :to="`/researchers/${encodeURIComponent(r.nickname)}`"
            class="item d-inline-block"
            :data-testid="`s20-researcher-${r.nickname}`"
          >
            {{ r.nickname }}
          </RouterLink>
        </li>
      </ul>
      <LoadMore
        :has-more="nextCursor !== null"
        :loading="loadingMore"
        :error="moreError"
        testid="s20-follow"
        @more="loadMore"
      />
    </template>
  </div>
</template>

<style scoped>
.item {
  padding: 0.5rem 1rem;
  border: 1px solid var(--panel-border);
  border-radius: 999px;
  color: var(--color-ink-strong);
  text-decoration: none;
  min-height: 44px;
  line-height: 1.75;
}

.item:hover,
.item:focus-visible {
  border-color: var(--color-ink-subtle);
}

.chip {
  color: var(--color-ink);
  border: 1px solid var(--color-line);
}

.chip.is-active {
  color: var(--color-ink-strong);
  border-color: var(--color-building-my-lab);
  box-shadow: inset 0 0 0 1px var(--color-building-my-lab);
}
</style>
