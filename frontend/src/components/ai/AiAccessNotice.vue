<script setup lang="ts">
import { computed } from "vue";
import { RouterLink } from "vue-router";

export type AiAccessReason =
  "EMAIL_NOT_VERIFIED" | "GUEST_NOT_ALLOWED" | "AUTH_REQUIRED" | "email" | "guest" | "login";

interface Props {
  reason: AiAccessReason;
  loginTo?: string;
  /** 재발송 결과 등 동적으로 바뀌는 안내 문구 (이 영역에만 aria-live="polite" 적용) */
  statusMessage?: string;
}

const props = withDefaults(defineProps<Props>(), {
  loginTo: "/login",
  statusMessage: "",
});

const normalizedReason = computed<"email" | "guest" | "login">(() => {
  if (props.reason === "EMAIL_NOT_VERIFIED" || props.reason === "email") return "email";
  if (props.reason === "GUEST_NOT_ALLOWED" || props.reason === "guest") return "guest";
  return "login";
});

const copy = computed(() => {
  switch (normalizedReason.value) {
    case "email":
      return {
        title: "이메일 인증이 필요해요",
        description: "AI 조교는 이메일 인증을 마친 연구원만 쓸 수 있어요.",
      };
    case "guest":
      return {
        title: "게스트는 AI 조교를 쓸 수 없어요",
        description: "로그인하면 조교에게 질문하고 학습 기록도 남길 수 있어요.",
      };
    default:
      return {
        title: "로그인하면 조교에게 물어볼 수 있어요",
        description: "실험과 퀴즈는 로그인 없이도 할 수 있지만, AI 조교는 로그인이 필요해요.",
      };
  }
});
</script>

<template>
  <div class="d-flex flex-column align-items-start gap-2 p-4" data-testid="ai-access-notice">
    <p class="fw-semibold text-ink-strong mb-0">{{ copy.title }}</p>
    <p class="small text-ink-muted mb-0">{{ copy.description }}</p>

    <template v-if="normalizedReason === 'email'">
      <div v-if="$slots.resend" class="mt-2">
        <slot name="resend" />
      </div>
      <p v-else class="small text-ink-subtle mb-0">
        가입 시 받은 인증 메일을 확인하거나 재발송해 주세요.
      </p>
      <p aria-live="polite" class="small text-ink-subtle mb-0" data-testid="ai-access-status">
        {{ statusMessage }}
      </p>
    </template>

    <RouterLink v-else :to="loginTo" class="btn btn-outline-light btn-sm mt-2"> 로그인 </RouterLink>
  </div>
</template>
