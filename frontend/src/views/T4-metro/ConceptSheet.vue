<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { getConceptDetail, type ConceptDetail, type ConceptRef } from "@/api/concepts";
import { normalizeApiError, type ApiError } from "@/api/errors";
import { ErrorState, LoadingState } from "@/components/states";

import { lineColorOf, lineOf } from "./metroGraph";

const props = defineProps<{ slug: string; name: string; buildingSlug: string | null }>();
const emit = defineEmits<{ select: [slug: string]; close: [] }>();

/** 요약이 이보다 길면 접어 둔다. */
const SUMMARY_FOLD = 140;
const CHIP_FOLD = 6;

const detail = ref<ConceptDetail | null>(null);
const error = ref<ApiError | null>(null);
const expanded = ref(false);
const openGroups = ref<ReadonlySet<string>>(new Set());
const sheetRef = ref<HTMLElement | null>(null);
let seq = 0;

const line = computed(() => lineOf(props.buildingSlug));
const summary = computed(() => detail.value?.summary?.trim() ?? "");

const groups = computed(() => {
  if (!detail.value) return [];
  const build = (key: string, label: string, all: readonly ConceptRef[]) => ({
    key,
    label,
    hidden: openGroups.value.has(key) ? 0 : Math.max(0, all.length - CHIP_FOLD),
    items: openGroups.value.has(key) ? all : all.slice(0, CHIP_FOLD),
  });
  return [
    build("before", "먼저 볼 개념", detail.value.prerequisites),
    build("after", "다음에 볼 개념", detail.value.next_concepts),
  ].filter((group) => group.items.length > 0);
});

async function load(): Promise<void> {
  const current = ++seq;
  detail.value = null;
  error.value = null;
  expanded.value = false;
  openGroups.value = new Set();
  try {
    const data = await getConceptDetail(props.slug);
    if (current === seq) detail.value = data;
  } catch (err) {
    if (current === seq) error.value = normalizeApiError(err);
  }
}

watch(
  () => props.slug,
  () => {
    void load();
    sheetRef.value?.scrollTo?.({ top: 0 });
    sheetRef.value?.focus({ preventScroll: true });
  },
);

onMounted(() => {
  void load();
  sheetRef.value?.focus({ preventScroll: true });
});

onBeforeUnmount(() => {
  seq += 1;
});
</script>

<template>
  <section
    ref="sheetRef"
    class="sheet"
    :aria-label="`${name} 설명`"
    tabindex="-1"
    data-testid="t4-sheet"
    @keydown.esc.prevent="emit('close')"
  >
    <header class="sheet__head">
      <div>
        <span class="sheet__line" :style="{ '--line': line.color }">{{ line.label }}</span>
        <h3 class="sheet__title">{{ name }}</h3>
      </div>
      <button
        type="button"
        class="sheet__close"
        aria-label="설명 닫기"
        data-testid="t4-sheet-close"
        @click="emit('close')"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7 7 17" /></svg>
      </button>
    </header>

    <ErrorState
      v-if="error"
      :error="error"
      title="개념을 불러오지 못했어요"
      data-testid="t4-sheet-error"
      @retry="load"
    />
    <LoadingState v-else-if="!detail" label="개념을 불러오는 중…" />
    <template v-else>
      <div v-if="summary">
        <p class="sheet__summary" :class="{ 'sheet__summary--folded': !expanded }">{{ summary }}</p>
        <button
          v-if="summary.length > SUMMARY_FOLD"
          type="button"
          class="sheet__more"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          {{ expanded ? "접기" : "더 보기" }}
        </button>
      </div>

      <div>
        <h4 class="ios-heading px-0">해 볼 실험</h4>
        <ul v-if="detail.experiments.length > 0" class="ios-group sheet__group">
          <li v-for="experiment in detail.experiments" :key="experiment.slug">
            <RouterLink
              :to="`/experiments/${experiment.slug}`"
              class="ios-row"
              :data-testid="`t4-experiment-${experiment.slug}`"
            >
              {{ experiment.title }}
            </RouterLink>
          </li>
        </ul>
        <p v-else class="small text-ink-muted mb-0">이 개념을 다루는 실험은 아직 없어요.</p>
      </div>

      <div v-for="group in groups" :key="group.key">
        <h4 class="ios-heading px-0">{{ group.label }}</h4>
        <ul class="sheet__chips">
          <li v-for="item in group.items" :key="item.slug">
            <button
              type="button"
              class="sheet__chip"
              :data-testid="`t4-go-${item.slug}`"
              @click="emit('select', item.slug)"
            >
              <span class="sheet__dot" :style="{ background: lineColorOf(item) }" />
              {{ item.name }}
            </button>
          </li>
          <li v-if="group.hidden > 0">
            <button
              type="button"
              class="sheet__chip sheet__chip--more"
              @click="openGroups = new Set([...openGroups, group.key])"
            >
              {{ group.hidden }}개 더 보기
            </button>
          </li>
        </ul>
      </div>

      <p v-if="detail.sources.length > 0" class="sheet__source">
        출처:
        <template v-for="(source, index) in detail.sources" :key="source.source_url">
          <template v-if="index > 0">, </template>
          <a :href="source.source_url" target="_blank" rel="noopener noreferrer"
            >위키백과{{ source.language === "en" ? "(영문)" : "" }}</a
          >
          ({{ source.license }})
        </template>
      </p>
    </template>
  </section>
