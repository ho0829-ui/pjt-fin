<script setup lang="ts">
// 사용자 글에 재사용하면 외부 이미지 차단을 검토한다.
import { computed } from "vue";

import { renderSafeMarkdown } from "./renderMarkdown";

const props = defineProps<{
  source: string;
}>();

const sanitizedHtml = computed(() => renderSafeMarkdown(props.source || ""));
</script>

<template>
  <!-- eslint-disable vue/no-v-html -- DOMPurify.sanitize 결과만 바인딩한다 -->
  <div class="markdown-view" data-testid="markdown-view" v-html="sanitizedHtml" />
  <!-- eslint-enable vue/no-v-html -->
</template>

<style scoped>
.markdown-view {
  color: var(--color-ink);
  line-height: 1.75;
  word-break: keep-all;
}

.markdown-view :deep(h1),
.markdown-view :deep(h2),
.markdown-view :deep(h3),
.markdown-view :deep(h4) {
  color: var(--color-ink-strong);
  margin-top: 1.25rem;
  margin-bottom: 0.5rem;
}

.markdown-view :deep(h1),
.markdown-view :deep(h2) {
  font-size: 1.25rem;
  font-weight: 700;
}

.markdown-view :deep(h3),
.markdown-view :deep(h4) {
  font-size: 1.0625rem;
  font-weight: 700;
}

.markdown-view :deep(h1:first-child),
.markdown-view :deep(h2:first-child),
.markdown-view :deep(h3:first-child) {
  margin-top: 0;
}

.markdown-view :deep(a) {
  color: color-mix(
    in srgb,
    var(--exp-accent, var(--color-building-os)) var(--accent-text-mix),
    var(--color-ink-strong)
  );
  text-decoration: underline;
}

.markdown-view :deep(code) {
  color: var(--color-ink-strong);
  background-color: var(--fill);
  border-radius: 0.375rem;
  padding: 0.1rem 0.35rem;
  font-size: 0.9em;
}

.markdown-view :deep(pre) {
  background-color: var(--fill);
  border-radius: 1rem;
  padding: 0.85rem 1rem;
  overflow-x: auto;
}

.markdown-view :deep(pre code) {
  background-color: transparent;
  border: 0;
  padding: 0;
}

.markdown-view :deep(ul),
.markdown-view :deep(ol) {
  padding-left: 1.4rem;
}

.markdown-view :deep(blockquote) {
  border-left: 3px solid var(--exp-accent, var(--color-building-os));
  padding-left: 1rem;
  color: var(--color-ink-muted);
}
</style>
