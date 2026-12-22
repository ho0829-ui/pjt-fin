<script setup lang="ts">
import { RouterLink } from "vue-router";

import BuildingScene from "@/components/BuildingScene.vue";
import LeaveButton from "@/components/LeaveButton.vue";
</script>

<template>
  <section class="campus-backdrop stage" data-testid="view-e01">
    <article class="stage__card">
      <LeaveButton />
      <div class="stage__picture"><BuildingScene place="interview-hall" variant="card" /></div>
      <div class="stage__body">
        <h1 class="stage__title">페이지를 찾을 수 없어요</h1>
        <p class="stage__lead mb-4">
          주소가 잘못되었거나 이동된 페이지예요. 캠퍼스 지도나 처음 화면으로 돌아가 보세요.
        </p>
        <div class="d-grid gap-2">
          <RouterLink to="/campus" class="btn btn-light">캠퍼스 지도로 이동</RouterLink>
          <RouterLink to="/" class="btn btn-outline-light">처음으로</RouterLink>
        </div>
      </div>
    </article>
  </section>
</template>
