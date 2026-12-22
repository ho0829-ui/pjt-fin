<script setup lang="ts">
import { computed, ref } from "vue";

import type { ExperimentDetail } from "@/api/experiments";
import MarkdownView from "@/components/markdown/MarkdownView.vue";

import { splitIntroSections } from "./introSections";

const props = defineProps<{
  experiment: ExperimentDetail;
  hasQuestions: boolean;
}>();

const emit = defineEmits<{
  next: [];
  skipToOperate: [];
}>();

const sections = computed(() => splitIntroSections(props.experiment.content ?? ""));
const page = ref(0);
const section = computed(() => sections.value[page.value] ?? null);
const nextSection = computed(() => sections.value[page.value + 1] ?? null);

const root = ref<HTMLElement | null>(null);

function openPage(index: number): void {
  page.value = index;
  // 긴 글을 읽다 넘겨도 다음 장은 처음부터 보인다.
  root.value?.scrollIntoView?.({ block: "start" });
}

function isSafeHttpUrl(url: string): boolean {
  return /^https?:\/\//i.test(url.trim());
}
</script>

<template>
  <section ref="root" class="step-flow" data-testid="step-intro">
    <nav v-if="sections.length > 1" class="intro-toc segment" aria-label="설명 차례">
      <button
        v-for="(item, index) in sections"
        :key="item.title"
        type="button"
        :class="{ 'is-active': index === page }"
        :aria-current="index === page ? 'true' : undefined"
        :data-testid="`intro-section-${index}`"
        @click="openPage(index)"
      >
        {{ item.title }}
      </button>
    </nav>

    <div class="intro-content" data-testid="experiment-content">
      <h2 v-if="section && sections.length > 1" class="step-title">{{ section.title }}</h2>
      <MarkdownView :source="section?.body || '실험 설명이 준비 중이에요.'" />
    </div>

    <section
      v-if="experiment.sources.length > 0 && !nextSection"
      class="pt-2"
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
          <span v-if="source.license" class="tag">
            {{ source.license }}
          </span>
        </li>
      </ul>
    </section>

    <div class="step-footer">
      <button
        v-if="page > 0"
        type="button"
        class="btn btn-outline-light"
        data-testid="intro-prev-section"
        @click="openPage(page - 1)"
      >
        ← 이전
      </button>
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
        class="btn ms-auto"
        :class="nextSection ? 'btn-outline-light' : 'accent-btn'"
        data-testid="intro-next-btn"
        @click="emit('next')"
      >
        {{ hasQuestions ? "② 예측 퀴즈로 →" : "② 예측 단계 보기 →" }}
      </button>
      <button
        v-if="nextSection"
        type="button"
        class="btn accent-btn"
        data-testid="intro-next-section"
        @click="openPage(page + 1)"
      >
        다음: {{ nextSection.title }} →
      </button>
    </div>
  </section>
</template>

<style scoped>
.intro-toc {
  --accent: var(--exp-accent);

  flex-wrap: wrap;
  align-self: flex-start;
}
.intro-content {
  font-size: 1.0625rem;
}

.source-link {
  color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) var(--accent-text-mix),
    var(--color-ink-strong)
  );
  text-decoration: underline;
  justify-content: flex-start;
  min-width: auto;
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-os));
  border-color: var(--exp-accent, var(--color-building-os));
  color: var(--color-on-accent);
  font-weight: 700;
}
</style>
