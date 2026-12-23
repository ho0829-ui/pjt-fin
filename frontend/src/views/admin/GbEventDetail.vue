<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import { getAdminGbEvent, type GbAdminEvent } from "@/api/admin";
import { normalizeApiError, type ApiError } from "@/api/errors";
import AppIcon from "@/components/AppIcon.vue";
import Panel from "@/components/Panel.vue";
import { EmptyState, ErrorState, LoadingState } from "@/components/states";
import { formatKstDateTime } from "@/views/S22-lounge/loungeFormat";

import { GB_RUN_NOT_READY, GB_STATUS, isOverdue, labLabel } from "./gbEvent";

const props = defineProps<{ eventId: number }>();

const event = ref<GbAdminEvent | null>(null);
const loading = ref(true);
const error = ref<ApiError | null>(null);
let disposed = false;

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    const next = await getAdminGbEvent(props.eventId);
    if (!disposed) event.value = next;
  } catch (err: unknown) {
    if (!disposed) error.value = normalizeApiError(err);
  } finally {
    if (!disposed) loading.value = false;
  }
}

onMounted(() => void load());
onBeforeUnmount(() => {
  disposed = true;
});
</script>

<template>
  <div class="d-flex flex-column gap-3">
    <RouterLink
      to="/admin/golden-bell"
      class="btn btn-outline-light btn-sm align-self-start"
      data-testid="a1-back"
    >
      ← 회차 목록
    </RouterLink>
    <Panel v-if="loading">
      <LoadingState label="회차를 불러오는 중…" variant="skeleton" />
    </Panel>
    <Panel v-else-if="error?.status === 404" data-testid="a1-not-found">
      <EmptyState title="회차를 찾을 수 없어요" description="주소가 잘못됐거나 없는 회차예요." />
    </Panel>
    <Panel v-else-if="error">
      <ErrorState :error="error" title="회차를 불러오지 못했어요" @retry="load" />
    </Panel>
    <template v-else-if="event">
      <Panel as="section" data-testid="a1-detail">
        <h3 class="section-title mb-2">{{ event.title }}</h3>
        <div class="feed__meta mb-3">
          <span class="tag" :class="GB_STATUS[event.status].tag">
            {{ GB_STATUS[event.status].label }}
          </span>
          <span>{{ formatKstDateTime(event.scheduled_at) }} (한국 시각)</span>
          <span v-if="isOverdue(event)">시작 시각이 지났어요</span>
          <span>문제 {{ event.question_count }}개</span>
          <span>한 문제 {{ event.time_limit_sec }}초</span>
          <span>참가 {{ event.participant_count }}명</span>
        </div>
        <p
          v-if="event.status !== 'ended'"
          class="soft-box px-3 py-2 mb-0"
          data-testid="a1-run-note"
        >
          {{ GB_RUN_NOT_READY }}
        </p>
      </Panel>

      <Panel as="section" aria-labelledby="a1-questions-title">
        <h3 id="a1-questions-title" class="section-title mb-3">문제와 정답</h3>
        <ol class="list-unstyled d-flex flex-column gap-4 mb-0">
          <li v-for="q in event.questions" :key="q.seq" :data-testid="`a1-question-${q.seq}`">
            <p class="small text-ink-muted mb-1">{{ q.seq }}번 · {{ labLabel(q.building_slug) }}</p>
            <p class="fw-bold text-ink-strong mb-2">{{ q.body }}</p>
            <ul class="list-unstyled d-flex flex-column gap-1 mb-2">
              <li
                v-for="(choice, index) in q.choices"
                :key="index"
                class="choice px-3 py-2"
                :class="index === q.answer ? 'tint-box fw-semibold' : 'soft-box'"
              >
                <span>{{ choice }}</span>
                <span v-if="index === q.answer" class="tag tag--good" data-testid="a1-answer">
                  <AppIcon name="check" />정답
                </span>
              </li>
            </ul>
            <p v-if="q.explanation" class="text-ink-muted mb-0">{{ q.explanation }}</p>
          </li>
        </ol>
      </Panel>
    </template>
  </div>
</template>

<style scoped>
.choice {
  display: flex;
  gap: 0.75rem;
  align-items: center;
  justify-content: space-between;
}
</style>
