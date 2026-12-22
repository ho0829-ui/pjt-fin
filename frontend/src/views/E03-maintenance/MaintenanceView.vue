<script setup lang="ts">
import BuildingScene from "@/components/BuildingScene.vue";
import LeaveButton from "@/components/LeaveButton.vue";

function reloadPage(): void {
  window.location.reload();
}
</script>

<template>
  <section class="campus-backdrop stage" data-testid="view-e03">
    <article class="stage__card">
      <LeaveButton />
      <div class="stage__picture"><BuildingScene place="interview-hall" variant="card" /></div>
      <div class="stage__body">
        <h1 class="stage__title">캠퍼스를 점검하고 있어요</h1>
        <p class="stage__lead mb-4">
          보다 안정적인 실험 환경을 위해 잠시 점검 중이에요. 잠시 후 새로고침해 주세요.
        </p>
        <button type="button" class="btn btn-light w-100" @click="reloadPage">새로고침</button>
      </div>
    </article>
  </section>
</template>
