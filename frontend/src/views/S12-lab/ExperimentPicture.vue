<script setup lang="ts">
import { computed } from "vue";

import { experimentPicture } from "./experimentPictures";

const props = defineProps<{ slug: string }>();

const shape = computed(() => experimentPicture(props.slug));
</script>

<template>
  <svg class="exp-picture" viewBox="0 0 64 64" aria-hidden="true">
    <path class="exp-picture__solid" :d="shape.solid" />
    <path class="exp-picture__line" :d="shape.line" />
  </svg>
</template>

<style scoped>
.exp-picture__solid {
  fill: currentcolor;
}

.exp-picture__line {
  fill: none;
  stroke: currentcolor;
  stroke-width: 3;
  stroke-linecap: round;
  stroke-linejoin: round;
}
</style>
