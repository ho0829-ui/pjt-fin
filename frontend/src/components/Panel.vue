<script setup lang="ts">
import { computed } from "vue";

import { buildingColorVar, type BuildingSlug } from "@/styles/tokens";

interface Props {
  accent?: BuildingSlug;
  as?: "div" | "section" | "article" | "aside";
}

const props = withDefaults(defineProps<Props>(), {
  accent: undefined,
  as: "div",
});

const panelStyle = computed(() =>
  props.accent ? { borderColor: buildingColorVar(props.accent) } : undefined,
);
</script>

<template>
  <component :is="as" class="panel p-4" :style="panelStyle">
    <slot />
  </component>
</template>
