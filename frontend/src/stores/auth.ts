import { computed, ref } from "vue";
import { defineStore } from "pinia";

import { bindApiAuth, refreshAuthSession, type AuthSession, type AuthUser } from "@/api/client";

/**
 * 공용 인증 세션 스토어.
 * access 토큰은 XSS 노출 방지를 위해 메모리에만 보관한다(localStorage·sessionStorage 금지).
 */
export const useAuthStore = defineStore("auth", () => {
  const accessToken = ref<string | null>(null);
  const me = ref<AuthUser | null>(null);
  const initialized = ref(false);

  const isAuthenticated = computed(() => accessToken.value !== null && me.value !== null);

  function setSession(session: AuthSession): void {
    accessToken.value = session.access_token;
    me.value = session.user;
    initialized.value = true;
  }

  function clear(): void {
    accessToken.value = null;
    me.value = null;
  }

  async function refresh(): Promise<AuthSession> {
    try {
      return await refreshAuthSession();
    } finally {
      initialized.value = true;
    }
  }

  /** 앱 시작 시 1회 세션 복구 시도. 실패하면 비로그인 상태로 조용히 진행한다. */
  async function restoreSession(): Promise<boolean> {
    try {
      await refresh();
      return true;
    } catch {
      clear();
      initialized.value = true;
      return false;
    }
  }

  bindApiAuth({
    getAccessToken: () => accessToken.value,
    setSession,
    clear,
  });

  return {
    accessToken,
    me,
    initialized,
    isAuthenticated,
    setSession,
    clear,
    refresh,
    restoreSession,
  };
});
