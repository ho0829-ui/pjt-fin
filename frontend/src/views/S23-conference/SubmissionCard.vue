<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { SubmissionGalleryItem } from "@/api/conference";
import { buildingColorVar } from "@/styles/tokens";

import { abstractExcerpt, typeMeta } from "./galleryQuery";

const props = defineProps<{
  item: SubmissionGalleryItem;
  likePending: boolean;
}>();

const emit = defineEmits<{
  toggleLike: [item: SubmissionGalleryItem];
}>();

const meta = computed(() => typeMeta(props.item.type_key));
const badgeStyle = computed(() => ({
  "--badge-color": meta.value ? buildingColorVar(meta.value.building) : "var(--color-ink-muted)",
}));
const detailPath = computed(() => `/conference/${props.item.id}`);
const authorPath = computed(() =>
  props.item.author ? `/researchers/${encodeURIComponent(props.item.author.nickname)}` : null,
);
const likeLabel = computed(() =>
  props.item.liked_by_me
    ? `좋아요 취소 (${props.item.like_count})`
    : `좋아요 (${props.item.like_count})`,
);
</script>

<template>
  <article
    class="submission-card card h-100 position-relative"
    :data-testid="`s23-card-${item.id}`"
  >
    <div class="card-body d-flex flex-column gap-2">
      <span class="type-badge align-self-start small fw-semibold" :style="badgeStyle">
        {{ meta?.label ?? item.type_key }}
      </span>
      <h2 class="h6 mb-0">
        <RouterLink
          :to="detailPath"
          class="stretched-link text-ink-strong text-decoration-none"
          :data-testid="`s23-card-link-${item.id}`"
        >
          {{ item.title }}
        </RouterLink>
      </h2>
      <p class="small text-ink-muted mb-0 flex-grow-1">{{ abstractExcerpt(item.abstract) }}</p>
      <div class="d-flex align-items-center justify-content-between gap-2 above-link">
        <RouterLink
          v-if="authorPath && item.author"
          :to="authorPath"
          class="small text-ink text-decoration-none author-link"
          :data-testid="`s23-author-${item.id}`"
        >
          {{ item.author.nickname }}
        </RouterLink>
        <span v-else class="small text-ink-subtle">탈퇴한 연구원</span>
        <button
          type="button"
          class="btn btn-sm touch-btn like-btn"
          :class="item.liked_by_me ? 'is-liked' : ''"
          :aria-pressed="item.liked_by_me"
          :aria-label="likeLabel"
          :aria-busy="likePending"
          :data-testid="`s23-like-${item.id}`"
          @click="emit('toggleLike', item)"
        >
          <span aria-hidden="true">{{ item.liked_by_me ? "♥" : "♡" }}</span>
          <span class="ms-1">{{ item.like_count }}</span>
        </button>
      </div>
    </div>
  </article>
</template>

<style scoped>
.submission-card {
  transition: border-color 0.15s ease;
}

.submission-card:hover,
.submission-card:focus-within {
  border-color: var(--color-building-conference);
}

.type-badge {
  color: var(--badge-color);
  border: 1px solid var(--badge-color);
  border-radius: var(--panel-radius-sm);
  padding: 0.1rem 0.5rem;
}

/* stretched-link 위로 작성자 링크·좋아요 버튼을 올린다 */
.above-link {
  position: relative;
  z-index: 2;
}

.like-btn {
  color: var(--color-ink);
  border: 1px solid var(--color-line);
}

.like-btn.is-liked {
  color: var(--color-building-conference);
  border-color: var(--color-building-conference);
}

.author-link:hover,
.author-link:focus-visible {
  text-decoration: underline !important;
}

@media (prefers-reduced-motion: reduce) {
  .submission-card {
    transition: none;
  }
}
</style>
