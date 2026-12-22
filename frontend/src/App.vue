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
/** 연구동·실험 화면은 나가기 전에 묻는 홈 버튼을 쓰므로 서비스 이름을 링크로 두지 않는다. */
const brandLink = computed(() => !/^\/(labs|experiments)\//.test(route.path));
</script>

<template>
  <main
    id="main-content"
    class="min-vh-100 d-flex flex-column"
    :class="`layout-${layout}`"
    :data-layout="layout"
  >
    <AppHeader v-if="showHeader" :brand-link="brandLink" />
    <RouterView />
  </main>
</template>
