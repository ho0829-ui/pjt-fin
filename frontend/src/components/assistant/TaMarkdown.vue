<script setup lang="ts">
import createDOMPurify from "dompurify";
import { computed } from "vue";

import { renderMarkdownRaw } from "@/components/markdown/renderMarkdownRaw";

import { settleStreamingMarkdown } from "./streamingMarkdown";

/**
 * 조교 답 마크다운 렌더링. `MarkdownView`와 같은 정화에 더해 `img`를 금지한다.
 * LLM 출력은 질문으로 일부 조종할 수 있고 의미 캐시로 다른 사용자에게 다시 나갈 수 있어,
 * `![](http://외부)` 같은 외부 이미지 요청을 만들지 않는다.
 */
const props = withDefaults(
  defineProps<{
    source: string;
    /** 답이 들어오는 중이면 덜 온 표기를 정리해 그리고, 마지막 글자 옆에 커서를 둔다. */
    streaming?: boolean;
  }>(),
  { streaming: false },
);

const SANITIZE_OPTIONS = { ADD_ATTR: ["target", "rel"], FORBID_TAGS: ["img"] };
/** 커서를 안에 넣지 않고 바로 뒤에 두는 인라인 요소 */
const INLINE_TAGS = new Set(["A", "CODE", "EM", "S", "STRONG"]);

let purify: ReturnType<typeof createDOMPurify> | null = null;

function getPurify(): ReturnType<typeof createDOMPurify> {
  if (!purify) purify = typeof window !== "undefined" ? createDOMPurify(window) : createDOMPurify;
  return purify;
}

/** 정화가 끝난 DOM에서 마지막 글자 바로 뒤에 커서를 넣는다. */
function appendCaret(root: Element): void {
  const doc = root.ownerDocument;
  const caret = doc.createElement("span");
  caret.className = "ta-caret";
  caret.setAttribute("aria-hidden", "true");

  const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let last: Node | null = null;
  while (walker.nextNode()) {
    if (walker.currentNode.textContent?.trim()) last = walker.currentNode;
  }
  if (!last) {
    root.append(caret);
    return;
  }
  // 코드 블록은 끝 줄바꿈 뒤에 두면 커서가 빈 줄로 내려간다.
  const inPre = last.parentElement?.closest("pre");
  if (inPre) last.textContent = (last.textContent ?? "").replace(/\n$/, "");
  while (!inPre && last.parentElement && INLINE_TAGS.has(last.parentElement.tagName)) {
    last = last.parentElement;
  }
  last.parentNode?.insertBefore(caret, last.nextSibling);
}

const sanitizedHtml = computed(() => {
  if (!props.streaming) {
    return getPurify().sanitize(renderMarkdownRaw(props.source || ""), SANITIZE_OPTIONS);
  }
  const root = getPurify().sanitize(renderMarkdownRaw(settleStreamingMarkdown(props.source)), {
    ...SANITIZE_OPTIONS,
    RETURN_DOM: true,
  });
  if (!root) return "";
  appendCaret(root);
  return root.innerHTML;
});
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
.ta-markdown :deep(h4),
.ta-markdown :deep(h5),
.ta-markdown :deep(h6) {
  color: var(--color-ink-strong);
  font-size: 1.05em;
  font-weight: 700;
  line-height: 1.5;
  margin-top: 1.25rem;
  margin-bottom: 0.5rem;
}

/* 답변 글은 말풍선 안의 짧은 글이라 제목도 본문보다 조금만 크게 한다(Bootstrap 기본값은 최대 2.5rem). */
.ta-markdown :deep(h1) {
  font-size: 1.2em;
}

.ta-markdown :deep(h2) {
  font-size: 1.125em;
}

.ta-markdown :deep(h1:first-child),
.ta-markdown :deep(h2:first-child),
.ta-markdown :deep(h3:first-child),
.ta-markdown :deep(h4:first-child) {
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
  color: var(--color-ink-strong);
  background-color: var(--fill);
  border-radius: 0.375rem;
  padding: 0.1rem 0.35rem;
  font-size: 0.9em;
}

.ta-markdown :deep(pre) {
  background-color: var(--fill);
  border-radius: 1rem;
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

/* 너비만큼 음수 여백을 둬 자리를 차지하지 않는다. 커서 때문에 줄이 바뀌거나, 답이 끝날 때 높이가 튀지 않는다. */
.ta-markdown :deep(.ta-caret) {
  display: inline-block;
  width: 0.45em;
  height: 1em;
  margin-left: 2px;
  margin-right: calc(-0.45em - 2px);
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
  .ta-markdown :deep(.ta-caret) {
    animation: none;
  }
}
</style>
