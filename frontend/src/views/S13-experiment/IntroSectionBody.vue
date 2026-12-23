<script setup lang="ts">
import { computed, nextTick, ref } from "vue";

import MarkdownView from "@/components/markdown/MarkdownView.vue";

import { emphasizeTerms, layoutSection, type IntroSection } from "./introSections";

/**
 * 설명 한 장. 첫 문장을 크게 보여 주고 나머지는 한 문장씩 나눈다.
 * 본문 파일은 조교 검색에도 쓰는 문단이라 그대로 두고, 보여 줄 때만 나눈다.
 */
const props = defineProps<{
  section: IntroSection;
  conceptNames: string[];
  /** 넓은 화면이라 접지 않고 두 줄로 펼친다 */
  wide?: boolean;
}>();

/** 처음에 펼쳐 두는 문장 수. 글로 화면을 채우지 않게 하고, 따라 할 순서는 모두 보여 준다. */
const VISIBLE_POINTS = 2;

const layout = computed(() => layoutSection(props.section));
const texts = computed(() =>
  layout.value.kind === "points"
    ? emphasizeTerms([layout.value.lead, ...layout.value.points], props.conceptNames)
    : [],
);
const points = computed(() => texts.value.slice(1));
const ordered = computed(() => layout.value.kind === "points" && layout.value.ordered);

const expanded = ref(false);
const visiblePoints = computed(() =>
  ordered.value || expanded.value || props.wide
    ? points.value
    : points.value.slice(0, VISIBLE_POINTS),
);
const hiddenCount = computed(() => points.value.length - visiblePoints.value.length);

const root = ref<HTMLElement | null>(null);
const focused = ref<number | null>(null);

defineExpose({
  /** 개념 이름표를 눌렀을 때 그 개념을 설명하는 문장을 펼쳐 보여 준다. */
  async focusItem(item: number): Promise<void> {
    if (item > visiblePoints.value.length) expanded.value = true;
    // 같은 문장을 다시 골라도 강조가 처음부터 보이게 한다.
    focused.value = null;
    await nextTick();
    focused.value = item;
    await nextTick();
    const target = root.value?.querySelector<HTMLElement>(`[data-item="${item}"]`);
    if (target instanceof HTMLDetailsElement) target.open = true;
    target?.scrollIntoView?.({ block: "center" });
    target?.focus({ preventScroll: true });
  },
});
</script>

<template>
  <div ref="root" class="intro-body" :class="{ 'intro-body--wide': wide }">
    <template v-if="layout.kind === 'myths'">
      <p class="small text-ink-muted">카드를 눌러 사실을 확인해 보세요.</p>
      <details
        v-for="(myth, index) in layout.myths"
        :key="myth.claim"
        class="intro-myth"
        :class="{ 'is-focused': focused === index }"
        :data-item="index"
        tabindex="-1"
        data-testid="intro-myth"
      >
        <summary class="intro-myth__claim">
          <span class="intro-myth__tag">오해</span>
          <MarkdownView :source="myth.claim" />
        </summary>
        <div class="intro-myth__fact">
          <span class="intro-myth__tag intro-myth__tag--fact">사실</span>
          <MarkdownView :source="myth.fact" />
        </div>
        <MarkdownView v-if="myth.detail" class="intro-myth__detail" :source="myth.detail" />
      </details>
    </template>

    <template v-else-if="layout.kind === 'points'">
      <div
        class="intro-lead"
        :class="{ 'is-focused': focused === 0 }"
        data-item="0"
        tabindex="-1"
        data-testid="intro-lead"
      >
        <MarkdownView :source="texts[0] ?? ''" />
      </div>
      <component
        :is="ordered ? 'ol' : 'ul'"
        v-if="points.length > 0"
        class="intro-points list-unstyled mb-0"
        :class="{ 'intro-points--ordered': ordered }"
      >
        <li
          v-for="(text, index) in visiblePoints"
          :key="index"
          class="intro-point"
          :class="{ 'is-focused': focused === index + 1 }"
          :data-item="index + 1"
          tabindex="-1"
          data-testid="intro-point"
        >
          <span class="intro-point__mark" aria-hidden="true">{{ ordered ? index + 1 : "" }}</span>
          <MarkdownView :source="text" />
        </li>
      </component>
      <button
        v-if="hiddenCount > 0"
        type="button"
        class="btn btn-outline-light align-self-start"
        data-testid="intro-more"
        @click="expanded = true"
      >
        {{ hiddenCount }}개 더 보기
      </button>
    </template>

    <MarkdownView v-else :source="layout.source" />
  </div>
