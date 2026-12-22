<script setup lang="ts">
import createDOMPurify from "dompurify";
import { computed } from "vue";

import { renderMarkdownRaw } from "@/components/markdown/renderMarkdownRaw";

/**
 * 조교 답 마크다운 렌더링. `MarkdownView`와 같은 정화에 더해 `img`를 금지한다.
 * LLM 출력은 질문으로 일부 조종할 수 있고 의미 캐시로 다른 사용자에게 다시 나갈 수 있어,
 * `![](http://외부)` 같은 외부 이미지 요청을 만들지 않는다.
 */
const props = defineProps<{ source: string }>();

let purify: ReturnType<typeof createDOMPurify> | null = null;

function getPurify(): ReturnType<typeof createDOMPurify> {
  if (!purify) purify = typeof window !== "undefined" ? createDOMPurify(window) : createDOMPurify;
  return purify;
}

const sanitizedHtml = computed(() =>
  getPurify().sanitize(renderMarkdownRaw(props.source || ""), {
    ADD_ATTR: ["target", "rel"],
    FORBID_TAGS: ["img"],
  }),
);
</script>

<template>
  <!-- eslint-disable vue/no-v-html -- DOMPurify.sanitize 결과만 바인딩한다 -->
  <div class="ta-markdown" data-testid="markdown-view" v-html="sanitizedHtml" />
  <!-- eslint-enable vue/no-v-html -->
</template>

<style scoped>
.ta-markdown {
  color: var(--color-ink);
  line-height: 1.75;
  word-break: keep-all;
}

.ta-markdown :deep(h1),
.ta-markdown :deep(h2),
.ta-markdown :deep(h3),
.ta-markdown :deep(h4) {
  color: var(--color-ink-strong);
  margin-top: 1.25rem;
  margin-bottom: 0.5rem;
}

.ta-markdown :deep(h1:first-child),
.ta-markdown :deep(h2:first-child),
.ta-markdown :deep(h3:first-child) {
  margin-top: 0;
}

.ta-markdown :deep(p:last-child) {
  margin-bottom: 0;
}

/* 건물 색(--exp-accent)은 보라 등에서 카드 배경 대비가 4.5:1에 못 미쳐 밝은 글자 + 밑줄로 둔다. */
.ta-markdown :deep(a) {
  color: var(--color-ink-strong);
  text-decoration: underline;
}

.ta-markdown :deep(code) {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: 4px;
  padding: 0.1rem 0.35rem;
  font-size: 0.9em;
}

.ta-markdown :deep(pre) {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
  padding: 0.85rem 1rem;
  overflow-x: auto;
}

.ta-markdown :deep(pre code) {
  background-color: transparent;
  border: 0;
  padding: 0;
}

.ta-markdown :deep(ul),
.ta-markdown :deep(ol) {
  padding-left: 1.4rem;
}

.ta-markdown :deep(blockquote) {
  border-left: 3px solid var(--exp-accent, var(--color-building-os));
  padding-left: 1rem;
  color: var(--color-ink-muted);
}
</style>
