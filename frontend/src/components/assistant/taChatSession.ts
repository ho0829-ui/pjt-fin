import { computed, effectScope, ref, watch, type Ref } from "vue";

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

export interface TaChatSessionOptions {
  experimentSlug: () => string | null;
  /**
   * 실험 404(없거나 draft인 slug)이면 실험 맥락을 빼고 일반 질문으로 바꾼다(T2 단말기).
   * false면 "이 실험을 찾을 수 없어요" 안내만 한다(S13 패널).
   */
  generalFallback?: boolean;
}

export function countChars(text: string): number {
  return Array.from(text).length;
}

function hintLevelOf(value: unknown): TaHintLevel | null {
  return value === 1 || value === 2 || value === 3 ? value : null;
}

export type NotFoundKind = "experiment" | "conversation";

/**
 * 스트림 전 404가 실험 때문인지 대화 때문인지 가린다.
 * 서버는 실험을 먼저 검사하므로(06-ai §4) 둘 다 보냈으면 메시지로 구분하고, 모르면 실험으로 본다.
 */
export function notFoundKind(error: ApiError, request: TaChatRequest): NotFoundKind {
  if (request.experiment_slug === null) return "conversation";
  if (request.conversation_id === null) return "experiment";
  return error.message.includes("대화") ? "conversation" : "experiment";
}

