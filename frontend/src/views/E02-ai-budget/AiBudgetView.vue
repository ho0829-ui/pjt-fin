<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import AiBudgetExceeded from "@/components/ai/AiBudgetExceeded.vue";
import BuildingScene from "@/components/BuildingScene.vue";
import LeaveButton from "@/components/LeaveButton.vue";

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
  <section class="campus-backdrop stage" data-testid="view-e02">
    <article class="stage__card">
      <LeaveButton />
      <div class="stage__picture"><BuildingScene place="control-room" variant="card" /></div>
      <AiBudgetExceeded title-as="h1" :fallback-hint="fallbackHint">
        <button type="button" class="btn btn-light" data-testid="e02-back" @click="goBack">
          돌아가기
        </button>
        <RouterLink to="/campus" class="btn btn-outline-light">캠퍼스 지도</RouterLink>
      </AiBudgetExceeded>
    </article>
  </section>
</template>
