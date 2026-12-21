<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, useRoute } from "vue-router";

/**
 * 비로그인·이메일 미인증 안내. 로그인 링크는 로그인 뒤 돌아올 경로(`redirect`)를 싣는다.
 */
const props = withDefaults(
  defineProps<{
    reason: "login" | "verify";
    message?: string;
    /** 로그인 뒤 돌아올 경로. 없으면 현재 경로 */
    redirect?: string;
  }>(),
  { message: undefined, redirect: undefined },
);

const route = useRoute();

const text = computed(() => {
  if (props.message) return props.message;
  return props.reason === "login"
    ? "로그인하면 글을 쓰고 댓글·좋아요를 남길 수 있어요."
    : "이메일 인증을 마치면 글을 쓰고 댓글·좋아요를 남길 수 있어요.";
});

const loginLink = computed(() => ({
  path: "/login",
  query: { redirect: props.redirect ?? route.fullPath },
}));
</script>

<template>
  <div
    class="lounge-notice d-flex flex-wrap align-items-center justify-content-between gap-2 px-3 py-2"
    role="status"
    :data-testid="reason === 'login' ? 'lounge-login-notice' : 'lounge-verify-notice'"
  >
    <span class="small text-ink">{{ text }}</span>
    <RouterLink
      v-if="reason === 'login'"
      :to="loginLink"
      class="btn btn-outline-light btn-sm touch-btn"
      data-testid="lounge-login-link"
    >
      로그인
    </RouterLink>
  </div>
</template>

<style scoped>
.lounge-notice {
  background-color: var(--color-card);
  border: 1px solid var(--color-line);
  border-left: 3px solid var(--color-building-lounge);
  border-radius: var(--panel-radius-sm);
}

.touch-btn {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
}
</style>
