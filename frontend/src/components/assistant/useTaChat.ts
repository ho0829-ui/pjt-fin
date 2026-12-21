import { inject, onBeforeUnmount } from "vue";
import { routerKey } from "vue-router";

import { useTaConversationStore } from "@/stores/taConversation";

import { createTaChatSession, type TaChatSessionOptions, type TaChatState } from "./taChatSession";

export * from "./taChatSession";

export interface UseTaChatOptions extends TaChatSessionOptions {
  simulatorState?: () => unknown;
  /**
   * true면 대화를 실험 slug별로 패널 밖(`stores/taConversation`)에 둔다(S13 패널).
   * 패널이 언마운트돼도 대화·진행 중 스트림이 남고, 다시 마운트하면 그대로 이어진다.
   * 끊는 경우: "멈추기", 다른 실험, S13을 떠남, 로그아웃·사용자 변경.
   */
  persist?: boolean;
}

/**
 * 컴포넌트용 조교 대화.
 * - `persist`(S13 패널): 실험 slug별 대화를 스토어에서 꺼내 쓴다. 언마운트해도 끊지 않는다.
 *   slug가 바뀌면 부모가 컴포넌트를 다시 만들어야 한다(`AssistantPanel`의 `:key`).
 * - 그 밖(T2): 컴포넌트 안에서만 살고 언마운트 때 스트림을 끊는다.
 */
export function useTaChat(options: UseTaChatOptions): TaChatState {
  const slug = options.experimentSlug();
  if (options.persist && slug !== null) {
    const store = useTaConversationStore();
    const router = inject(routerKey, null);
    if (router) store.watchRoute(router);
    const session = store.acquire(slug, { generalFallback: options.generalFallback });
    session.attachSimulatorState(options.simulatorState);
    onBeforeUnmount(() => session.detachSimulatorState(options.simulatorState));
    return session;
  }

  const session = createTaChatSession(options);
  session.attachSimulatorState(options.simulatorState);
  onBeforeUnmount(() => session.dispose());
  return session;
}
