<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { confirmPasswordReset, requestPasswordReset } from "@/api/auth";
import { fieldErrors, normalizeApiError } from "@/api/errors";
import { useAuthStore } from "@/stores/auth";
import AuthCard from "@/views/_auth/AuthCard.vue";
import { formatCommonAuthError } from "@/views/_auth/errors";
import PasswordStrengthMeter from "@/views/_auth/PasswordStrengthMeter.vue";
import { evaluatePasswordStrength, validateEmail, validatePassword } from "@/views/_auth/policy";

type ResetMode = "request" | "confirm";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

// setup 시점에 토큰과 모드를 결정해 첫 렌더부터 확정 모드로 그린다(n1).
const initialToken = typeof route.query.token === "string" ? route.query.token.trim() : "";
const mode = ref<ResetMode>(initialToken ? "confirm" : "request");
const resetToken = ref<string | null>(initialToken || null);
const tokenExpired = ref(false);

// 요청 모드 상태
const email = ref("");
const requestSent = ref(false);
const emailError = ref<string | null>(null);

// 확정 모드 상태
const newPassword = ref("");
const confirmPassword = ref("");
const confirmErrors = reactive<{ newPassword: string | null; confirmPassword: string | null }>({
  newPassword: null,
  confirmPassword: null,
});

const submitting = ref(false);
const formError = ref<string | null>(null);

const emailInputRef = ref<HTMLInputElement | null>(null);
const newPasswordInputRef = ref<HTMLInputElement | null>(null);
const confirmPasswordInputRef = ref<HTMLInputElement | null>(null);

const newPasswordDescribedBy = computed(() => {
  const ids: string[] = [];
  if (confirmErrors.newPassword) {
    ids.push("reset-new-password-error");
  }
  if (newPassword.value && evaluatePasswordStrength(newPassword.value).hint) {
    ids.push("reset-new-password-hint");
  }
  return ids.length > 0 ? ids.join(" ") : undefined;
});

function switchToRequestMode(): void {
  mode.value = "request";
  resetToken.value = null;
  tokenExpired.value = false;
  formError.value = null;
  confirmErrors.newPassword = null;
  confirmErrors.confirmPassword = null;
  newPassword.value = "";
  confirmPassword.value = "";
}

async function handleRequestSubmit(): Promise<void> {
  if (submitting.value) return;

  emailError.value = null;
  formError.value = null;

  const errMsg = validateEmail(email.value);
  if (errMsg) {
    emailError.value = errMsg;
    await nextTick();
    emailInputRef.value?.focus();
    return;
  }

  submitting.value = true;
  try {
    await requestPasswordReset(email.value.trim());
    requestSent.value = true;
  } catch (rawErr) {
    const err = normalizeApiError(rawErr);
    if (err.code === "CANCELED") {
      return;
    }
    if (err.status === 400 || err.code === "VALIDATION_FAILED") {
      const fields = fieldErrors(err);
      if (fields.email?.[0]) {
        emailError.value = fields.email[0];
        await nextTick();
        emailInputRef.value?.focus();
        return;
      }
    }
    formError.value = formatCommonAuthError(err);
  } finally {
    submitting.value = false;
  }
}

async function focusFirstConfirmError(): Promise<void> {
  await nextTick();
  if (confirmErrors.newPassword) {
    newPasswordInputRef.value?.focus();
  } else if (confirmErrors.confirmPassword) {
    confirmPasswordInputRef.value?.focus();
  }
}

async function handleConfirmSubmit(): Promise<void> {
  if (submitting.value || !resetToken.value) return;

  confirmErrors.newPassword = null;
  confirmErrors.confirmPassword = null;
  formError.value = null;
  tokenExpired.value = false;

  const pwErr = validatePassword(newPassword.value);
  const matchErr = !confirmPassword.value
    ? "새 비밀번호를 한 번 더 입력해 주세요."
    : confirmPassword.value !== newPassword.value
      ? "비밀번호가 서로 일치하지 않아요."
      : null;

  confirmErrors.newPassword = pwErr;
  confirmErrors.confirmPassword = matchErr;

  if (pwErr || matchErr) {
    await focusFirstConfirmError();
    return;
  }

  submitting.value = true;
  try {
    await confirmPasswordReset(resetToken.value, newPassword.value);
    // 서버가 모든 기존 세션을 폐기하므로 클라이언트 세션도 비운 뒤 S02로 이동한다(m1).
    auth.clear();
    await router.replace({
      name: "S02",
      state: { authNotice: "PASSWORD_RESET" },
    });
  } catch (rawErr) {
    const err = normalizeApiError(rawErr);
    if (err.code === "CANCELED") {
      return;
    }
    if (err.status === 400 || err.code === "VALIDATION_FAILED") {
      const fields = fieldErrors(err);
      if (fields.token?.length) {
        tokenExpired.value = true;
        return;
      }
      confirmErrors.newPassword = fields.new_password?.[0] ?? null;
      if (fields.non_field_errors?.[0]) {
        formError.value = fields.non_field_errors[0];
      } else if (!confirmErrors.newPassword) {
        formError.value = err.message || "입력값을 다시 확인해 주세요.";
      }
      await focusFirstConfirmError();
      return;
    }
    formError.value = formatCommonAuthError(err);
  } finally {
    submitting.value = false;
  }
}

