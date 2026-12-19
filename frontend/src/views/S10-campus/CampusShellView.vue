<script setup lang="ts">
import { RouterLink, RouterView } from "vue-router";

import ScreenPlaceholder from "@/components/ScreenPlaceholder.vue";
</script>

<template>
  <div class="campus-shell position-relative min-vh-100" data-testid="campus-shell">
    <ScreenPlaceholder :screen-ids="['S10']" title="캠퍼스 지도" owner="B" path="/campus" />
    <div class="container pb-4">
      <RouterLink to="/campus/terminal/home" class="btn btn-outline-light">
        연구원 단말기 열기
      </RouterLink>
    </div>
    <RouterView />
  </div>
</template>