</template>

<style scoped>
.intro-body {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.intro-body :deep(p) {
  margin: 0;
}

.intro-body :deep(.markdown-view) {
  line-height: 1.65;
}

.intro-body :deep(strong) {
  color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) var(--accent-text-mix),
    var(--color-ink-strong)
  );
  font-weight: 700;
}

.intro-lead {
  padding-left: 1rem;
  border-left: 4px solid var(--exp-accent, var(--color-building-os));
}

.intro-lead :deep(.markdown-view) {
  color: var(--color-ink-strong);
  font-size: 1.1875rem;
  font-weight: 600;
  line-height: 1.6;
}

.intro-points {
  display: flex;
  flex-direction: column;
  gap: 0.625rem;
}

.intro-body--wide {
  gap: 1.5rem;
  font-size: 1.125rem;
}

.intro-body--wide .intro-lead :deep(.markdown-view) {
  font-size: 1.5rem;
}

.intro-body--wide .intro-points {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1rem;
}

.intro-body--wide .intro-point {
  padding: 1.25rem;
}

.intro-point,
.intro-myth {
  background-color: var(--fill);
  border-radius: 1rem;
}

.intro-point {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.75rem;
  padding: 0.875rem 1rem;
}

.intro-point__mark {
  width: 0.5rem;
  height: 0.5rem;
  margin-top: 0.6em;
  background-color: var(--exp-accent, var(--color-building-os));
  border-radius: 50%;
}

.intro-points--ordered .intro-point__mark {
  display: grid;
  place-items: center;
  width: 1.75rem;
  height: 1.75rem;
  margin-top: 0;
  color: var(--color-on-accent);
  font-size: 0.875rem;
  font-weight: 700;
}

.intro-myth__fact,
.intro-myth__detail {
  padding: 0 1rem;
}

.intro-myth > :last-child:not(summary) {
  padding-bottom: 1rem;
}

.intro-myth__claim,
.intro-myth__fact {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 0.625rem;
  align-items: start;
}

.intro-myth__claim {
  grid-template-columns: auto minmax(0, 1fr) auto;
  padding: 1rem;
  color: var(--color-ink-strong);
  font-weight: 600;
  list-style: none;
  cursor: pointer;
  border-radius: inherit;
}

.intro-myth__claim::-webkit-details-marker {
  display: none;
}

.intro-myth__claim::after {
  width: 0.6rem;
  height: 0.6rem;
  margin: 0.35rem 0.25rem 0 0.25rem;
  border: solid var(--color-ink-muted);
  border-width: 0 2px 2px 0;
  transform: rotate(45deg);
  content: "";
}

.intro-myth[open] > .intro-myth__claim::after {
  margin-top: 0.6rem;
  transform: rotate(-135deg);
}

.intro-myth__claim :deep(.markdown-view),
.intro-myth__fact :deep(.markdown-view) {
  color: var(--color-ink-strong);
  font-weight: 600;
}

.intro-myth__tag {
  padding: 0.125rem 0.5rem;
  color: var(--color-ink-strong);
  font-size: 0.8125rem;
  font-weight: 700;
  line-height: 1.5;
  background-color: color-mix(in srgb, var(--color-building-lounge) 30%, var(--color-card));
  border-radius: 0.5rem;
}

.intro-myth__tag--fact {
  color: var(--color-on-accent);
  background-color: var(--exp-accent, var(--color-building-os));
}

.intro-myth__detail {
  margin-top: 0.625rem;
  font-size: 0.9375rem;
}

.is-focused {
  outline: 2px solid var(--exp-accent, var(--color-building-os));
  outline-offset: 2px;
}

.intro-lead.is-focused {
  outline: 0;
  background-color: color-mix(in srgb, var(--exp-accent) 14%, transparent);
}
</style>