onMounted(async () => {
  if ("token" in route.query) {
    await router.replace({ path: route.path, query: {} });
  }
});
</script>

<template>
  <AuthCard
    :title="mode === 'confirm' ? '새 비밀번호 설정' : '비밀번호 찾기'"
    :subtitle="
      mode === 'confirm'
        ? '사용할 새 비밀번호를 입력해 주세요.'
        : '가입한 이메일로 비밀번호 재설정 링크를 보내드려요.'
    "
    data-testid="view-s05"
  >
    <template v-if="mode === 'request'">
      <div
        v-if="requestSent"
        role="status"
        class="alert alert-info small mb-0"
        data-testid="reset-request-sent"
      >
        가입된 주소라면 재설정 메일을 보냈어요. 1시간 안에 링크를 눌러 주세요.
      </div>

      <form v-else novalidate @submit.prevent="handleRequestSubmit">
        <div
          v-if="formError"
          role="alert"
          class="alert alert-danger small mb-3"
          data-testid="reset-error"
        >
          {{ formError }}
        </div>

        <div class="mb-4">
          <label for="reset-email" class="form-label small text-ink">이메일</label>
          <input
            id="reset-email"
            ref="emailInputRef"
            v-model="email"
            type="email"
            inputmode="email"
            autocomplete="email"
            required
            class="form-control"
            :class="{ 'is-invalid': Boolean(emailError) }"
            :aria-invalid="Boolean(emailError)"
            :aria-describedby="emailError ? 'reset-email-error' : undefined"
            placeholder="researcher@example.com"
          />
          <div v-if="emailError" id="reset-email-error" class="invalid-feedback">
            {{ emailError }}
          </div>
        </div>

        <button
          type="submit"
          class="btn btn-light w-100"
          :disabled="submitting"
          data-testid="reset-request-submit"
        >
          <span
            v-if="submitting"
            class="spinner-border spinner-border-sm me-2"
            aria-hidden="true"
          />
          {{ submitting ? "보내는 중…" : "재설정 메일 받기" }}
        </button>
      </form>
    </template>

    <template v-else>
      <div v-if="tokenExpired" class="d-flex flex-column gap-3" data-testid="reset-token-expired">
        <div role="alert" class="alert alert-warning small mb-0">
          재설정 링크가 만료되었거나 이미 사용되었어요. 새 링크를 받아 다시 시도해 주세요.
        </div>
        <button
          type="button"
          class="btn btn-light w-100"
          data-testid="reset-retry-request"
          @click="switchToRequestMode"
        >
          재설정 메일 다시 받기
        </button>
      </div>

      <form
        v-else
        novalidate
        data-testid="reset-confirm-form"
        @submit.prevent="handleConfirmSubmit"
      >
        <div
          v-if="formError"
          role="alert"
          class="alert alert-danger small mb-3"
          data-testid="reset-error"
        >
          {{ formError }}
        </div>

        <div class="mb-3">
          <label for="reset-new-password" class="form-label small text-ink">새 비밀번호</label>
          <input
            id="reset-new-password"
            ref="newPasswordInputRef"
            v-model="newPassword"
            type="password"
            autocomplete="new-password"
            required
            class="form-control"
            :class="{ 'is-invalid': Boolean(confirmErrors.newPassword) }"
            :aria-invalid="Boolean(confirmErrors.newPassword)"
            :aria-describedby="newPasswordDescribedBy"
            placeholder="8자 이상, 영문·숫자 포함"
          />
          <div
            v-if="confirmErrors.newPassword"
            id="reset-new-password-error"
            class="invalid-feedback"
          >
            {{ confirmErrors.newPassword }}
          </div>
          <PasswordStrengthMeter :password="newPassword" hint-id="reset-new-password-hint" />
        </div>

        <div class="mb-4">
          <label for="reset-confirm-password" class="form-label small text-ink">
            새 비밀번호 확인
          </label>
          <input
            id="reset-confirm-password"
            ref="confirmPasswordInputRef"
            v-model="confirmPassword"
            type="password"
            autocomplete="new-password"
            required
            class="form-control"
            :class="{ 'is-invalid': Boolean(confirmErrors.confirmPassword) }"
            :aria-invalid="Boolean(confirmErrors.confirmPassword)"
            :aria-describedby="
              confirmErrors.confirmPassword ? 'reset-confirm-password-error' : undefined
            "
          />
          <div
            v-if="confirmErrors.confirmPassword"
            id="reset-confirm-password-error"
            class="invalid-feedback"
          >
            {{ confirmErrors.confirmPassword }}
          </div>
        </div>

        <button
          type="submit"
          class="btn btn-light w-100"
          :disabled="submitting"
          data-testid="reset-confirm-submit"
        >
          <span
            v-if="submitting"
            class="spinner-border spinner-border-sm me-2"
            aria-hidden="true"
          />
          {{ submitting ? "변경 중…" : "비밀번호 변경하기" }}
        </button>
      </form>
    </template>

    <template #footer>
      <div class="d-flex justify-content-center small">
        <RouterLink to="/login" class="touch-target px-2 text-ink-strong">
          로그인으로 돌아가기
        </RouterLink>
      </div>
    </template>
  </AuthCard>
</template>
