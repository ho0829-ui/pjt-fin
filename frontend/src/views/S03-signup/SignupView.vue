<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";

import { signup } from "@/api/auth";
import { fieldErrors, normalizeApiError } from "@/api/errors";
import { useAuthStore } from "@/stores/auth";
import AuthCard from "@/views/_auth/AuthCard.vue";
import { formatCommonAuthError } from "@/views/_auth/errors";
import PasswordStrengthMeter from "@/views/_auth/PasswordStrengthMeter.vue";
import {
  evaluatePasswordStrength,
  normalizeNickname,
  validateEmail,
  validateNickname,
  validatePassword,
} from "@/views/_auth/policy";
import { safeRedirect } from "@/views/_auth/redirect";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const email = ref("");
const password = ref("");
const nickname = ref("");
const submitting = ref(false);
const formError = ref<string | null>(null);
const emailTaken = ref(false);
const completedEmail = ref<string | null>(null);

const errors = reactive<{
  email: string | null;
  password: string | null;
  nickname: string | null;
}>({
  email: null,
  password: null,
  nickname: null,
});

const emailInputRef = ref<HTMLInputElement | null>(null);
const passwordInputRef = ref<HTMLInputElement | null>(null);
const nicknameInputRef = ref<HTMLInputElement | null>(null);

const loginLocation = computed(() => {
  const redirect = typeof route.query.redirect === "string" ? route.query.redirect : undefined;
  return redirect ? { name: "S02", query: { redirect } } : { name: "S02" };
});

const browseLocation = computed(() => safeRedirect(route.query.redirect));

const passwordDescribedBy = computed(() => {
  const ids: string[] = [];
  if (errors.password) {
    ids.push("signup-password-error");
  }
  if (password.value && evaluatePasswordStrength(password.value).hint) {
    ids.push("signup-password-hint");
  }
  return ids.length > 0 ? ids.join(" ") : undefined;
});

function clearErrors(): void {
  errors.email = null;
  errors.password = null;
  errors.nickname = null;
  formError.value = null;
  emailTaken.value = false;
}

async function focusFirstError(): Promise<void> {
  await nextTick();
  if (errors.email) {
    emailInputRef.value?.focus();
  } else if (errors.password) {
    passwordInputRef.value?.focus();
  } else if (errors.nickname) {
    nicknameInputRef.value?.focus();
  }
}

