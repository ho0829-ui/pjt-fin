<script setup lang="ts">
import { useRouter } from "vue-router";

import AppIcon from "@/components/AppIcon.vue";

/** 카드 한 장짜리 화면(로그인·오류·준비 중)의 X. 보던 화면으로 돌아가고, 없으면 캠퍼스로 간다. */
const router = useRouter();

/** 로그인과 가입 사이를 맴돌지 않게, 직전이 인증 화면이면 돌아가지 않는다. */
const AUTH_PATH = /^\/(login|signup|auth)(\/|\?|$)/;

function leave(): void {
  const state = router.options.history.state as { back?: unknown } | null;
  const back = state?.back;
  if (typeof back === "string" && back !== "" && !AUTH_PATH.test(back)) {
    router.back();
  } else {
    void router.push("/campus");
  }
}
</script>

<template>
  <button
    type="button"
    class="leave-button"
    aria-label="닫고 나가기"
    data-testid="leave-button"
    @click="leave"
  >
    <AppIcon name="cross" />
  </button>
</template>

<style scoped>
.leave-button {
  position: absolute;
  top: 1rem;
  right: 1rem;
  z-index: 2;
  display: grid;
  place-items: center;
  width: var(--touch-min);
  height: var(--touch-min);
  padding: 0;
  color: var(--color-ink-strong);
  background: linear-gradient(var(--fill), var(--fill)), var(--color-card);
  border: 0;
  border-radius: 50%;
}

.leave-button:hover {
  background: linear-gradient(var(--fill-strong), var(--fill-strong)), var(--color-card);
}

.leave-button:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}
</style>
