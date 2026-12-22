<script setup lang="ts">
import { computed } from "vue";

import { POST_CATEGORY_LABELS, type PostCategory } from "@/api/lounge";

const props = defineProps<{ category: PostCategory }>();

const label = computed(() => POST_CATEGORY_LABELS[props.category] ?? props.category);
</script>

<template>
  <span class="tag" :class="`category-${category}`" data-testid="post-category">
    {{ label }}
  </span>
</template>

<style scoped>
.category-question {
  --tag: var(--color-building-lounge);
}

.category-free {
  --tag: var(--color-building-network);
}

.category-conference {
  --tag: var(--color-building-conference);
}
</style>
