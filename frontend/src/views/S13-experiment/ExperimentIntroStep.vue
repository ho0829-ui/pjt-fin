<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";

import type { ExperimentDetail } from "@/api/experiments";
import { findConcept, splitIntroSections } from "./introSections";
import IntroSectionBody from "./IntroSectionBody.vue";

const props = defineProps<{
  experiment: ExperimentDetail;
  hasQuestions: boolean;
  /** 전체 화면으로 학습하는 중. 접어 둔 문장까지 모두 편다. */
  wide?: boolean;
}>();

const emit = defineEmits<{
  next: [];
  skipToOperate: [];
  /** 처음 연 장 말고 더 넘겨 본 비율(0~1) */
  read: [ratio: number];
}>();

const sections = computed(() => splitIntroSections(props.experiment.content ?? ""));
const page = ref(0);
const section = computed(() => sections.value[page.value] ?? null);
const conceptNames = computed(() => props.experiment.concepts.map((concept) => concept.name));
const nextSection = computed(() => sections.value[page.value + 1] ?? null);

const visited = new Set<number>();
watch(
  page,
  (index) => {
    visited.add(index);
    if (sections.value.length > 1) emit("read", (visited.size - 1) / (sections.value.length - 1));
  },
  { immediate: true },
);

const root = ref<HTMLElement | null>(null);
const bodyRef = ref<InstanceType<typeof IntroSectionBody> | null>(null);

function openPage(index: number): void {
  page.value = index;
  // 긴 글을 읽다 넘겨도 다음 장은 처음부터 보인다.
  root.value?.scrollIntoView?.({ block: "start" });
}

defineExpose({
  /** 왼쪽 장면의 개념 이름표를 누르면 그 개념을 설명하는 문장으로 간다. */
  async showConcept(name: string): Promise<void> {
    // 글에서 못 찾으면 첫 장의 핵심 문장으로 간다.
    const target = findConcept(sections.value, name) ?? { section: 0, item: 0 };
    page.value = target.section;
    await nextTick();
    await bodyRef.value?.focusItem(target.item);
  },
});

function isSafeHttpUrl(url: string): boolean {
  return /^https?:\/\//i.test(url.trim());
}
</script>

<template>
  <section ref="root" class="step-flow" data-testid="step-intro">
    <nav v-if="sections.length > 1" class="intro-toc" aria-label="설명 차례">
      <button
        v-for="(item, index) in sections"
        :key="item.title"
        type="button"
        class="intro-toc__item"
        :class="{ 'is-active': index === page, 'is-done': index < page }"
        :aria-current="index === page ? 'true' : undefined"
        :aria-label="`${index + 1}. ${item.title}`"
        :title="item.title"
        :data-testid="`intro-section-${index}`"
        @click="openPage(index)"
      >
        <span class="intro-toc__bar" aria-hidden="true"></span>
      </button>
    </nav>

    <div class="intro-content" data-testid="experiment-content">
      <template v-if="section">
        <h2 v-if="sections.length > 1" class="step-title mb-3">
          <span class="intro-count">{{ page + 1 }} / {{ sections.length }}</span>
          {{ section.title }}
        </h2>
        <IntroSectionBody
          :key="page"
          ref="bodyRef"
          :section="section"
          :concept-names="conceptNames"
          :wide="wide"
        />
      </template>
      <p v-else class="mb-0">실험 설명이 준비 중이에요.</p>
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
        aria-label="이전 장"
        @click="openPage(page - 1)"
      >
        ←
      </button>
      <button
        v-if="!hasQuestions"
        type="button"
        class="btn btn-outline-light"
        data-testid="intro-skip-to-operate"
        @click="emit('skipToOperate')"
      >
        ③ 조작으로 →
      </button>
      <button
        type="button"
        class="btn ms-auto"
        :class="nextSection ? 'btn-outline-light' : 'accent-btn'"
        data-testid="intro-next-btn"
        @click="emit('next')"
      >
        {{ hasQuestions ? "② 예측 퀴즈로 →" : "② 예측 단계 →" }}
      </button>
      <button
        v-if="nextSection"
        type="button"
        class="btn accent-btn"
        data-testid="intro-next-section"
        :aria-label="`다음: ${nextSection.title}`"
        @click="openPage(page + 1)"
      >
        다음 →
      </button>
    </div>
  </section>
</template>

<style scoped>
/* 몇 장 중 어디를 읽고 있는지 보여 주는 진행 막대. 누르면 그 장으로 간다. */
.intro-toc {
  display: flex;
  gap: 0.375rem;
}

.intro-toc__item {
  display: flex;
  flex: 1 1 0;
  align-items: center;
  min-width: 0;
  min-height: var(--touch-min);
  padding: 0;
  background: none;
  border: 0;
}

.intro-toc__bar {
  width: 100%;
  height: 0.375rem;
  background-color: var(--color-line);
  border-radius: 999px;
  transition: background-color 150ms ease;
}

.intro-toc__item:hover .intro-toc__bar {
  background-color: var(--color-ink-subtle);
}

.intro-toc__item.is-done .intro-toc__bar {
  background-color: color-mix(in srgb, var(--exp-accent) 50%, var(--color-line));
}

.intro-toc__item.is-active .intro-toc__bar {
  background-color: var(--exp-accent);
}

.intro-count {
  display: block;
  color: var(--color-ink-muted);
  font-size: 0.875rem;
  font-weight: 600;
}

.intro-content {
  font-size: 1rem;
}

/* 글이 길어도 다음 버튼이 늘 보이게 칸 아래에 붙인다. */
@media (min-width: 992px) {
  .step-flow {
    gap: 0.75rem;
  }

  .step-footer {
    position: sticky;
    bottom: -1.5rem;
    margin: auto -2rem -1.5rem;
    padding: 1rem 2rem;
    background-color: var(--color-card);
    border-top: 1px solid var(--color-line);
  }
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
