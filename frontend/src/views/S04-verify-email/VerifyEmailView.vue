<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { resendVerification, verifyEmail } from "@/api/auth";
import { fieldErrors, normalizeApiError } from "@/api/errors";
import LoadingState from "@/components/states/LoadingState.vue";
import { useAuthStore } from "@/stores/auth";
import AuthCard from "@/views/_auth/AuthCard.vue";
import { formatCommonAuthError } from "@/views/_auth/errors";
import { validateEmail } from "@/views/_auth/policy";

/**
 * - `resend`: 토큰 없이 들어옴(T3·S14 등의 "이메일 인증하기" 링크). 경고 없이 재발송 폼만 보여 준다.
 * - `verified`: 토큰 없이 들어왔는데 이미 인증된 계정(인증 성공 뒤 새로고침 등). 다시 받을 메일이 없다.
 * - `failed`: 링크의 토큰이 만료·사용됨·잘못됨.
 */
type VerifyStatus = "loading" | "success" | "failed" | "resend" | "verified";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const status = ref<VerifyStatus>("loading");
const failureMessage = ref("링크가 만료되었거나 이미 사용되었어요.");
const resendEmail = ref("");
const resendEmailError = ref<string | null>(null);
const resendError = ref<string | null>(null);
const resendSent = ref(false);
const resending = ref(false);

const emailInputRef = ref<HTMLInputElement | null>(null);
const cardTitle = computed(() =>
  status.value === "resend" ? "인증 메일 다시 받기" : "이메일 인증",
);
let initialized = false;

async function handleResend(): Promise<void> {
  if (resending.value) return;

  resendEmailError.value = null;
  resendError.value = null;

  const emailErr = validateEmail(resendEmail.value);
  if (emailErr) {
    resendEmailError.value = emailErr;
    await nextTick();
    emailInputRef.value?.focus();
    return;
  }

  resending.value = true;
  try {
    await resendVerification(resendEmail.value.trim());
    resendSent.value = true;
  } catch (rawErr) {
    const err = normalizeApiError(rawErr);
    if (err.code === "CANCELED") {
      return;
    }
    if (err.status === 400 || err.code === "VALIDATION_FAILED") {
      const fields = fieldErrors(err);
      if (fields.email?.[0]) {
        resendEmailError.value = fields.email[0];
        await nextTick();
        emailInputRef.value?.focus();
        return;
      }
    }
    resendError.value = formatCommonAuthError(err);
  } finally {
    resending.value = false;
  }
}

onMounted(async () => {
  if (initialized) return;
  initialized = true;

  const rawToken = typeof route.query.token === "string" ? route.query.token.trim() : "";
  // 토큰 자리가 아예 없으면 인증 링크가 아니라 "다시 받기" 진입이다. `?token=`처럼 비어 있으면
  // 깨진 링크이므로 기존처럼 만료 안내를 보여 준다.
  const hasTokenParam = "token" in route.query;

  if (hasTokenParam) {
    await router.replace({ path: route.path, query: {} });
  }

  if (auth.me?.email) {
    resendEmail.value = auth.me.email;
  }

  if (!rawToken) {
    await auth.ready;
    if (auth.me?.email && !resendEmail.value) {
      resendEmail.value = auth.me.email;
    }
    if (!hasTokenParam) {
      status.value = auth.me?.email_verified ? "verified" : "resend";
      return;
    }
    status.value = "failed";
    failureMessage.value = "링크가 만료되었거나 이미 사용되었어요.";
    return;
  }

  try {
    const { user } = await verifyEmail(rawToken);
    if (auth.me && auth.me.id === user.id) {
      auth.me = { ...auth.me, ...user };
    }
    status.value = "success";
  } catch (rawErr) {
    const err = normalizeApiError(rawErr);
    if (err.code === "CANCELED") {
      return;
    }
    if (auth.me?.email && !resendEmail.value) {
      resendEmail.value = auth.me.email;
    }
    status.value = "failed";
    if (err.status === 400 || err.code === "VALIDATION_FAILED") {
      failureMessage.value = "링크가 만료되었거나 이미 사용되었어요.";
    } else {
      failureMessage.value = formatCommonAuthError(err) || "링크가 만료되었거나 이미 사용되었어요.";
    }
  }
});
</script>

