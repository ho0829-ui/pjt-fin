<script setup lang="ts">
import { RouterLink } from "vue-router";

import Panel from "@/components/Panel.vue";
</script>

<template>
  <section class="container py-5" data-testid="view-e01">
    <Panel as="article">
      <p class="small font-mono text-ink-subtle mb-2">404 · E01</p>
      <h1 class="h3 text-ink-strong mb-2">페이지를 찾을 수 없어요</h1>
      <p class="text-ink-muted mb-4">
        주소가 잘못되었거나 이동된 페이지예요. 캠퍼스 지도나 처음 화면으로 돌아가 보세요.
      </p>
      <div class="d-flex flex-wrap gap-2">
        <RouterLink to="/campus" class="btn btn-light">캠퍼스 지도로 이동</RouterLink>
        <RouterLink to="/" class="btn btn-outline-light">처음으로</RouterLink>
      </div>
    </Panel>
  </section>
</template>
