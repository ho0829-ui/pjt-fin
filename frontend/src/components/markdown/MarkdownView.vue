<script setup lang="ts">
import { computed } from "vue";
import DOMPurify from "dompurify";
import MarkdownIt from "markdown-it";

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: false,
});

const defaultLinkOpen =
  md.renderer.rules.link_open ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options));

function isExternalHref(href: string): boolean {
  return /^https?:\/\//i.test(href) || href.startsWith("//");
}

md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  const token = tokens[idx];
  const href = String(token?.attrGet("href") ?? "");
  if (token && isExternalHref(href)) {
    token.attrSet("target", "_blank");
    token.attrSet("rel", "noopener noreferrer");
  }
  return defaultLinkOpen(tokens, idx, options, env, self);
};

let hookRegistered = false;
function ensurePurifyHook(): void {
  if (hookRegistered || typeof DOMPurify.addHook !== "function") return;
  DOMPurify.addHook("afterSanitizeAttributes", (node) => {
    if (node.tagName === "A") {
      const href = node.getAttribute("href") ?? "";
      if (node.getAttribute("target") === "_blank" || isExternalHref(href)) {
        node.setAttribute("target", "_blank");
        node.setAttribute("rel", "noopener noreferrer");
      }
    }
  });
  hookRegistered = true;
}

const props = defineProps<{
  source: string;
}>();

const sanitizedHtml = computed(() => {
  ensurePurifyHook();
  const rendered = md.render(props.source || "");
  return DOMPurify.sanitize(rendered, {
    ADD_ATTR: ["target", "rel"],
  });
});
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

.markdown-view :deep(h1:first-child),
.markdown-view :deep(h2:first-child),
.markdown-view :deep(h3:first-child) {
  margin-top: 0;
}

.markdown-view :deep(a) {
  color: var(--exp-accent, var(--color-building-os));
  text-decoration: underline;
}

.markdown-view :deep(code) {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: 4px;
  padding: 0.1rem 0.35rem;
  font-size: 0.9em;
}

.markdown-view :deep(pre) {
  background-color: var(--color-device);
  border: 1px solid var(--color-line);
  border-radius: var(--panel-radius-sm);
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
