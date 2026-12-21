<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { AdvisorAssignmentItem } from "@/api/advisor";
import { BUILDING_SLUGS, buildingColorVar, type BuildingSlug } from "@/styles/tokens";

import { ASSIGNMENT_STATUS_LABELS, assignmentStartLink, formatDueLabel } from "./assignmentHelpers";

interface Props {
  item: AdvisorAssignmentItem;
  pending?: boolean;
  error?: string | null;
  nowMs?: number;
}

const props = withDefaults(defineProps<Props>(), {
  pending: false,
  error: null,
  nowMs: undefined,
});

const emit = defineEmits<{
  complete: [item: AdvisorAssignmentItem];
}>();

const titleId = computed(() => `t3-assignment-${props.item.id}-title`);
const misconceptionId = computed(() => `t3-assignment-${props.item.id}-misconception`);
const startLabel = computed(() => (props.item.status === "done" ? "다시 실험하기" : "과제 시작"));
/** 카드마다 버튼 이름이 같지 않도록 보이는 문구 뒤에 실험 제목을 붙인다(보이는 문구로 시작). */
const startAriaLabel = computed(() => `${startLabel.value} · ${props.item.experiment_title}`);
const completeAriaLabel = computed(() => `완료로 표시 · ${props.item.experiment_title}`);
/** 같은 실험의 과제가 둘 이상일 때 오개념으로 구분한다. */
const describedBy = computed(() => (props.item.misconception ? misconceptionId.value : undefined));
const due = computed(() => formatDueLabel(props.item.due_at, props.item.status, props.nowMs));
const statusLabel = computed(
  () => ASSIGNMENT_STATUS_LABELS[props.item.status] ?? props.item.status,
);
const startLink = computed(() => assignmentStartLink(props.item));
const canComplete = computed(() => props.item.status !== "done");

const accentStyle = computed(() => {
  const slug = props.item.building_slug;
  const accent: BuildingSlug = (BUILDING_SLUGS as readonly string[]).includes(slug)
    ? (slug as BuildingSlug)
    : "os";
  return { "--t3-accent": buildingColorVar(accent) };
});

function onComplete(): void {
  if (props.pending || !canComplete.value) return;
  emit("complete", props.item);
}
</script>

<template>
  <article
    class="t3-card p-3 d-flex flex-column gap-2"
    :style="accentStyle"
    :aria-labelledby="titleId"
    :data-testid="`t3-card-${item.id}`"
    :data-status="item.status"
  >
    <div class="d-flex align-items-start justify-content-between gap-2">
      <h4 :id="titleId" class="h6 mb-0 text-ink-strong t3-card__title">
        {{ item.experiment_title }}
      </h4>
      <span
        class="badge t3-status flex-shrink-0"
        :class="`t3-status--${item.status}`"
        :data-testid="`t3-status-${item.id}`"
      >
        {{ statusLabel }}
      </span>
    </div>

    <p
      v-if="item.misconception"
      :id="misconceptionId"
      class="small mb-0 t3-misconception p-2"
      :data-testid="`t3-misconception-${item.id}`"
    >
      <span class="text-ink-subtle">오개념</span>
      <span class="text-ink-strong ms-1">{{ item.misconception }}</span>
    </p>

    <p class="small text-ink mb-0" :data-testid="`t3-reason-${item.id}`">
      {{ item.reason }}
    </p>

    <p v-if="due" class="small mb-0 text-ink-muted" :data-testid="`t3-due-${item.id}`">
      기한 {{ due.date }}
      <span
        v-if="due.remaining"
        class="ms-1 fw-semibold"
        :class="due.urgent ? 't3-due--urgent' : 'text-ink-strong'"
      >
        · {{ due.remaining }}
      </span>
    </p>

    <p
      v-if="error"
      class="small mb-0 t3-card__error"
      role="alert"
      :data-testid="`t3-complete-error-${item.id}`"
    >
      {{ error }}
    </p>

    <div class="d-flex flex-wrap gap-2 mt-1">
      <RouterLink
        :to="startLink"
        class="btn btn-sm t3-start touch-btn"
        :aria-label="startAriaLabel"
        :aria-describedby="describedBy"
        :data-testid="`t3-start-${item.id}`"
      >
        {{ startLabel }}
      </RouterLink>
      <button
        v-if="canComplete"
        type="button"
        class="btn btn-sm btn-outline-light touch-btn"
        :disabled="pending"
        :aria-busy="pending ? 'true' : undefined"
        :aria-label="completeAriaLabel"
        :aria-describedby="describedBy"
        :data-testid="`t3-complete-${item.id}`"
        @click="onComplete"
      >
        완료로 표시
      </button>
    </div>
  </article>
</template>

<style scoped>
.t3-card {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-left: 3px solid var(--t3-accent, var(--color-building-os));
  border-radius: var(--panel-radius-sm);
}

.t3-card__title {
  word-break: keep-all;
}

.t3-misconception {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
}

.t3-status {
  font-weight: 600;
  border: 1px solid var(--color-line);
  background-color: var(--color-device);
  color: var(--color-ink-muted);
}

.t3-status--assigned {
  border-color: var(--t3-accent, var(--color-building-os));
  color: var(--color-ink-strong);
}

.t3-status--done {
  border-color: var(--color-live);
  color: var(--color-ink-strong);
}

.t3-due--urgent {
  color: var(--color-building-hall);
}

.t3-card__error {
  color: var(--color-building-lounge);
}

.t3-start {
  background-color: var(--t3-accent, var(--color-building-os));
  border-color: var(--t3-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}

.t3-start:hover,
.t3-start:focus-visible {
  color: var(--color-base);
  opacity: 0.9;
}

/* 완료 뒤 포커스가 이 링크로 오므로 위치가 분명히 보이게 한다. */
.t3-start:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.touch-btn {
  min-height: var(--touch-min);
  display: inline-flex;
  align-items: center;
}
</style>
