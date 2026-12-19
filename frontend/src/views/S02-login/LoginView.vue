<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { googleStart, login } from "@/api/auth";
import { fieldErrors, normalizeApiError } from "@/api/errors";
import { useAuthStore } from "@/stores/auth";
import AuthCard from "@/views/_auth/AuthCard.vue";
import { formatCommonAuthError } from "@/views/_auth/errors";
import { resolveAuthNotice, type ResolvedAuthNotice } from "@/views/_auth/notices";
import { validateEmail } from "@/views/_auth/policy";
import {
  isAllowedGoogleAuthorizeUrl,
  safeRedirect,
  saveAuthRedirect,
} from "@/views/_auth/redirect";

interface Props {
  redirectExternal?: (url: string) => void;
}

const props = withDefaults(defineProps<Props>(), {
  redirectExternal: (url: string) => window.location.assign(url),
});

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const email = ref("");
const password = ref("");
const submitting = ref(false);
const googleLoading = ref(false);
const formError = ref<string | null>(null);

const errors = reactive<{ email: string | null; password: string | null }>({
  email: null,
  password: null,
});

const emailInputRef = ref<HTMLInputElement | null>(null);
const passwordInputRef = ref<HTMLInputElement | null>(null);

const notice = ref<ResolvedAuthNotice | null>(null);

function consumeHistoryNotice(): void {
  const resolved = resolveAuthNotice(router.options.history.state);
  if (!resolved) {
    return;
  }
  notice.value = resolved;

  const routerState = router.options.history.state;
  if (routerState && typeof routerState === "object") {
    delete (routerState as Record<string, unknown>).authNotice;
    delete (routerState as Record<string, unknown>).authNoticeMessage;
  }
  if (typeof window !== "undefined" && typeof window.history?.replaceState === "function") {
    const nextState =
      window.history.state && typeof window.history.state === "object"
        ? { ...window.history.state, authNotice: undefined, authNoticeMessage: undefined }
        : { authNotice: undefined, authNoticeMessage: undefined };
    window.history.replaceState(nextState, "");
  }
}

const signupLocation = computed(() => {
  const redirect = typeof route.query.redirect === "string" ? route.query.redirect : undefined;
  return redirect ? { name: "S03", query: { redirect } } : { name: "S03" };
});

async function focusFirstError(): Promise<void> {
  await nextTick();
  if (errors.email) {
    emailInputRef.value?.focus();
  } else if (errors.password) {
    passwordInputRef.value?.focus();
  }
}

function clearErrors(): void {
  errors.email = null;
  errors.password = null;
  formError.value = null;
}

function formatLockoutMessage(retryAfter?: number, details?: Record<string, unknown>): string {
  const rawSeconds =
    retryAfter ??
    (typeof details?.retry_after_sec === "number" ? details.retry_after_sec : undefined);
  if (typeof rawSeconds === "number" && Number.isFinite(rawSeconds) && rawSeconds > 0) {
    const minutes = Math.max(1, Math.ceil(rawSeconds / 60));
    return `로그인 시도가 많아 잠시 잠겼어요. ${minutes}분 후 다시 시도해 주세요.`;
  }
  return "로그인 시도가 많아 잠시 잠겼어요. 잠시 후 다시 시도해 주세요.";
}

async function handleSubmit(): Promise<void> {
  if (submitting.value || googleLoading.value) return;

  clearErrors();

  const emailErr = validateEmail(email.value);
  const passwordErr = password.value ? null : "비밀번호를 입력해 주세요.";
  errors.email = emailErr;
  errors.password = passwordErr;

  if (emailErr || passwordErr) {
    await focusFirstError();
    return;
  }

  submitting.value = true;
  try {
    const session = await login({
      email: email.value.trim(),
      password: password.value,
    });
    auth.setSession(session);
    await router.replace(safeRedirect(route.query.redirect));
  } catch (rawErr) {
    const err = normalizeApiError(rawErr);
    if (err.code === "CANCELED") {
      return;
    }
    if (err.code === "AUTH_INVALID_CREDENTIALS") {
      formError.value = "이메일 또는 비밀번호가 맞지 않아요.";
      return;
    }
    if (err.code === "ACCOUNT_LOCKED") {
      formError.value = formatLockoutMessage(err.retryAfter, err.details);
      return;
    }
    if (err.status === 400 || err.code === "VALIDATION_FAILED") {
      const fields = fieldErrors(err);
      errors.email = fields.email?.[0] ?? null;
      errors.password = fields.password?.[0] ?? null;
      if (fields.non_field_errors?.[0]) {
        formError.value = fields.non_field_errors[0];
      } else if (!errors.email && !errors.password) {
        formError.value = err.message || "입력값을 다시 확인해 주세요.";
      }
      await focusFirstError();
      return;
    }
    formError.value = formatCommonAuthError(err);
  } finally {
    submitting.value = false;
  }
}

