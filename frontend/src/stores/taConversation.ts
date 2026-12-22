import { ref } from "vue";
import { defineStore } from "pinia";
import type { RouteLocationNormalized, Router } from "vue-router";

import { createTaChatSession, type TaChatState } from "@/components/assistant/taChatSession";

/**
 * S13 조교 패널의 대화를 패널 밖에 두는 스토어(A, F1311).
 * 모바일 시트는 닫을 때 패널을 지우므로, 대화(메시지·`conversation_id`·힌트 단계·진행 중 스트림)를
 * 실험 slug별로 여기 두고 패널이 다시 마운트되면 그대로 꺼내 쓴다.
 *
 * 대화를 끝내는(스트림을 끊는) 경우
 * - 다른 실험 slug로 `acquire` → 이전 대화를 버린다.
 * - S13(`/experiments/:slug`)을 떠나는 이동 → `router.afterEach`에서 버린다.
 * - 로그아웃·사용자 변경 → 세션 안의 감시가 대화를 비운다(`taChatSession`).
 * - "멈추기"는 스트림만 끊고 대화는 남긴다.
 */
const S13_PATH_RE = /^\/experiments\/([^/]+)\/?$/;

/** S13 경로면 그 slug, 아니면 null. */
export function s13SlugOf(to: Pick<RouteLocationNormalized, "path">): string | null {
  const match = S13_PATH_RE.exec(to.path);
  if (!match) return null;
  try {
    return decodeURIComponent(match[1]!);
  } catch {
    return null;
  }
}

export const useTaConversationStore = defineStore("taConversation", () => {
  /** 지금 보관 중인 대화의 실험 slug */
  const activeSlug = ref<string | null>(null);
  // 세션은 ref·computed 묶음이라 반응형 상태로 감싸지 않고 그대로 둔다.
  let session: TaChatState | null = null;
  const hookedRouters = new WeakSet<Router>();

  function discard(): void {
    session?.dispose();
    session = null;
    activeSlug.value = null;
  }

  function acquire(slug: string, options: { generalFallback?: boolean } = {}): TaChatState {
    if (session && activeSlug.value === slug) return session;
    discard();
    session = createTaChatSession({ experimentSlug: () => slug, ...options });
    activeSlug.value = slug;
    return session;
  }

  /** S13을 떠나면(다른 경로나 다른 실험) 보관한 대화를 버린다. 라우터마다 한 번만 건다. */
  function watchRoute(router: Router): void {
    if (hookedRouters.has(router)) return;
    hookedRouters.add(router);
    router.afterEach((to, _from, failure) => {
      if (failure || session === null) return;
      if (s13SlugOf(to) !== activeSlug.value) discard();
    });
  }

  return { activeSlug, acquire, discard, watchRoute };
});
