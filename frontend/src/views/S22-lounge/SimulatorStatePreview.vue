<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import { summarizeSimulatorState } from "./loungeFormat";

const props = withDefaults(
  defineProps<{
    state: unknown;
    removable?: boolean;
    /** 첨부 상태 밖에서 알려 준 실험 slug(S13 연동). 상태 안의 slug가 우선한다. */
    experimentSlug?: string | null;
  }>(),
  { removable: false, experimentSlug: null },
);

const emit = defineEmits<{ remove: [] }>();

const summary = computed(() => summarizeSimulatorState(props.state));
const slug = computed(() => summary.value?.experimentSlug ?? props.experimentSlug ?? null);
</script>

<template>
  <div
    v-if="summary"
    class="sim-preview d-flex flex-wrap align-items-center justify-content-between gap-2 px-3 py-2"
    data-testid="sim-preview"
  >
    <div class="sim-preview-body d-flex flex-column gap-1">
      <span class="small text-ink-muted">첨부한 시뮬레이터 상태</span>
      <span class="d-flex flex-wrap align-items-center gap-2">
        <span class="badge sim-type-badge sim-wrap" data-testid="sim-preview-type">
          {{ summary.typeLabel }}
        </span>
        <span
          v-if="summary.summary"
          class="font-mono text-ink-strong sim-wrap"
          data-testid="sim-preview-summary"
        >
          {{ summary.summary }}
        </span>
      </span>
    </div>
    <div class="d-flex flex-wrap gap-2">
      <RouterLink
        v-if="slug"
        :to="`/experiments/${encodeURIComponent(slug)}`"
        class="btn btn-outline-light btn-sm touch-btn"
        data-testid="sim-preview-open"
      >
        이 실험 열기
      </RouterLink>
      <button
        v-if="removable"
        type="button"
        class="btn btn-outline-light btn-sm touch-btn"
        data-testid="sim-preview-remove"
        @click="emit('remove')"
      >
        첨부 빼기
      </button>
    </div>
  </div>
</template>

<style scoped>
.sim-preview {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-left: 3px solid var(--color-building-lounge);
  border-radius: var(--panel-radius-sm);
}

/* API로 직접 만든 공백 없는 긴 값도 줄을 바꿔 가로로 넘치지 않게 한다. */
.sim-preview-body {
  min-width: 0;
  max-width: 100%;
}

.sim-wrap {
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
  word-break: break-word;
  white-space: normal;
  text-align: start;
}

.sim-type-badge {
  background-color: color-mix(in srgb, var(--color-building-lounge) 22%, transparent);
  border: 1px solid var(--color-building-lounge);
  color: var(--color-ink-strong);
  font-weight: 600;
}

.touch-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
}
</style>