<template>
  <AuthCard :title="cardTitle" data-testid="view-s04">
    <LoadingState v-if="status === 'loading'" label="이메일을 확인하고 있어요…" />

    <div v-else-if="status === 'success'" class="d-flex flex-column gap-3" data-testid="verify-ok">
      <div role="status" class="alert alert-success small mb-0">
        이메일 인증이 끝났어요. 이제 AI 조교와 지도교수 기능을 모두 사용할 수 있어요.
      </div>
      <RouterLink to="/campus" class="btn btn-light w-100">캠퍼스로</RouterLink>
    </div>

    <div
      v-else-if="status === 'verified'"
      class="d-flex flex-column gap-3"
      data-testid="verify-already"
    >
      <div role="status" class="alert alert-success small mb-0">이미 인증된 계정이에요.</div>
      <RouterLink to="/campus" class="btn btn-light w-100" data-testid="verify-already-campus">
        캠퍼스로
      </RouterLink>
    </div>

    <div
      v-else
      class="d-flex flex-column gap-3"
      :data-testid="status === 'resend' ? 'verify-resend' : 'verify-failed'"
    >
      <div
        v-if="status === 'failed'"
        role="alert"
        class="alert alert-warning small mb-0"
        data-testid="verify-failure-msg"
      >
        {{ failureMessage }}
      </div>
      <p v-else class="small text-ink mb-0" data-testid="verify-resend-intro">
        가입한 이메일 주소로 인증 메일을 다시 보내 드려요. 메일 속 링크를 누르면 인증이 끝나요.
      </p>

      <div
        v-if="resendSent"
        role="status"
        class="alert alert-info small mb-0"
        data-testid="resend-success"
      >
        가입된 주소라면 새 인증 메일을 보냈어요. 메일함을 확인해 주세요.
      </div>

      <form v-else novalidate @submit.prevent="handleResend">
        <div
          v-if="resendError"
          role="alert"
          class="alert alert-danger small mb-3"
          data-testid="resend-error"
        >
          {{ resendError }}
        </div>

        <div class="mb-3">
          <label for="verify-resend-email" class="form-label small text-ink">
            인증 메일을 받을 이메일
          </label>
          <input
            id="verify-resend-email"
            ref="emailInputRef"
            v-model="resendEmail"
            type="email"
            inputmode="email"
            autocomplete="email"
            required
            class="form-control"
            :class="{ 'is-invalid': Boolean(resendEmailError) }"
            :aria-invalid="Boolean(resendEmailError)"
            :aria-describedby="resendEmailError ? 'verify-resend-email-error' : undefined"
            placeholder="researcher@example.com"
          />
          <div v-if="resendEmailError" id="verify-resend-email-error" class="invalid-feedback">
            {{ resendEmailError }}
          </div>
        </div>

        <button
          type="submit"
          class="btn btn-light w-100"
          :disabled="resending"
          data-testid="resend-submit"
        >
          <span v-if="resending" class="spinner-border spinner-border-sm me-2" aria-hidden="true" />
          {{ resending ? "보내는 중…" : "인증 메일 다시 받기" }}
        </button>
      </form>
    </div>

    <template #footer>
      <div class="d-flex justify-content-between align-items-center small">
        <RouterLink
          v-if="status !== 'verified'"
          to="/login"
          class="touch-target px-2 text-ink-muted"
        >
          로그인
        </RouterLink>
        <RouterLink to="/campus" class="touch-target px-2 text-ink-strong ms-auto">
          캠퍼스 지도
        </RouterLink>
      </div>
    </template>
  </AuthCard>
</template>
