<script setup lang="ts">
import { computed } from "vue";

import { avatarColor } from "./avatarColor";

/** 닉네임 첫 글자를 담은 동그라미. 이름은 늘 옆에 따로 적으므로 꾸밈으로만 둔다. */
const props = defineProps<{ nickname?: string | null }>();

const initial = computed(() => Array.from(props.nickname ?? "")[0]?.toUpperCase() ?? "");
const style = computed(() => ({
  "--tile": props.nickname ? avatarColor(props.nickname) : "var(--color-ink-subtle)",
}));
</script>

<template>
  <span class="tile tile--round user-avatar" :style="style" aria-hidden="true">{{ initial }}</span>
</template>

<style scoped>
.user-avatar {
  font-size: calc(var(--tile-size) * 0.42);
  line-height: 1;
}
</style>
