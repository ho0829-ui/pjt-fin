<script setup lang="ts">
import { computed } from "vue";
import { RouterView, useRoute } from "vue-router";

import type { RouteLayout } from "@/router/routes";

const route = useRoute();
const layout = computed<RouteLayout>(() => route.meta.layout ?? "default");
</script>

<template>
  <main
    id="main-content"
    class="min-vh-100 d-flex flex-column"
    :class="`layout-${layout}`"
    :data-layout="layout"
  >
    <RouterView />
  </main>
</template>
