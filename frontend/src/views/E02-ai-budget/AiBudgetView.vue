<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import AiBudgetExceeded from "@/components/ai/AiBudgetExceeded.vue";
import Panel from "@/components/Panel.vue";

const route = useRoute();
const router = useRouter();

const fallbackHint = computed(() => {
  void route.fullPath;
  const state = router.options.history.state as { hint?: unknown } | null;
  return typeof state?.hint === "string" && state.hint.trim() !== "" ? state.hint : null;
});

function goBack(): void {
  if (router.options.history.state.back) {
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
        <button type="button" class="btn btn-light" data-testid="e02-back" @click="goBack">
          돌아가기
        </button>
        <RouterLink to="/campus" class="btn btn-outline-light">캠퍼스 지도</RouterLink>
      </AiBudgetExceeded>
    </Panel>
  </section>
</template>