function requestErrorMessage(error: ApiError, notFound: NotFoundKind | null): string {
  switch (error.code) {
    case "RATE_LIMITED":
      return error.retryAfter != null
        ? `질문이 너무 잦아요. ${error.retryAfter}초 뒤에 다시 보내 주세요.`
        : "질문이 너무 잦아요. 잠시 뒤에 다시 보내 주세요.";
    case "AI_UNAVAILABLE":
      return "지금 조교에 연결할 수 없어요. 잠시 뒤 다시 시도해 주세요.";
    case "NOT_FOUND":
      return notFound === "conversation"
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

/** 일반 질문으로 바꿨을 때의 안내(T2) */
export const GENERAL_FALLBACK_MESSAGE =
  "실험을 찾을 수 없어 일반 질문으로 바꿨어요. 다시 보내 주세요.";

/**
 * 조교 대화 하나의 상태와 동작. 컴포넌트 수명과 무관하게 살아 있고 `dispose()`로 끝낸다.
 * - 컴포넌트 안에서만 쓰면(T2) 언마운트 때 `dispose()`한다.
 * - S13 패널은 `stores/taConversation`에 실험 slug별로 두고 다시 마운트할 때 꺼내 쓴다.
 */
export function createTaChatSession(options: TaChatSessionOptions) {
  const auth = useAuthStore();
  const scope = effectScope(true);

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
  let disposed = false;
  /** 지금 마운트된 화면의 시뮬레이터 상태. 패널이 없으면 null. */
  let simulatorStateGetter: (() => unknown) | null = null;
  /** 실험 404로 맥락을 뺀 slug. "새 대화"를 눌러도 다시 붙이지 않는다. */
  let droppedSlug: string | null = null;
  /** 대화를 시작한 사용자. 다른 사용자로 바뀌거나 로그아웃하면 대화를 지운다. */
  let ownerId: number | null = auth.me?.id ?? null;

  const { access, draftLength, draftTooLong, canSend } = scope.run(() => {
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
    return { access, draftLength, draftTooLong, canSend };
  })!;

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
    if (disposed) return;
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
    const state = simulatorStateGetter?.();
    if (state != null && isStateWithinByteLimit(state)) {
      body.simulator_state = state;
    }
    return body;
  }

  function handlePrestreamError(apiErr: ApiError, request: TaChatRequest): void {
    if (apiErr.status === 401) {
      // 갱신 뒤 다시 보낸 요청도 401이면 세션이 이미 무효다. 화면 전체가 로그아웃 상태가 되게 지운다.
      auth.clear();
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
    let notFound: NotFoundKind | null = null;
    let message: string | null = null;
    if (apiErr.code === "NOT_FOUND") {
      notFound = notFoundKind(apiErr, request);
      if (notFound === "conversation") {
        conversationId.value = null;
      } else if (options.generalFallback) {
        // 없는(또는 draft) 실험: 맥락을 빼고 일반 질문으로 바꾼다. 그 실험의 대화도 이어 갈 수 없다.
        droppedSlug = request.experiment_slug;
        contextSlug.value = null;
        conversationId.value = null;
        message = GENERAL_FALLBACK_MESSAGE;
      }
    }
    requestError.value = {
      error: apiErr,
      message: message ?? requestErrorMessage(apiErr, notFound),
      retryable:
        message !== null ||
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
    if (disposed) return;
    abort();
    requestError.value = null;
    const ctrl = new AbortController();
    controller = ctrl;

    const userMsg = pushMessage({ role: "user", content: text, hintLevel: level });
    const assistant = pushMessage({ role: "assistant", hintLevel: level, status: "streaming" });
    sending.value = true;

    const request = buildRequest(text, level);
    let started = false;
    let canceled = false;
    try {
      const result = await streamTaChat(request, {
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
        handlePrestreamError(apiErr, request);
      }
    } finally {
      // 멈추기(abort)는 controller를 먼저 비운다. 새 질문이 이미 시작됐으면 그쪽 상태를 건드리지 않는다.
      if (controller === ctrl) controller = null;
      if (controller === null) sending.value = false;
    }
    // 스트림이 시작된 뒤(meta 수신) 멈췄으면 서버가 횟수를 돌려주지 않으므로(06-ai §4) 다시 읽는다.
    if (!canceled || started) void refreshUsage();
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
    const slug = options.experimentSlug();
    contextSlug.value = slug !== null && slug === droppedSlug ? null : slug;
  }

  /** 로그아웃·사용자 변경: 입력과 힌트 단계까지 처음 상태로 돌린다. */
  function clearAll(): void {
    droppedSlug = null;
    reset();
    draft.value = "";
    hintLevel.value = 1;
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
      if (apiErr.status === 401) {
        auth.clear();
        serverBlock.value = "login";
      } else if (apiErr.code === "GUEST_NOT_ALLOWED") serverBlock.value = "guest";
      historyError.value = apiErr;
    } finally {
      if (seq === historySeq) historyLoading.value = false;
    }
  }

  /** 지금 마운트된 화면의 시뮬레이터 상태를 질문에 싣는다. */
  function attachSimulatorState(getter: (() => unknown) | undefined): void {
    simulatorStateGetter = getter ?? null;
  }

  function detachSimulatorState(getter: (() => unknown) | undefined): void {
    if (simulatorStateGetter === (getter ?? null)) simulatorStateGetter = null;
  }

  /** 진행 중 스트림·기록 불러오기를 끊고 감시를 멈춘다. 이후에는 쓰지 않는다. */
  function dispose(): void {
    if (disposed) return;
    disposed = true;
    abort();
    historySeq++;
    scope.stop();
  }

  scope.run(() => {
    watch(
      () => options.experimentSlug(),
      (next, prev) => {
        if (next !== prev) reset();
      },
    );

    // 로그인·로그아웃·토큰 교체 시 서버가 알려 준 차단 상태를 풀고 사용량을 다시 읽는다.
    // 다른 사용자로 바뀌거나 로그아웃하면 이전 사용자의 대화를 지운다(토큰 갱신은 같은 ID라 유지).
    watch(
      () => auth.me?.id ?? null,
      (id) => {
        serverBlock.value = null;
        usage.value = null;
        if (id !== ownerId) {
          if (ownerId !== null) clearAll();
          ownerId = id;
        }
      },
    );

    watch(
      access,
      (next) => {
        if (next === "ok" || next === "email") void refreshUsage();
      },
      { immediate: true },
    );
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
    attachSimulatorState,
    detachSimulatorState,
    dispose,
  };
}

export type TaChatState = ReturnType<typeof createTaChatSession>;
