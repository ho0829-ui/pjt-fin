<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { RouterLink } from "vue-router";

import { deleteAccount, updateNickname } from "@/api/auth";
import { normalizeApiError } from "@/api/errors";
import { LoadingState } from "@/components/states";
import { useAuthStore } from "@/stores/auth";
import { useThemeStore } from "@/stores/theme";
import { formatCommonAuthError } from "@/views/_auth/errors";
import { normalizeNickname, validateNickname } from "@/views/_auth/policy";

/** T6 설정: 닉네임, 화면 모드, 관심사, 로그아웃, 탈퇴 */
type Confirming = "logout" | "delete";

const CONFIRM_COPY: Record<Confirming, { title: string; body: string; action: string }> = {
  logout: {
    title: "로그아웃할까요?",
    body: "실험 기록은 그대로 남아요.",
    action: "로그아웃",
  },
  delete: {
    title: "정말 탈퇴할까요?",
    body: "탈퇴하면 이 계정으로 다시 로그인할 수 없고, 되돌릴 수 없어요. 지금 닉네임도 다시 쓸 수 없어요.",
    action: "탈퇴하기",
  },
};

const auth = useAuthStore();
const theme = useThemeStore();

const nickname = ref("");
const nicknameError = ref<string | null>(null);
const saving = ref(false);
const notice = ref("");

const confirming = ref<Confirming | null>(null);
const working = ref(false);
const confirmError = ref<string | null>(null);
const cancelRef = ref<HTMLButtonElement | null>(null);
const rootRef = ref<HTMLElement | null>(null);
let opener: HTMLElement | null = null;

const loginTo = "/login?redirect=/campus/terminal/settings";
const changed = computed(() => normalizeNickname(nickname.value) !== auth.me?.nickname);
const copy = computed(() => (confirming.value ? CONFIRM_COPY[confirming.value] : null));

watch(
  () => auth.me?.nickname,
  (value) => {
    nickname.value = value ?? "";
    nicknameError.value = null;
  },
  { immediate: true },
);

async function saveNickname(): Promise<void> {
  if (saving.value || !changed.value) return;
  notice.value = "";
  nicknameError.value = validateNickname(nickname.value);
  if (nicknameError.value) return;
  saving.value = true;
  try {
    auth.me = await updateNickname(normalizeNickname(nickname.value));
    notice.value = "닉네임을 바꿨어요.";
  } catch (err) {
    const error = normalizeApiError(err);
    nicknameError.value =
      error.code === "NICKNAME_TAKEN"
        ? "이미 사용 중인 닉네임이에요."
        : formatCommonAuthError(error);
  } finally {
    saving.value = false;
  }
}

async function ask(kind: Confirming, event: MouseEvent): Promise<void> {
  opener = event.currentTarget as HTMLElement;
  confirmError.value = null;
  notice.value = "";
  confirming.value = kind;
  await nextTick();
  cancelRef.value?.focus();
}

async function cancel(): Promise<void> {
  if (working.value) return;
  confirming.value = null;
  await nextTick();
  opener?.focus();
}

/** 서버가 끝냈다고 답한 뒤에만 로그아웃 상태로 바꾼다. */
async function confirm(): Promise<void> {
  const kind = confirming.value;
  if (!kind || working.value) return;
  working.value = true;
  confirmError.value = null;
  try {
    if (kind === "logout") {
      await auth.logout();
    } else {
      await deleteAccount();
      auth.clear();
    }
    confirming.value = null;
    notice.value = kind === "logout" ? "로그아웃했어요." : "탈퇴가 끝났어요.";
    await nextTick();
    rootRef.value?.focus({ preventScroll: true });
  } catch (err) {
    confirmError.value = formatCommonAuthError(normalizeApiError(err));
  } finally {
    working.value = false;
  }
}
</script>