async function handleSubmit(): Promise<void> {
  if (submitting.value || completedEmail.value !== null) return;

  clearErrors();

  errors.email = validateEmail(email.value);
  errors.password = validatePassword(password.value);
  errors.nickname = validateNickname(nickname.value);

  if (errors.email || errors.password || errors.nickname) {
    await focusFirstError();
    return;
  }

  submitting.value = true;
  try {
    const trimmedEmail = email.value.trim();
    const session = await signup({
      email: trimmedEmail,
      password: password.value,
      nickname: normalizeNickname(nickname.value),
    });
    auth.setSession(session);
    completedEmail.value = session.user.email || trimmedEmail;
  } catch (rawErr) {
    const err = normalizeApiError(rawErr);
    if (err.code === "CANCELED") {
      return;
    }
    if (err.code === "EMAIL_TAKEN") {
      errors.email = err.message || "이미 가입된 이메일이에요.";
      emailTaken.value = true;
      await focusFirstError();
      return;
    }
    if (err.code === "NICKNAME_TAKEN") {
      errors.nickname = err.message || "이미 사용 중인 닉네임이에요.";
      await focusFirstError();
      return;
    }
    if (err.status === 400 || err.code === "VALIDATION_FAILED") {
      const fields = fieldErrors(err);
      errors.email = fields.email?.[0] ?? null;
      errors.password = fields.password?.[0] ?? null;
      errors.nickname = fields.nickname?.[0] ?? null;
      if (fields.non_field_errors?.[0]) {
        formError.value = fields.non_field_errors[0];
      } else if (!errors.email && !errors.password && !errors.nickname) {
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

onMounted(async () => {
  await auth.ready;
  if (auth.isAuthenticated && completedEmail.value === null) {
    await router.replace(safeRedirect(route.query.redirect));
  }
});
</script>

<template>
  <AuthCard
    :title="completedEmail ? '가입을 환영해요' : '회원가입'"
    :subtitle="
      completedEmail
        ? '연구원 계정이 준비되었어요.'
        : '계정을 만들고 CS 실험 캠퍼스를 탐험해 보세요.'
    "
    data-testid="view-s03"
  >
    <div v-if="completedEmail" class="d-flex flex-column gap-3" data-testid="signup-complete">
      <div role="status" class="alert alert-info small mb-0">
        인증 메일을 <strong>{{ completedEmail }}</strong>로 보냈어요. 24시간 안에 링크를 눌러
        주세요. 인증 전에도 둘러볼 수 있어요.
      </div>
      <RouterLink
        to="/campus/terminal/onboarding"
        class="btn btn-light w-100"
        data-testid="signup-onboarding-link"
      >
        연구원 등록 시작하기
      </RouterLink>
      <RouterLink
        :to="browseLocation"
        class="btn btn-outline-light w-100"
        data-testid="signup-browse-link"
      >
        캠퍼스 둘러보기
      </RouterLink>
    </div>

    <template v-else>
      <div
        v-if="formError"
        role="alert"
        class="alert alert-danger small mb-3"
        data-testid="signup-error"
      >
        {{ formError }}
      </div>

      <form novalidate @submit.prevent="handleSubmit">
        <div class="mb-3">
          <label for="signup-email" class="form-label small text-ink">이메일</label>
          <input
            id="signup-email"
            ref="emailInputRef"
            v-model="email"
            type="email"
            inputmode="email"
            autocomplete="email"
            required
            class="form-control"
            :class="{ 'is-invalid': Boolean(errors.email) }"
            :aria-invalid="Boolean(errors.email)"
            :aria-describedby="errors.email ? 'signup-email-error' : undefined"
            placeholder="researcher@example.com"
          />
          <div v-if="errors.email" id="signup-email-error" class="invalid-feedback">
            {{ errors.email }}
          </div>
          <div v-if="emailTaken" class="mt-1">
            <RouterLink
              :to="loginLocation"
              class="touch-target px-2 small text-ink-strong"
              data-testid="email-taken-login-link"
            >
              로그인하기
            </RouterLink>
          </div>
        </div>

        <div class="mb-3">
          <label for="signup-password" class="form-label small text-ink">비밀번호</label>
          <input
            id="signup-password"
            ref="passwordInputRef"
            v-model="password"
            type="password"
            autocomplete="new-password"
            required
            class="form-control"
            :class="{ 'is-invalid': Boolean(errors.password) }"
            :aria-invalid="Boolean(errors.password)"
            :aria-describedby="passwordDescribedBy"
            placeholder="8자 이상, 영문·숫자 포함"
          />
          <div v-if="errors.password" id="signup-password-error" class="invalid-feedback">
            {{ errors.password }}
          </div>
          <PasswordStrengthMeter :password="password" hint-id="signup-password-hint" />
        </div>

        <div class="mb-4">
          <label for="signup-nickname" class="form-label small text-ink">닉네임</label>
          <input
            id="signup-nickname"
            ref="nicknameInputRef"
            v-model="nickname"
            type="text"
            autocomplete="nickname"
            required
            class="form-control"
            :class="{ 'is-invalid': Boolean(errors.nickname) }"
            :aria-invalid="Boolean(errors.nickname)"
            :aria-describedby="errors.nickname ? 'signup-nickname-error' : undefined"
            placeholder="한글·영문·숫자·_ 2~12자"
          />
          <div v-if="errors.nickname" id="signup-nickname-error" class="invalid-feedback">
            {{ errors.nickname }}
          </div>
        </div>

        <button
          type="submit"
          class="btn btn-light w-100"
          :disabled="submitting"
          data-testid="signup-submit"
        >
          <span
            v-if="submitting"
            class="spinner-border spinner-border-sm me-2"
            aria-hidden="true"
          />
          {{ submitting ? "가입 중…" : "가입하기" }}
        </button>
      </form>
    </template>

    <template v-if="!completedEmail" #footer>
      <div class="d-flex justify-content-between align-items-center small">
        <span class="text-ink-muted">이미 계정이 있으신가요?</span>
        <RouterLink :to="loginLocation" class="touch-target px-2 text-ink-strong">
          로그인
        </RouterLink>
      </div>
    </template>
  </AuthCard>
</template>
