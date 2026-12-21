<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";

import AiBudgetExceeded from "@/components/ai/AiBudgetExceeded.vue";

import { isExperimentSlug } from "./slug";
import TaMarkdown from "./TaMarkdown.vue";
import type { ChatMessage } from "./useTaChat";

const props = withDefaults(defineProps<{ message: ChatMessage; canRetry?: boolean }>(), {
  canRetry: false,
});

const emit = defineEmits<{ retry: [] }>();

const route = useRoute();

const HINT_LABELS: Record<number, string> = {
  1: "1단계 · 되묻기",
  2: "2단계 · 개념 힌트",
  3: "3단계 · 정답 보기",
};

const hintLabel = computed(() =>
  props.message.hintLevel ? (HINT_LABELS[props.message.hintLevel] ?? null) : null,
);

const isBudget = computed(
  () => props.message.status === "error" && props.message.errorCode === "AI_BUDGET_EXCEEDED",
);
const isUnavailable = computed(() => props.message.status === "error" && !isBudget.value);

/**
 * 같은 실험·소제목 출처는 한 번만 보여 준다.
 * slug 형식이 맞을 때만 실험 링크를 만들고, 아니면 제목만 보여 준다(서버 DB·의미 캐시 값도 검사).
 */
const uniqueSources = computed(() => {
  const seen = new Set<string>();
  return props.message.sources
    .filter((s) => {
      const key = `${s.experiment_slug}\u0000${s.heading}`;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .map((s) => ({
      key: `${s.experiment_slug}:${s.heading}`,
      heading: s.heading,
      slug: isExperimentSlug(s.experiment_slug) ? s.experiment_slug : null,
    }));
});

const budgetLink = computed(() => ({
  name: "E02",
  state: {
    hint: props.message.fallbackHint ?? undefined,
    back: route?.fullPath,
  },
}));
</script>

<template>
  <div
    v-if="message.role === 'user'"
    class="ta-bubble ta-bubble-user align-self-end"
    data-testid="ta-message-user"
  >
    <p v-if="hintLabel" class="ta-bubble-meta mb-1">{{ hintLabel }}</p>
    <p class="mb-0 ta-plain">{{ message.content }}</p>
  </div>

  <div
    v-else
    class="ta-bubble ta-bubble-assistant align-self-stretch"
    :data-status="message.status"
    data-testid="ta-message-assistant"
  >
    <div class="d-flex flex-wrap align-items-center gap-2 mb-1">
      <span class="ta-bubble-meta">조교{{ hintLabel ? ` · ${hintLabel}` : "" }}</span>
      <span
        v-if="message.cacheHit"
        class="badge rounded-pill border border-line text-ink-subtle fw-normal"
        title="같은 질문에 대한 저장된 답을 다시 보여 줘요"
        data-testid="ta-cache-hit"
      >
        저장된 답변
      </span>
    </div>

    <AiBudgetExceeded v-if="isBudget" class="p-0" :fallback-hint="message.fallbackHint">
      <RouterLink
        :to="budgetLink"
        class="btn btn-sm btn-outline-light"
        data-testid="ta-budget-link"
      >
        AI 사용 한도 안내
      </RouterLink>
    </AiBudgetExceeded>

    <template v-else>
      <p
        v-if="message.status === 'streaming' && message.content === ''"
        class="small text-ink-muted mb-0 d-flex align-items-center gap-2"
        data-testid="ta-thinking"
      >
        <span class="spinner-border spinner-border-sm" aria-hidden="true" />
        조교가 답을 준비하고 있어요…
      </p>
      <p
        v-else-if="message.status === 'streaming'"
        class="mb-0 ta-plain"
        data-testid="ta-streaming-text"
      >
        {{ message.content }}<span class="ta-caret" aria-hidden="true" />
      </p>
      <TaMarkdown v-else-if="message.content !== ''" :source="message.content" />

      <p
        v-if="message.status === 'aborted'"
        class="small text-ink-subtle mb-0 mt-1"
        data-testid="ta-aborted"
      >
        답변을 멈췄어요.
      </p>

      <!-- 대화 영역(aria-live)이 읽어 주므로 role="alert"를 따로 두지 않는다(두 번 읽힘 방지). -->
      <div
        v-if="isUnavailable"
        class="ta-error mt-2 p-2 d-flex flex-column gap-2"
        data-testid="ta-unavailable"
      >
        <p class="small text-ink-strong mb-0">
          조교 연결이 중간에 끊겼어요.{{
            message.content !== "" ? " 받은 데까지만 보여 드려요." : ""
          }}
        </p>
        <div v-if="message.fallbackHint" data-testid="ta-fallback-hint">
          <p class="small text-ink-subtle mb-1">기본 힌트</p>
          <p class="small text-ink mb-0">{{ message.fallbackHint }}</p>
        </div>
        <div v-if="canRetry">
          <button
            type="button"
            class="btn btn-sm btn-outline-light"
            data-testid="ta-retry"
            @click="emit('retry')"
          >
            다시 시도
          </button>
        </div>
      </div>
    </template>

    <div
      v-if="uniqueSources.length > 0 && message.status !== 'streaming'"
      class="mt-2 pt-2 border-top border-line"
      data-testid="ta-sources"
    >
      <p class="ta-bubble-meta mb-1">출처</p>
      <ul class="list-unstyled small mb-0 d-flex flex-column gap-1">
        <li v-for="source in uniqueSources" :key="source.key" data-testid="ta-source">
          <template v-if="source.slug">
            <RouterLink :to="`/experiments/${source.slug}`" class="ta-source-link">
              {{ source.heading }}
            </RouterLink>
            <span class="text-ink-subtle font-mono"> · {{ source.slug }}</span>
          </template>
          <span v-else class="text-ink">{{ source.heading }}</span>
        </li>
      </ul>
    </div>
  </div>
</template>

<style scoped>
.ta-bubble {
  border-radius: var(--panel-radius-sm);
  padding: 0.6rem 0.8rem;
  max-width: 100%;
  word-break: keep-all;
  overflow-wrap: anywhere;
}

.ta-bubble-user {
  max-width: 88%;
  background-color: color-mix(in srgb, var(--color-ink-strong) 10%, var(--color-card));
  border: 1px solid var(--color-line);
}

.ta-bubble-assistant {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
}

.ta-bubble-meta {
  font-size: 0.75rem;
  color: var(--color-ink-subtle);
}

/* 사용자 말풍선 배경은 카드보다 밝아 subtle(3.98:1)로는 부족하다. */
.ta-bubble-user .ta-bubble-meta {
  color: var(--color-ink-muted);
}

.ta-plain {
  white-space: pre-wrap;
  color: var(--color-ink);
}

.ta-caret {
  display: inline-block;
  width: 0.45em;
  height: 1em;
  margin-left: 2px;
  vertical-align: text-bottom;
  background-color: var(--color-ink-muted);
  animation: ta-blink 1s steps(1) infinite;
}

@keyframes ta-blink {
  50% {
    opacity: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .ta-caret {
    animation: none;
  }
}

.ta-error {
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
  background-color: var(--color-device);
}

/* 건물 색(--exp-accent)은 자료구조 보라에서 4.30:1이라 밝은 글자 + 밑줄로 둔다. */
.ta-source-link {
  color: var(--color-ink-strong);
  text-decoration: underline;
}
</style>
