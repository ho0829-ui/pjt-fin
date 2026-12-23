<script setup lang="ts">
import { computed, ref } from "vue";
import { RouterLink, useRoute } from "vue-router";

import { isExperimentSlug } from "@/components/assistant/slug";
import TaChat from "@/components/assistant/TaChat.vue";

/**
 * T2 조교 채팅 (`/campus/terminal/ta`, F1311) — 연구원 단말기 안의 전체 채팅.
 * - `?experiment=<slug>`: 그 실험 맥락으로 질문한다(없으면 일반 질문).
 * - `?conversation=<id>`: `GET /ta/conversations/{id}`로 기록을 불러와 이어서 묻는다.
 */
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const route = useRoute();

function firstQuery(value: unknown): string | null {
  const raw = Array.isArray(value) ? value[0] : value;
  return typeof raw === "string" ? raw : null;
}

const experimentSlug = computed(() => {
  const raw = firstQuery(route.query.experiment);
  return isExperimentSlug(raw) ? raw : null;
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
    <header class="t2-contact">
      <span class="t2-avatar" aria-hidden="true">
        <svg viewBox="0 0 24 24">
          <path
            d="M12 3v3M7.500 6h9A3.500 3.500 0 0 1 20 9.500v5a3.500 3.500 0 0 1-3.500 3.500h-9A3.500 3.500 0 0 1 4 14.500v-5A3.500 3.500 0 0 1 7.500 6ZM9 10.500v2M15 10.500v2M8 21h8"
          />
        </svg>
      </span>
      <h1 class="t2-contact__name">조교 채팅</h1>
      <p class="t2-contact__note" data-testid="t2-context">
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

/* 메시지 앱처럼 상대 얼굴과 이름을 위 가운데에 둔다. */
.t2-contact {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
}

.t2-avatar {
  display: grid;
  place-items: center;
  width: 3.1rem;
  height: 3.1rem;
  color: var(--color-on-accent);
  background: linear-gradient(
    color-mix(in srgb, var(--color-building-control-room) 55%, white),
    var(--color-building-control-room)
  );
  border-radius: 50%;
}

.t2-avatar svg {
  width: 62%;
  fill: none;
  stroke: currentcolor;
  stroke-width: 1.8;
  stroke-linecap: round;
}

.t2-contact__name {
  margin: 0.3rem 0 0;
  font-size: 0.8125rem;
  font-weight: 600;
}

.t2-contact__note {
  margin: 0.15rem 0 0;
  color: var(--color-ink-muted);
  font-size: 0.75rem;
  line-height: 1.4;
  word-break: keep-all;
}

.t2-chat {
  flex: 1 1 auto;
  min-height: 0;
}

.t2-context-link {
  color: var(--ios-tint);
}
</style>
