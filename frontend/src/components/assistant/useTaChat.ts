import { computed, onBeforeUnmount, ref, watch, type Ref } from "vue";

import {
  getAiUsage,
  getConversation,
  streamTaChat,
  TA_MESSAGE_MAX_CHARS,
  type AiUsage,
  type TaChatRequest,
  type TaHintLevel,
  type TaSource,
  type TaStreamEvent,
} from "@/api/assistant";
import { ApiError, normalizeApiError } from "@/api/errors";
import { isStateWithinByteLimit } from "@/simulators/simulatorState";
import { useAuthStore } from "@/stores/auth";

export type ChatMessageStatus = "streaming" | "done" | "error" | "aborted";

export interface ChatMessage {
  localId: number;
  role: "user" | "assistant";
  content: string;
  hintLevel: TaHintLevel | null;
  status: ChatMessageStatus;
  cacheHit: boolean;
  sources: TaSource[];
  /** SSE `error` 코드(`AI_BUDGET_EXCEEDED`·`AI_UNAVAILABLE`) */
  errorCode: string | null;
  fallbackHint: string | null;
}

/** 채팅을 쓸 수 없는 이유. `pending`은 세션 복구를 기다리는 중. */
export type TaAccess = "ok" | "pending" | "login" | "guest" | "email";

export interface TaRequestError {
  error: ApiError;
  /** 화면에 그대로 보여 줄 안내 문구 */
  message: string;
  retryable: boolean;
}

export interface UseTaChatOptions {
  experimentSlug: () => string | null;
  simulatorState?: () => unknown;
}

export function countChars(text: string): number {
  return Array.from(text).length;
}

function hintLevelOf(value: unknown): TaHintLevel | null {
  return value === 1 || value === 2 || value === 3 ? value : null;
}

function requestErrorMessage(error: ApiError, hadConversation: boolean): string {
  switch (error.code) {
    case "RATE_LIMITED":
      return error.retryAfter != null
        ? `질문이 너무 잦아요. ${error.retryAfter}초 뒤에 다시 보내 주세요.`
        : "질문이 너무 잦아요. 잠시 뒤에 다시 보내 주세요.";
    case "AI_UNAVAILABLE":
      return "지금 조교에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요.";
    case "NOT_FOUND":
      return hadConversation
        ? "이전 대화를 찾을 수 없어 새 대화로 바꿨어요. 다시 보내 주세요."
        : "이 실험을 찾을 수 없어요. 실험 맥락 없이 질문하려면 단말기 조교를 이용해 주세요.";
    case "VALIDATION_FAILED":
      return error.message || "질문 내용을 확인해 주세요.";
    case "NETWORK_ERROR":
      return "서버에 연결하지 못했어요. 네트워크 상태를 확인해 주세요.";
    default:
      return error.message || "질문을 보내지 못했어요. 잠시 뒤 다시 시도해 주세요.";
  }
}

