<script setup lang="ts">
import { RouterLink, type RouteLocationRaw } from "vue-router";

import HomeButton from "@/components/HomeButton.vue";

/** 상단 줄 바로 아래의 화면 제목 줄. 캠퍼스 지도의 안내 줄과 같은 모양이다. */
withDefaults(
  defineProps<{
    title: string;
    /** 제목 위의 작은 설명 */
    eyebrow?: string;
    /** 본문에 따로 h1이 있는 화면은 "p"로 둔다. */
    titleAs?: "h1" | "p";
    titleTestid?: string;
    /** 건물 색(CSS 값) */
    accent?: string;
    backTo?: RouteLocationRaw;
    backLabel?: string;
    backTestid?: string;
    /** 있으면 홈으로 가기 전에 이 문장으로 묻는다. */
    homeMessage?: string;
    /** 오른쪽 내용이 길어(실험 단계) 좁은 화면에서 제목 아래 한 줄을 다 쓴다. */
    wideActions?: boolean;
  }>(),
  {
    eyebrow: undefined,
    titleAs: "h1",
    titleTestid: undefined,
    accent: undefined,
    backTo: undefined,
    backLabel: undefined,
    backTestid: undefined,
    homeMessage: undefined,
  },
);
</script>

<template>
  <header
    class="page-bar px-3 px-md-4 py-2"
    :class="{ 'page-bar--wide': wideActions }"
    :style="accent ? { '--bar-accent': accent } : undefined"
  >
    <div class="page-bar__nav">
      <HomeButton :message="homeMessage" :accent="accent" />
      <RouterLink
        v-if="backTo"
        :to="backTo"
        class="btn btn-outline-light btn-sm"
        :data-testid="backTestid"
      >
        ← {{ backLabel }}
      </RouterLink>
    </div>
    <div class="page-bar__heading">
      <span class="page-bar__dot" aria-hidden="true" />
      <div>
        <p v-if="eyebrow" class="small text-ink-muted mb-0">{{ eyebrow }}</p>
        <component :is="titleAs" class="page-bar__title mb-0" :data-testid="titleTestid">{{
          title
        }}</component>
      </div>
    </div>
    <div v-if="$slots.default" class="page-bar__actions">
      <slot />
    </div>
  </header>
</template>

<style scoped>
.page-bar {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  gap: 0.5rem 1rem;
  align-items: center;
  min-height: 4rem;
  background-color: var(--color-card);
  border-bottom: 1px solid var(--color-line);
}

.page-bar__nav,
.page-bar__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
}

.page-bar__actions {
  margin-left: auto;
}

.page-bar__heading {
  display: flex;
  gap: 0.625rem;
  align-items: center;
  min-width: 0;
}

.page-bar__dot {
  flex-shrink: 0;
  width: 0.6rem;
  height: 0.6rem;
  background-color: var(--bar-accent, var(--color-ink-muted));
  border-radius: 50%;
}

.page-bar__title {
  color: var(--color-ink-strong);
  font-family: var(--font-body);
  font-size: 1.0625rem;
  font-weight: 700;
  line-height: 1.5;
  word-break: keep-all;
}

/* 긴 화면을 내려도 홈·단계 버튼이 보이게 한다. 좁은 화면은 줄이 늘어나므로 고정하지 않는다. */
@media (min-width: 768px) {
  .page-bar {
    position: sticky;
    top: 0;
    z-index: 15;
  }
}

@media (max-width: 767.98px) {
  .page-bar__heading {
    order: 1;
    width: 100%;
  }

  .page-bar--wide .page-bar__actions {
    order: 2;
    width: 100%;
    margin-left: 0;
  }
}
</style>
