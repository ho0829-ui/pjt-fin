<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, type RouteLocationRaw } from "vue-router";

import { buildingColorVar } from "@/styles/tokens";
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";
import { buildingAccentSlug } from "@/views/S12-lab/labHelpers";

/** 문서 한 줄. 목록과 검색 결과가 같이 쓴다. */
const props = defineProps<{
  slug: string;
  title: string;
  buildingSlug: string | null;
  /** 검색 결과의 절 제목. 있으면 문서를 열 때 그 절로 간다. */
  heading?: string | null;
  snippet?: string;
}>();

const tileStyle = computed(() => {
  const accent = buildingAccentSlug(props.buildingSlug);
  return accent ? { "--tile": buildingColorVar(accent) } : undefined;
});
/** 제목 앞 글은 절 제목이 문서 제목과 같다. 그때는 따로 보여 주지 않는다. */
const section = computed(() =>
  props.heading && props.heading !== props.title ? props.heading : null,
);
const target = computed<RouteLocationRaw>(() => ({
  path: `/library/docs/${encodeURIComponent(props.slug)}`,
  hash: section.value ? `#${section.value}` : "",
}));
</script>

<template>
  <div class="feed__row" :class="{ 'align-items-start': snippet }">
    <span class="tile" :style="tileStyle"><ExperimentPicture :slug="slug" /></span>
    <div class="feed__text">
      <component :is="snippet ? 'h2' : 'h3'" class="feed__title">
        <RouterLink
          :to="target"
          class="stretched-link text-reset text-decoration-none"
          data-testid="s21-doc-link"
        >
          {{ title }}
        </RouterLink>
      </component>
      <p v-if="section" class="small fw-bold text-ink mb-0" data-testid="s21-heading">
        {{ section }}
      </p>
      <p v-if="snippet" class="snippet text-ink mb-0" data-testid="s21-snippet">{{ snippet }}</p>
      <div v-if="$slots.default" class="feed__meta"><slot /></div>
    </div>
    <span v-if="!snippet" class="feed__chevron" aria-hidden="true" />
  </div>
</template>

<style scoped>
.snippet {
  font-size: 0.9375rem;
  overflow-wrap: anywhere;
}
</style>
