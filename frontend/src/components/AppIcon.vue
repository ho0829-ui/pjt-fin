<script setup lang="ts">
export type AppIconName =
  "heart" | "heart-fill" | "comment" | "search" | "check" | "cross" | "flask" | "alert" | "pin";

/** 글자 옆에 두는 선 아이콘. 뜻은 옆 글자나 부모의 이름이 알려 주므로 낭독기에서는 숨긴다. */
defineProps<{ name: AppIconName }>();
</script>

<script lang="ts">
const PATHS: Record<AppIconName, string> = {
  heart: "M12 20S4 15 4 9a4.3 4.3 0 0 1 8-2.2A4.3 4.3 0 0 1 20 9c0 6-8 11-8 11Z",
  "heart-fill": "M12 20S4 15 4 9a4.3 4.3 0 0 1 8-2.2A4.3 4.3 0 0 1 20 9c0 6-8 11-8 11Z",
  comment:
    "M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7a2.5 2.5 0 0 1-2.5 2.5H11l-5 4v-4a2.3 2.3 0 0 1-2-2.5Z",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13ZM15.5 15.5 20 20",
  check: "M5 12.5 10 17.5 19 7",
  cross: "M6.5 6.5l11 11M17.5 6.5l-11 11",
  flask:
    "M9 3.5h6M10 3.5v6L4.8 18a1.7 1.7 0 0 0 1.5 2.5h11.4a1.7 1.7 0 0 0 1.5-2.5L14 9.5v-6M7.5 14.5h9",
  alert: "M12 6v7.5M12 17.5v.1",
  pin: "M12 21s-6.5-6-6.5-11a6.5 6.5 0 0 1 13 0c0 5-6.5 11-6.5 11ZM12 12a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z",
};
</script>

<template>
  <svg
    class="app-icon"
    :class="{ 'app-icon--fill': name === 'heart-fill' }"
    viewBox="0 0 24 24"
    aria-hidden="true"
  >
    <path :d="PATHS[name]" />
  </svg>
</template>

<style scoped>
.app-icon {
  flex-shrink: 0;
  width: 1.125rem;
  height: 1.125rem;
  fill: none;
  stroke: currentcolor;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.app-icon--fill {
  fill: currentcolor;
}

.tile > .app-icon {
  width: 56%;
  height: 56%;
}
</style>
