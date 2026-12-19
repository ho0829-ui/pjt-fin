<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import AiBudgetExceeded from "@/components/ai/AiBudgetExceeded.vue";
import Panel from "@/components/Panel.vue";

const route = useRoute();
const router = useRouter();

const fallbackHint = computed(() => {
  const hint = route.query.hint;
  return typeof hint === "string" && hint.trim() !== "" ? hint : null;
});

function goBack(): void {
  if (window.history.length > 1) {
    router.back();
  } else {
    void router.push("/campus");
  }
}
</script>

<template>
  <section class="container py-5" data-testid="view-e02">
    <Panel as="article" class="p-0">
      <AiBudgetExceeded title-as="h1" :fallback-hint="fallbackHint">
        <button type="button" class="btn btn-light" @click="goBack">돌아가기</button>
        <RouterLink to="/campus" class="btn btn-outline-light">캠퍼스 지도</RouterLink>
      </AiBudgetExceeded>
    </Panel>
  </section>
</template>