export function useTaChat(options: UseTaChatOptions) {
  const auth = useAuthStore();

  const messages = ref<ChatMessage[]>([]) as Ref<ChatMessage[]>;
  const draft = ref("");
  const hintLevel = ref<TaHintLevel>(1);
  const conversationId = ref<string | null>(null);
  const contextSlug = ref<string | null>(options.experimentSlug());
  const sending = ref(false);
  const requestError = ref<TaRequestError | null>(null);
  const serverBlock = ref<Exclude<TaAccess, "ok" | "pending"> | null>(null);
  const usage = ref<AiUsage | null>(null);
  const historyLoading = ref(false);
  const historyError = ref<ApiError | null>(null);

  let nextLocalId = 1;
  let controller: AbortController | null = null;
  let usageSeq = 0;
  let historySeq = 0;

  const access = computed<TaAccess>(() => {
    if (serverBlock.value) return serverBlock.value;
    if (!auth.initialized && !auth.isAuthenticated) return "pending";
    if (!auth.isAuthenticated) return "login";
    if (auth.me && auth.me.email_verified === false) return "email";
    return "ok";
  });

  const draftLength = computed(() => countChars(draft.value));
  const draftTooLong = computed(() => draftLength.value > TA_MESSAGE_MAX_CHARS);
  const canSend = computed(
    () =>
      access.value === "ok" &&
      !sending.value &&
      !historyLoading.value &&
      draft.value.trim() !== "" &&
      !draftTooLong.value,
  );

  function pushMessage(partial: Partial<ChatMessage> & Pick<ChatMessage, "role">): ChatMessage {
    messages.value.push({
      localId: nextLocalId++,
      content: "",
      hintLevel: null,
      status: "done",
      cacheHit: false,
      sources: [],
      errorCode: null,
      fallbackHint: null,
      ...partial,
    });
    // 배열 안의 반응형 프록시를 돌려줘야 이후 변경이 화면에 반영된다.
    return messages.value[messages.value.length - 1]!;
  }

  function removeMessages(ids: number[]): void {
    messages.value = messages.value.filter((m) => !ids.includes(m.localId));
  }

  function abort(): void {
    if (controller) {
      controller.abort();
      controller = null;
    }
  }

  async function refreshUsage(): Promise<void> {
    if (access.value !== "ok" && access.value !== "email") return;
    const seq = ++usageSeq;
    try {
      const data = await getAiUsage();
      if (seq === usageSeq) usage.value = data;
    } catch (err) {
      const apiErr = normalizeApiError(err);
      if (seq !== usageSeq) return;
      if (apiErr.code === "GUEST_NOT_ALLOWED") serverBlock.value = "guest";
      // 그 밖의 실패는 남은 횟수만 숨긴다(채팅은 계속 쓸 수 있다).
    }
  }

  function buildRequest(text: string, level: TaHintLevel): TaChatRequest {
    const body: TaChatRequest = {
      experiment_slug: contextSlug.value,
      conversation_id: conversationId.value,
      message: text,
      hint_level: level,
    };
    const state = options.simulatorState?.();
    if (state != null && isStateWithinByteLimit(state)) {
      body.simulator_state = state;
    }
    return body;
  }

  function handlePrestreamError(apiErr: ApiError): void {
    const hadConversation = conversationId.value !== null;
    if (apiErr.status === 401) {
      serverBlock.value = "login";
      return;
    }
    if (apiErr.code === "GUEST_NOT_ALLOWED") {
      serverBlock.value = "guest";
      return;
    }
    if (apiErr.code === "EMAIL_NOT_VERIFIED") {
      serverBlock.value = "email";
      return;
    }
    if (apiErr.code === "NOT_FOUND" && hadConversation) {
      conversationId.value = null;
    }
    requestError.value = {
      error: apiErr,
      message: requestErrorMessage(apiErr, hadConversation),
      retryable:
        apiErr.code === "AI_UNAVAILABLE" ||
        apiErr.code === "NETWORK_ERROR" ||
        apiErr.code === "INTERNAL_ERROR" ||
        apiErr.code === "SERVICE_UNAVAILABLE",
    };
  }

  function applyEvent(assistant: ChatMessage, event: TaStreamEvent): void {
    switch (event.type) {
      case "meta":
        conversationId.value = event.conversationId;
        assistant.cacheHit = event.cacheHit;
        break;
      case "token":
        assistant.content += event.text;
        break;
      case "sources":
        assistant.sources = event.sources;
        break;
      case "done":
        assistant.status = "done";
        break;
      case "error":
        assistant.status = "error";
        assistant.errorCode = event.code;
        assistant.fallbackHint = event.fallbackHint;
        break;
    }
  }

  async function ask(text: string, level: TaHintLevel): Promise<void> {
    abort();
    requestError.value = null;
    const ctrl = new AbortController();
    controller = ctrl;

    const userMsg = pushMessage({ role: "user", content: text, hintLevel: level });
    const assistant = pushMessage({ role: "assistant", hintLevel: level, status: "streaming" });
    sending.value = true;

    let started = false;
    let canceled = false;
    try {
      const result = await streamTaChat(buildRequest(text, level), {
        signal: ctrl.signal,
        onEvent: (event) => {
          if (controller !== ctrl) return;
          started = true;
          applyEvent(assistant, event);
        },
      });
      if (!result.terminated && assistant.status === "streaming") {
        assistant.status = "error";
        assistant.errorCode = "AI_UNAVAILABLE";
      }
    } catch (err) {
      const apiErr = normalizeApiError(err);
      if (apiErr.code === "CANCELED") {
        canceled = true;
        if (assistant.status === "streaming") assistant.status = "aborted";
      } else if (started) {
        if (assistant.status === "streaming") {
          assistant.status = "error";
          assistant.errorCode = "AI_UNAVAILABLE";
        }
      } else {
        removeMessages([userMsg.localId, assistant.localId]);
        if (draft.value.trim() === "") draft.value = text;
        handlePrestreamError(apiErr);
      }
    } finally {
      // 멈추기(abort)는 controller를 먼저 비운다. 새 질문이 이미 시작됐으면 그쪽 상태를 건드리지 않는다.
      if (controller === ctrl) controller = null;
      if (controller === null) sending.value = false;
    }
    if (!canceled) void refreshUsage();
  }

  async function send(): Promise<void> {
    if (!canSend.value) return;
    const text = draft.value;
    draft.value = "";
    await ask(text, hintLevel.value);
  }

  /** 스트림 중 `AI_UNAVAILABLE`로 끝난 마지막 답을 같은 질문·단계로 다시 받는다. */
  async function retry(): Promise<void> {
    if (sending.value) return;
    const list = messages.value;
    const last = list[list.length - 1];
    const prev = list[list.length - 2];
    if (!last || !prev || last.role !== "assistant" || prev.role !== "user") return;
    const level = hintLevelOf(prev.hintLevel) ?? hintLevel.value;
    removeMessages([prev.localId, last.localId]);
    await ask(prev.content, level);
  }

  function reset(): void {
    abort();
    sending.value = false;
    historySeq++;
    historyLoading.value = false;
    messages.value = [];
    conversationId.value = null;
    requestError.value = null;
    historyError.value = null;
    contextSlug.value = options.experimentSlug();
  }

  async function loadConversation(id: string): Promise<void> {
    abort();
    const seq = ++historySeq;
    historyLoading.value = true;
    historyError.value = null;
    try {
      const conv = await getConversation(id);
      if (seq !== historySeq) return;
      conversationId.value = conv.conversation_id;
      contextSlug.value = conv.experiment_slug;
      messages.value = [];
      for (const item of conv.messages) {
        pushMessage({
          role: item.role === "user" ? "user" : "assistant",
          content: item.content,
          hintLevel: hintLevelOf(item.hint_level),
          cacheHit: item.cache_hit === true,
        });
      }
    } catch (err) {
      if (seq !== historySeq) return;
      const apiErr = normalizeApiError(err);
      if (apiErr.code === "CANCELED") return;
      if (apiErr.status === 401) serverBlock.value = "login";
      else if (apiErr.code === "GUEST_NOT_ALLOWED") serverBlock.value = "guest";
      historyError.value = apiErr;
    } finally {
      if (seq === historySeq) historyLoading.value = false;
    }
  }

  watch(
    () => options.experimentSlug(),
    (next, prev) => {
      if (next !== prev) reset();
    },
  );

  // 로그인·로그아웃·토큰 교체 시 서버가 알려 준 차단 상태를 풀고 사용량을 다시 읽는다.
  watch(
    () => auth.me?.id ?? null,
    () => {
      serverBlock.value = null;
      usage.value = null;
    },
  );

  watch(
    access,
    (next) => {
      if (next === "ok" || next === "email") void refreshUsage();
    },
    { immediate: true },
  );

  onBeforeUnmount(() => {
    abort();
    historySeq++;
  });

  return {
    messages,
    draft,
    draftLength,
    draftTooLong,
    hintLevel,
    conversationId,
    contextSlug,
    sending,
    requestError,
    access,
    usage,
    historyLoading,
    historyError,
    canSend,
    send,
    retry,
    abort,
    reset,
    loadConversation,
    refreshUsage,
  };
}

export type TaChatState = ReturnType<typeof useTaChat>;
