<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { getMyFollowPage, type FollowDirection, type FollowResearcherItem } from "@/api/myLab";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import UserAvatar from "@/components/UserAvatar.vue";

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
    <div class="segment segment--sub mb-3" role="group" aria-label="팔로우 목록 종류">
      <button
        type="button"
        :class="direction === 'following' ? 'is-active' : ''"
        :aria-pressed="direction === 'following'"
        data-testid="s20-follow-following"
        @click="setDirection('following')"
      >
        팔로잉
      </button>
      <button
        type="button"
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
      <ul class="people">
        <li v-for="r in items" :key="r.nickname">
          <RouterLink
            :to="`/researchers/${encodeURIComponent(r.nickname)}`"
            class="person"
            :data-testid="`s20-researcher-${r.nickname}`"
          >
            <UserAvatar :nickname="r.nickname" class="person__avatar" />
            <span class="person__name">{{ r.nickname }}</span>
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
.people {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(7rem, 1fr));
  gap: 0.5rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.person {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  align-items: center;
  padding: 1rem 0.5rem;
  color: var(--color-ink-strong);
  text-decoration: none;
  border-radius: 1.25rem;
}

.person:hover {
  background-color: var(--fill);
}

.person__avatar {
  --tile-size: 4rem;
}

.person__name {
  max-width: 100%;
  overflow: hidden;
  font-size: 0.9375rem;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
