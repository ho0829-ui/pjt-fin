<script setup lang="ts">
import type { ExperimentDetail } from "@/api/experiments";
import MarkdownView from "@/components/markdown/MarkdownView.vue";

defineProps<{
  experiment: ExperimentDetail;
  hasQuestions: boolean;
}>();

const emit = defineEmits<{
  next: [];
  skipToOperate: [];
}>();

function isSafeHttpUrl(url: string): boolean {
  return /^https?:\/\//i.test(url.trim());
}
</script>

<template>
  <section class="d-flex flex-column gap-4" data-testid="step-intro">
    <div v-if="experiment.concepts.length > 0" class="d-flex flex-wrap gap-2">
      <span
        v-for="concept in experiment.concepts"
        :key="concept.id"
        class="badge rounded-pill concept-chip"
        data-testid="concept-chip"
      >
        {{ concept.name }}
      </span>
    </div>

    <div class="intro-content" data-testid="experiment-content">
      <slot name="markdown">
        <MarkdownView :source="experiment.content || '실험 설명이 준비 중이에요.'" />
      </slot>
    </div>

    <section
      v-if="experiment.sources.length > 0"
      class="border-top border-line pt-3"
      aria-label="참고 출처"
      data-testid="experiment-sources"
    >
      <h2 class="h6 text-ink-muted mb-2">출처</h2>
      <ul class="list-unstyled d-flex flex-column gap-2 mb-0 small">
        <li
          v-for="(source, idx) in experiment.sources"
          :key="`${source.url}-${idx}`"
          class="d-flex flex-wrap align-items-center gap-2"
        >
          <a
            v-if="isSafeHttpUrl(source.url)"
            :href="source.url.trim()"
            target="_blank"
            rel="noopener noreferrer"
            class="source-link touch-target"
          >
            {{ source.title }}
          </a>
          <span v-else class="text-ink" data-testid="source-plain-text">
            {{ source.title }}
          </span>
          <span v-if="source.license" class="badge bg-surface-card text-ink-subtle border">
            {{ source.license }}
          </span>
        </li>
      </ul>
    </section>

    <div class="d-flex flex-wrap justify-content-end gap-2 pt-2">
      <button
        v-if="!hasQuestions"
        type="button"
        class="btn btn-outline-light"
        data-testid="intro-skip-to-operate"
        @click="emit('skipToOperate')"
      >
        ③ 조작으로 바로 가기
      </button>
      <button
        type="button"
        class="btn accent-btn"
        data-testid="intro-next-btn"
        @click="emit('next')"
      >
        {{ hasQuestions ? "② 예측 퀴즈로 →" : "② 예측 단계 보기 →" }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.concept-chip {
  background-color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) 16%,
    transparent
  );
  border: 1px solid color-mix(in srgb, var(--exp-accent, var(--color-building-os)) 45%, transparent);
  color: var(--color-ink-strong);
  font-weight: 500;
  padding: 0.45rem 0.75rem;
}

.intro-plain-text {
  white-space: pre-wrap;
  line-height: 1.7;
  color: var(--color-ink);
}

.source-link {
  color: var(--exp-accent, var(--color-building-os));
  text-decoration: underline;
  justify-content: flex-start;
  min-width: auto;
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-base);
  font-weight: 700;
}
</style>
