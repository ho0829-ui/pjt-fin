<script setup lang="ts">
import { onMounted } from "vue";
import { RouterLink } from "vue-router";

import { getAdminGbEvents, type GbEvent } from "@/api/admin";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import LoadMore from "@/views/S20-my-lab/LoadMore.vue";
import { useCursorList } from "@/views/S20-my-lab/useCursorList";
import { formatKstDateTime } from "@/views/S22-lounge/loungeFormat";

import { GB_STATUS, isOverdue } from "./gbEvent";

const { items, nextCursor, loading, error, loadingMore, moreError, reload, loadMore } =
  useCursorList<GbEvent>(getAdminGbEvents, (event) => event.id);

onMounted(() => void reload());
</script>

<template>
  <div class="d-flex flex-column gap-3">
    <RouterLink
      :to="{ query: { new: '1' } }"
      class="btn btn-light align-self-start"
      data-testid="a1-new"
    >
      새 회차 만들기
    </RouterLink>
    <Panel v-if="loading">
      <LoadingState label="회차를 불러오는 중…" variant="skeleton" />
    </Panel>
    <Panel v-else-if="error">
      <ErrorState :error="error" title="회차를 불러오지 못했어요" @retry="reload" />
    </Panel>
    <Panel v-else-if="items.length === 0">
      <EmptyState title="아직 회차가 없어요" description="문제를 골라 첫 회차를 만들어 보세요." />
    </Panel>
    <template v-else>
      <ul class="feed">
        <li v-for="event in items" :key="event.id" :data-testid="`a1-event-${event.id}`">
          <div class="feed__row event-row">
            <div class="feed__text">
              <RouterLink
                :to="{ query: { event: String(event.id) } }"
                class="feed__title stretched-link"
                >{{ event.title }}</RouterLink
              >
              <div class="feed__meta">
                <span class="tag" :class="GB_STATUS[event.status].tag">
                  {{ GB_STATUS[event.status].label }}
                </span>
                <span>{{ formatKstDateTime(event.scheduled_at) }}</span>
                <span v-if="isOverdue(event)">시작 시각이 지났어요</span>
                <span>문제 {{ event.question_count }}개</span>
                <span v-if="event.status !== 'scheduled'"
                  >참가 {{ event.participant_count }}명</span
                >
              </div>
            </div>
            <span class="feed__chevron" aria-hidden="true" />
          </div>
        </li>
      </ul>
      <LoadMore
        :has-more="nextCursor !== null"
        :loading="loadingMore"
        :error="moreError"
        testid="a1"
        @more="loadMore"
      />
    </template>
  </div>
</template>

<style scoped>
/* 그림 타일이 없는 줄이라 나눔 선도 글이 시작하는 자리에 맞춘다. */
.feed > li + li .event-row::before {
  left: 1.25rem;
}
</style>