async function handleGoogleLogin(): Promise<void> {
  if (submitting.value || googleLoading.value) return;

  clearErrors();
  googleLoading.value = true;
  try {
    const { authorize_url } = await googleStart();
    if (!isAllowedGoogleAuthorizeUrl(authorize_url)) {
      formError.value = "Google 로그인 주소를 확인할 수 없어요. 잠시 후 다시 시도해 주세요.";
      return;
    }
    saveAuthRedirect(route.query.redirect);
    props.redirectExternal(authorize_url);
  } catch (rawErr) {
    const err = normalizeApiError(rawErr);
    if (err.code === "CANCELED") {
      return;
    }
    if (err.status === 503 || err.code === "SERVICE_UNAVAILABLE") {
      formError.value = "Google 로그인을 지금 쓸 수 없어요.";
      return;
    }
    formError.value = formatCommonAuthError(err);
  } finally {
    googleLoading.value = false;
  }
}

onMounted(async () => {
  consumeHistoryNotice();
  await auth.ready;
  if (auth.isAuthenticated) {
    await router.replace(safeRedirect(route.query.redirect));
  }
});
</script>

<template>
  <AuthCard
    title="로그인"
    subtitle="연구 계정으로 로그인해 실험 기록과 AI 조교를 이어가세요."
    data-testid="view-s02"
  >
    <div
      v-if="notice"
      role="status"
      class="alert small mb-3"
      :class="notice.variant === 'info' ? 'alert-info' : 'alert-warning'"
      data-testid="login-notice"
    >
      {{ notice.message }}
    </div>

    <div
      v-if="formError"
      role="alert"
      class="alert alert-danger small mb-3"
      data-testid="login-error"
    >
      {{ formError }}
    </div>

    <form novalidate @submit.prevent="handleSubmit">
      <div class="mb-3">
        <label for="login-email" class="form-label small text-ink">이메일</label>
        <input
          id="login-email"
          ref="emailInputRef"
          v-model="email"
          type="email"
          inputmode="email"
          autocomplete="email"
          required
          class="form-control"
          :class="{ 'is-invalid': Boolean(errors.email) }"
          :aria-invalid="Boolean(errors.email)"
          :aria-describedby="errors.email ? 'login-email-error' : undefined"
          placeholder="researcher@example.com"
        />
        <div v-if="errors.email" id="login-email-error" class="invalid-feedback">
          {{ errors.email }}
        </div>
      </div>

      <div class="mb-3">
        <div class="d-flex justify-content-between align-items-center mb-1">
          <label for="login-password" class="form-label small text-ink mb-0">비밀번호</label>
          <RouterLink
            to="/auth/password"
            class="touch-target px-2 small text-ink-muted text-decoration-none"
            data-testid="forgot-password-link"
          >
            비밀번호를 잊으셨나요?
          </RouterLink>
        </div>
        <input
          id="login-password"
          ref="passwordInputRef"
          v-model="password"
          type="password"
          autocomplete="current-password"
          required
          class="form-control"
          :class="{ 'is-invalid': Boolean(errors.password) }"
          :aria-invalid="Boolean(errors.password)"
          :aria-describedby="errors.password ? 'login-password-error' : undefined"
        />
        <div v-if="errors.password" id="login-password-error" class="invalid-feedback">
          {{ errors.password }}
        </div>
      </div>

      <button
        type="submit"
        class="btn btn-light w-100 mb-3"
        :disabled="submitting || googleLoading"
        data-testid="login-submit"
      >
        <span v-if="submitting" class="spinner-border spinner-border-sm me-2" aria-hidden="true" />
        {{ submitting ? "로그인 중…" : "로그인" }}
      </button>
    </form>

    <div class="d-flex align-items-center gap-2 my-3 text-ink-subtle small">
      <hr class="flex-grow-1 border-line my-0" />
      <span>또는</span>
      <hr class="flex-grow-1 border-line my-0" />
    </div>

    <button
      type="button"
      class="btn btn-outline-light w-100"
      :disabled="submitting || googleLoading"
      data-testid="google-login-btn"
      @click="handleGoogleLogin"
    >
      <span v-if="googleLoading" class="spinner-border spinner-border-sm me-2" aria-hidden="true" />
      {{ googleLoading ? "Google로 이동 중…" : "Google로 계속하기" }}
    </button>

    <template #footer>
      <div class="d-flex justify-content-between align-items-center small">
        <span class="text-ink-muted">아직 계정이 없으신가요?</span>
        <RouterLink :to="signupLocation" class="touch-target px-2 text-ink-strong">
          회원가입
        </RouterLink>
      </div>
    </template>
  </AuthCard>
</template>
