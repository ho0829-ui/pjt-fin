<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

import type { SubmissionGalleryItem } from "@/api/conference";
import AppIcon from "@/components/AppIcon.vue";
import UserAvatar from "@/components/UserAvatar.vue";
import { buildingColorVar } from "@/styles/tokens";
import { experimentSlugForType } from "@/views/experimentTypePicture";
import ExperimentPicture from "@/views/S12-lab/ExperimentPicture.vue";

import { abstractExcerpt, typeMeta } from "./galleryQuery";

const props = defineProps<{
  item: SubmissionGalleryItem;
  likePending: boolean;
}>();

const emit = defineEmits<{
  toggleLike: [item: SubmissionGalleryItem];
}>();

const meta = computed(() => typeMeta(props.item.type_key));
const cardStyle = computed(() => ({
  "--tile": meta.value ? buildingColorVar(meta.value.building) : "var(--color-ink-muted)",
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
  <article class="pic-card" :style="cardStyle" :data-testid="`s23-card-${item.id}`">
    <div class="color-banner pic-card__banner">
      <span class="pic-card__label">{{ meta?.label ?? item.type_key }}</span>
      <ExperimentPicture :slug="experimentSlugForType(item.type_key)" />
    </div>
    <div class="pic-card__body">
      <h2 class="feed__title">
        <RouterLink
          :to="detailPath"
          class="stretched-link text-reset text-decoration-none"
          :data-testid="`s23-card-link-${item.id}`"
        >
          {{ item.title }}
        </RouterLink>
      </h2>
      <p class="small text-ink-muted mb-0 flex-grow-1">{{ abstractExcerpt(item.abstract) }}</p>
      <div class="above-link d-flex align-items-center justify-content-between gap-2 mt-2">
        <span class="author">
          <UserAvatar :nickname="item.author?.nickname" class="author__avatar" />
          <RouterLink
            v-if="authorPath && item.author"
            :to="authorPath"
            class="author__name"
            :data-testid="`s23-author-${item.id}`"
          >
            {{ item.author.nickname }}
          </RouterLink>
          <span v-else class="text-ink-subtle">탈퇴한 연구원</span>
        </span>
        <button
          type="button"
          class="btn btn-sm gap-1"
          :class="item.liked_by_me ? 'btn-light' : 'btn-outline-light'"
          :aria-pressed="item.liked_by_me"
          :aria-label="likeLabel"
          :aria-busy="likePending"
          :data-testid="`s23-like-${item.id}`"
          @click="emit('toggleLike', item)"
        >
          <AppIcon :name="item.liked_by_me ? 'heart-fill' : 'heart'" />
          {{ item.like_count }}
        </button>
      </div>
    </div>
  </article>
</template>

<style scoped>
.author {
  display: inline-flex;
  gap: 0.5rem;
  align-items: center;
  min-width: 0;
  font-size: 0.875rem;
}

.author__avatar {
  --tile-size: 2rem;
}

.author__name {
  overflow: hidden;
  color: var(--color-ink-strong);
  font-weight: 600;
  text-decoration: none;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.author__name:hover {
  text-decoration: underline;
}
</style>
