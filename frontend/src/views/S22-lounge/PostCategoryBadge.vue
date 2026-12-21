<script setup lang="ts">
import { computed } from "vue";

import { POST_CATEGORY_LABELS, type PostCategory } from "@/api/lounge";

const props = defineProps<{ category: PostCategory }>();

const label = computed(() => POST_CATEGORY_LABELS[props.category] ?? props.category);
</script>

<template>
  <span class="badge category-badge" :class="`category-${category}`" data-testid="post-category">
    {{ label }}
  </span>
</template>

<style scoped>
.category-badge {
  border: 1px solid var(--color-line);
  background-color: var(--color-device);
  color: var(--color-ink-strong);
  font-weight: 600;
}

.category-question {
  border-color: var(--color-building-lounge);
  background-color: color-mix(in srgb, var(--color-building-lounge) 18%, transparent);
}

.category-conference {
  border-color: var(--color-building-conference, var(--color-building-os));
  background-color: color-mix(
    in srgb,
    var(--color-building-conference, var(--color-building-os)) 18%,
    transparent
  );
}
</style>
