<script setup lang="ts">
import { computed } from "vue";
import { RouterView, useRoute } from "vue-router";

import type { RouteLayout } from "@/router/routes";

const route = useRoute();
const layout = computed<RouteLayout>(() => route.meta.layout ?? "default");
</script>

<template>
  <div v-if="layout === 'fullscreen'" class="layout-fullscreen min-vh-100" data-layout="fullscreen">
    <RouterView />
  </div>
  <div v-else-if="layout === 'terminal'" class="layout-terminal min-vh-100" data-layout="terminal">
    <RouterView />
  </div>
  <div v-else class="layout-default min-vh-100 d-flex flex-column" data-layout="default">
    <main class="flex-grow-1">
      <RouterView />
    </main>
  </div>
</template>
