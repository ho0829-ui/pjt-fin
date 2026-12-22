import { computed, ref } from "vue";
import { defineStore } from "pinia";

import {
  apiClient,
  bindApiAuth,
  refreshAuthSession,
  type AuthSession,
  type AuthUser,
} from "@/api/client";
import { normalizeApiError } from "@/api/errors";

/** 응답 없는 서버 때문에 로그아웃 버튼이 계속 멈춰 있지 않게 한다. */
const LOGOUT_TIMEOUT_MS = 10_000;

/**
 * S13 → S14·S27로 넘기던 풀이 결과·질문 첨부를 지운다. 다른 저장소와 달리 사용자가 바뀌어도 남는다.
 * 시뮬레이터 엔진까지 딸려 오는 모듈이라 첫 화면 번들에 넣지 않고 로그아웃할 때 불러온다.
 */
async function forgetExperimentHandoff(): Promise<void> {
  try {
    const { useExperimentHandoffStore } = await import("@/stores/experimentHandoff");
    const handoff = useExperimentHandoffStore();
    handoff.clearResult();
    handoff.take();
  } catch {
    // 모듈을 못 받아도 로그아웃은 이미 끝났다.
  }
}

/**
 * 공용 인증 세션 스토어.
 * access 토큰은 XSS 노출 방지를 위해 메모리에만 보관한다(localStorage·sessionStorage 금지).
 */
export const useAuthStore = defineStore("auth", () => {
  const accessToken = ref<string | null>(null);
  const me = ref<AuthUser | null>(null);
  const initialized = ref(false);

  let resolveReady: (() => void) | null = null;
  const ready = new Promise<void>((resolve) => {
    resolveReady = resolve;
  });

  function markReady(): void {
    initialized.value = true;
    if (resolveReady) {
      resolveReady();
      resolveReady = null;
    }
  }

  const isAuthenticated = computed(() => accessToken.value !== null && me.value !== null);

  /** 로그아웃한 뒤 true. 늦게 끝난 refresh가 세션을 되살리지 못하게 막고, 새로 로그인하면 풀린다. */
  let signedOut = false;
  let logoutInFlight: Promise<void> | null = null;

  function applySession(session: AuthSession): void {
    accessToken.value = session.access_token;
    me.value = session.user;
    markReady();
  }

  /** 로그인·회원가입으로 받은 새 세션을 적용한다. */
  function setSession(session: AuthSession): void {
    signedOut = false;
    applySession(session);
  }

  function clear(): void {
    accessToken.value = null;
    me.value = null;
  }

  async function refresh(): Promise<AuthSession> {
    try {
      return await refreshAuthSession();
    } finally {
      markReady();
    }
  }

  /** 앱 시작 시 1회 세션 복구 시도. 실패하면 비로그인 상태로 조용히 진행한다. */
  async function restoreSession(): Promise<boolean> {
    try {
      await refresh();
      return true;
    } catch {
      clear();
      return false;
    } finally {
      markReady();
    }
  }

  async function requestLogout(): Promise<void> {
    const token = accessToken.value;
    const user = me.value;
    try {
      // 진행 중인 refresh가 있으면 apiClient의 요청 인터셉터가 끝나기를 기다린 뒤 보낸다.
      await apiClient.post("/auth/logout", undefined, { timeout: LOGOUT_TIMEOUT_MS });
    } catch (err) {
      // 기다리던 refresh까지 실패하면 메모리의 세션이 이미 지워져 있다. 쿠키는 남아 있을 수 있으니
      // 로그아웃된 것처럼 보이지 않게 되돌려 다시 시도할 수 있게 한다.
      if (accessToken.value === null) {
        accessToken.value = token;
        me.value = user;
      }
      throw normalizeApiError(err);
    }
    signedOut = true;
    clear();
    await forgetExperimentHandoff();
  }

  /**
   * 서버 세션을 폐기하고 메모리의 세션을 지운다. 진행 중에 다시 불러도 요청은 한 번만 보낸다.
   * 서버 요청이 실패하면 쿠키가 남아 새로고침 때 다시 로그인되므로, 로그인 상태를 그대로 두고 `ApiError`를 던진다.
   */
  function logout(): Promise<void> {
    logoutInFlight ??= requestLogout().finally(() => {
      logoutInFlight = null;
    });
    return logoutInFlight;
  }

  bindApiAuth({
    getAccessToken: () => accessToken.value,
    setSession: (session) => {
      if (!signedOut) applySession(session);
    },
    clear,
  });

  return {
    accessToken,
    me,
    initialized,
    ready,
    isAuthenticated,
    setSession,
    clear,
    refresh,
    restoreSession,
    logout,
  };
});