</template>

<style scoped>
.sheet {
  position: absolute;
  right: 0;
  bottom: 0;
  left: 0;
  z-index: 2;
  display: flex;
  flex-direction: column;
  gap: 1rem;
  max-height: 58%;
  padding: 1.1rem 1rem calc(2.25rem + env(safe-area-inset-bottom));
  overflow-y: auto;
  background-color: var(--ios-card);
  border-radius: 1.5rem 1.5rem 0 0;
  outline: none;
  box-shadow: 0 -10px 30px color-mix(in srgb, black 22%, transparent);
  scrollbar-width: thin;
}

.sheet__head {
  display: flex;
  gap: 0.75rem;
  align-items: flex-start;
  justify-content: space-between;
}

.sheet__line {
  display: inline-block;
  padding: 0.1rem 0.6rem;
  color: var(--color-on-accent);
  font-size: 0.75rem;
  font-weight: 700;
  background-color: var(--line);
  border-radius: 999px;
}

.sheet__title {
  margin: 0.35rem 0 0;
  font-size: 1.375rem;
  font-weight: 800;
  word-break: keep-all;
}

.sheet__close {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: var(--touch-min);
  height: var(--touch-min);
  color: var(--ios-label-2);
  background-color: var(--ios-fill);
  border: 0;
  border-radius: 50%;
}

.sheet__close svg {
  width: 1.4rem;
  fill: none;
  stroke: currentcolor;
  stroke-width: 2.4;
  stroke-linecap: round;
}

.sheet__summary {
  margin: 0;
  line-height: 1.55;
  white-space: pre-line;
}

.sheet__summary--folded {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
}

.sheet__more {
  min-height: var(--touch-min);
  padding: 0;
  color: var(--ios-tint);
  font-weight: 600;
  background: none;
  border: 0;
}

.sheet__group {
  background-color: var(--ios-bg);
}

.sheet__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.sheet__chip {
  display: inline-flex;
  gap: 0.45rem;
  align-items: center;
  min-height: var(--touch-min);
  padding: 0 0.9rem;
  color: var(--ios-label);
  font-size: 0.9375rem;
  text-align: left;
  background-color: var(--ios-fill);
  border: 0;
  border-radius: 999px;
}

.sheet__chip--more {
  color: var(--ios-tint);
  font-weight: 600;
}

.sheet__dot {
  flex-shrink: 0;
  width: 0.6rem;
  height: 0.6rem;
  border-radius: 50%;
}

.sheet__source {
  margin: 0;
  color: var(--ios-label-2);
  font-size: 0.75rem;
}

.sheet__source a {
  color: var(--ios-tint);
}
</style>
