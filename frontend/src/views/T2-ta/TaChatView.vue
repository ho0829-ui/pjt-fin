<script setup lang="ts">
import { computed, ref } from "vue";
import { RouterLink, useRoute } from "vue-router";

import TaChat from "@/components/assistant/TaChat.vue";

/**
 * T2 조교 채팅 (`/campus/terminal/ta`, F1311) — 연구원 단말기 안의 전체 채팅.
 * - `?experiment=<slug>`: 그 실험 맥락으로 질문한다(없으면 일반 질문).
 * - `?conversation=<id>`: `GET /ta/conversations/{id}`로 기록을 불러와 이어서 묻는다.
 */
const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const route = useRoute();

function firstQuery(value: unknown): string | null {
  const raw = Array.isArray(value) ? value[0] : value;
  return typeof raw === "string" ? raw : null;
}

const experimentSlug = computed(() => {
  const raw = firstQuery(route.query.experiment);
  return raw && raw.length <= 160 && SLUG_RE.test(raw) ? raw : null;
});

const conversationId = computed(() => {
  const raw = firstQuery(route.query.conversation);
  return raw && UUID_RE.test(raw) ? raw.toLowerCase() : null;
});

/** 쿼리가 바뀌면 채팅을 새로 만든다(같은 화면 안 이동). */
const chatKey = computed(() => `${experimentSlug.value ?? ""}|${conversationId.value ?? ""}`);

const activeSlug = ref<string | null>(experimentSlug.value);
</script>

<template>
  <section class="t2-view d-flex flex-column gap-2" data-testid="view-t2">
    <header class="d-flex flex-column gap-1">
      <h1 class="h6 text-ink-strong mb-0">조교 채팅</h1>
      <p class="small text-ink-muted mb-0" data-testid="t2-context">
        <template v-if="activeSlug">
          실험
          <RouterLink :to="`/experiments/${activeSlug}`" class="font-mono t2-context-link">
            {{ activeSlug }}
          </RouterLink>
          맥락으로 질문해요.
        </template>
        <span v-else>
          일반 CS 질문을 받아요. 실험 화면의 조교 패널에서는 실험 맥락으로 물을 수 있어요.
        </span>
      </p>
    </header>

    <TaChat
      :key="chatKey"
      class="t2-chat"
      :experiment-slug="experimentSlug"
      :conversation-id="conversationId"
      variant="page"
      @context="activeSlug = $event"
    />
  </section>
</template>

<style scoped>
.t2-view {
  min-height: 100%;
  height: 100%;
}

.t2-chat {
  flex: 1 1 auto;
  min-height: 0;
}

.t2-context-link {
  color: var(--color-ink-strong);
}
</style>