<template>
  <div ref="rootRef" class="t6" tabindex="-1" data-testid="view-t6">
    <div class="d-flex flex-column gap-4" :inert="confirming ? true : undefined">
      <h2 class="ios-title">설정</h2>

      <LoadingState v-if="!auth.initialized" label="로그인 상태를 확인하는 중…" />

      <RouterLink
        v-else-if="!auth.me"
        :to="loginTo"
        class="ios-group ios-row t6-login"
        data-testid="t6-login"
      >
        <span class="t6-avatar t6-avatar--empty" aria-hidden="true">
          <svg viewBox="0 0 24 24">
            <path d="M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8ZM4 20c0-4 3.600-6 8-6s8 2 8 6Z" />
          </svg>
        </span>
        <span class="d-flex flex-column">
          <strong>로그인하기</strong>
          <span class="small text-ink-muted">닉네임과 관심사를 바꿀 수 있어요.</span>
        </span>
      </RouterLink>

      <template v-else>
        <section aria-label="내 계정">
          <div class="ios-group">
            <div class="ios-row">
              <span class="t6-avatar" aria-hidden="true">{{ auth.me.nickname.slice(0, 1) }}</span>
              <span class="d-flex flex-column t6-who">
                <strong>{{ auth.me.nickname }}</strong>
                <span class="small text-ink-muted" data-testid="t6-email">{{ auth.me.email }}</span>
              </span>
            </div>
            <form class="ios-row" novalidate @submit.prevent="saveNickname">
              <label for="t6-nickname">닉네임</label>
              <input
                id="t6-nickname"
                v-model="nickname"
                class="t6-input"
                autocomplete="nickname"
                :aria-invalid="nicknameError ? 'true' : undefined"
                aria-describedby="t6-nickname-help"
                data-testid="t6-nickname"
              />
              <button
                v-if="changed"
                type="submit"
                class="t6-save"
                :disabled="saving"
                data-testid="t6-save"
              >
                {{ saving ? "저장 중…" : "저장" }}
              </button>
            </form>
            <div class="ios-row">
              로그인 방식
              <span class="ios-row__value">
                {{ auth.me.auth_provider === "google" ? "Google" : "이메일" }}
              </span>
            </div>
            <RouterLink
              v-if="!auth.me.email_verified"
              to="/auth/verify-email"
              class="ios-row"
              data-testid="t6-verify"
            >
              이메일 인증 <span class="ios-row__value">필요해요</span>
            </RouterLink>
          </div>
          <p id="t6-nickname-help" class="ios-note">
            <span
              v-if="nicknameError"
              class="t6-error"
              role="alert"
              data-testid="t6-nickname-error"
            >
              {{ nicknameError }}
            </span>
            <template v-else>닉네임은 한글·영문·숫자·밑줄로 2~12자예요.</template>
          </p>
        </section>
      </template>

      <p v-if="notice" class="t6-notice mb-0" role="status" data-testid="t6-notice">{{ notice }}</p>

      <section aria-label="화면과 학습">
        <div class="ios-group">
          <button
            type="button"
            class="ios-row"
            role="switch"
            :aria-checked="theme.theme === 'dark'"
            data-testid="t6-dark"
            @click="theme.toggle()"
          >
            다크 모드
            <span class="t6-switch" aria-hidden="true" />
          </button>
          <RouterLink
            v-if="auth.me"
            to="/campus/terminal/onboarding"
            class="ios-row"
            data-testid="t6-interests"
          >
            관심사 다시 고르기
          </RouterLink>
        </div>
        <p class="ios-note">다크 모드를 켜면 캠퍼스 지도도 밤이 돼요.</p>
      </section>

      <div v-if="auth.me" class="ios-group">
        <button
          type="button"
          class="ios-row t6-tint"
          data-testid="t6-logout"
          @click="ask('logout', $event)"
        >
          로그아웃
        </button>
        <button
          type="button"
          class="ios-row t6-error"
          data-testid="t6-delete"
          @click="ask('delete', $event)"
        >
          회원 탈퇴
        </button>
      </div>
    </div>

    <div v-if="copy" class="t6-scrim" @click.self="cancel" @keydown.esc.prevent="cancel">
      <div
        class="t6-alert"
        role="alertdialog"
        aria-labelledby="t6-alert-title"
        aria-describedby="t6-alert-body"
        data-testid="t6-alert"
      >
        <div class="t6-alert__text">
          <h3 id="t6-alert-title">{{ copy.title }}</h3>
          <p id="t6-alert-body">{{ copy.body }}</p>
          <p v-if="confirmError" class="t6-error" role="alert" data-testid="t6-alert-error">
            {{ confirmError }}
          </p>
        </div>
        <div class="t6-alert__actions">
          <button
            ref="cancelRef"
            type="button"
            class="t6-tint"
            :disabled="working"
            data-testid="t6-cancel"
            @click="cancel"
          >
            취소
          </button>
          <button
            type="button"
            class="t6-error"
            :disabled="working"
            data-testid="t6-confirm"
            @click="confirm"
          >
            {{ working ? "처리 중…" : copy.action }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.t6 {
  outline: none;
}

.t6-avatar {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 3.5rem;
  height: 3.5rem;
  color: var(--color-on-accent);
  font-size: 1.5rem;
  font-weight: 800;
  background-color: var(--color-building-my-lab);
  border-radius: 50%;
}

.t6-avatar--empty {
  color: var(--ios-on-tint);
  background-color: var(--ios-gray);
}

.t6-avatar svg {
  width: 2.2rem;
  fill: currentcolor;
}

.t6-who {
  min-width: 0;
  overflow-wrap: anywhere;
}

.t6-login strong,
.t6-who strong {
  font-size: 1.1875rem;
}

.t6 label {
  flex-shrink: 0;
}

.t6-input {
  flex: 1 1 auto;
  min-width: 0;
  min-height: 1.9rem;
  color: var(--ios-label);
  font-size: 1rem;
  text-align: right;
  background: none;
  border: 0;
  border-radius: 6px;
}

.t6-save {
  flex-shrink: 0;
  min-height: 1.9rem;
  padding: 0 0.8rem;
  color: var(--ios-on-tint);
  font-size: 0.9375rem;
  font-weight: 600;
  background-color: var(--ios-tint-fill);
  border: 0;
  border-radius: 999px;
}

.t6-notice {
  padding: 0.75rem 1rem;
  font-weight: 600;
  background-color: var(--ios-card);
  border-radius: var(--ios-radius);
}

.t6-tint {
  color: var(--ios-tint) !important;
}

.t6-error {
  color: var(--ios-red) !important;
}

.t6-switch {
  position: relative;
  flex-shrink: 0;
  width: 3.2rem;
  height: 1.95rem;
  margin-left: auto;
  background-color: var(--ios-gray);
  border-radius: 999px;
  transition: background-color 200ms ease;
}

.t6-switch::after {
  position: absolute;
  top: 2px;
  left: 2px;
  width: calc(1.95rem - 4px);
  height: calc(1.95rem - 4px);
  background-color: white;
  border-radius: 50%;
  transition: transform 200ms ease;
  content: "";
}

[aria-checked="true"] > .t6-switch {
  background-color: var(--ios-green-bottom);
}

[aria-checked="true"] > .t6-switch::after {
  transform: translateX(1.25rem);
}

/* 알림 창은 휴대폰 화면 안에 뜬다. */
.t6-scrim {
  position: absolute;
  inset: 0;
  z-index: 2;
  display: grid;
  place-items: center;
  background-color: color-mix(in srgb, black 40%, transparent);
}

.t6-alert {
  width: 17.5rem;
  overflow: hidden;
  text-align: center;
  background-color: var(--ios-card);
  border-radius: 1.1rem;
}

.t6-alert__text {
  padding: 1.25rem 1rem;
  word-break: keep-all;
}

.t6-alert__text h3 {
  margin: 0 0 0.35rem;
  font-size: 1.0625rem;
  font-weight: 700;
}

.t6-alert__text p {
  margin: 0;
  font-size: 0.875rem;
}

.t6-alert__text p + p {
  margin-top: 0.6rem;
}

.t6-alert__actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  border-top: 1px solid var(--ios-separator);
}

.t6-alert__actions button {
  min-height: 2.9rem;
  font-size: 1.0625rem;
  background: none;
  border: 0;
}

.t6-alert__actions button + button {
  font-weight: 700;
  border-left: 1px solid var(--ios-separator);
}

.t6-alert__actions button:focus-visible {
  outline-offset: -3px;
}

@media (prefers-reduced-motion: reduce) {
  .t6-switch,
  .t6-switch::after {
    transition: none;
  }
}
</style>
