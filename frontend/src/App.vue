<script setup lang="ts">
import { computed } from "vue";
import { RouterView, useRoute } from "vue-router";

import AppHeader from "@/components/AppHeader.vue";
import type { RouteLayout } from "@/router/routes";

const route = useRoute();
const layout = computed<RouteLayout>(() => route.meta.layout ?? "default");

/** 캠퍼스 지도는 지도 칸 높이를 재려고 상단 줄을 화면 안에 직접 둔다. */
const showHeader = computed(
  () => route.matched.length > 0 && layout.value === "default" && route.path !== "/campus",
);
</script>

<template>
  <main
    id="main-content"
    class="min-vh-100 d-flex flex-column"
    :class="`layout-${layout}`"
    :data-layout="layout"
  >
    <AppHeader v-if="showHeader" brand-link />
    <RouterView />
  </main>
</template>
