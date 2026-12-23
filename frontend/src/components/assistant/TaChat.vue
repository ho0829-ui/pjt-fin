<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";

import { TA_MESSAGE_MAX_CHARS } from "@/api/assistant";
import AiAccessNotice from "@/components/ai/AiAccessNotice.vue";
import AiModeBadge from "@/components/ai/AiModeBadge.vue";
import LoadingState from "@/components/states/LoadingState.vue";

import HintLevelPicker from "./HintLevelPicker.vue";
import TaMessageBubble from "./TaMessageBubble.vue";
import { useTaChat } from "./useTaChat";

/**
 * AI 조교 채팅 본체 (T2 단말기 화면 · S13 조교 패널 공용, F1311).
 * `POST /ta/chat` SSE 스트림, 힌트 3단계, 출처, 남은 횟수, 목업 배지, 대화 이어가기를 맡는다.
 */
const props = withDefaults(
  defineProps<{
    experimentSlug: string | null;
    simulatorState?: object | null;
    /** 처음에 불러올 대화 ID (`GET /ta/conversations/{id}`) */
    conversationId?: string | null;
    variant?: "panel" | "page";
    /**
     * 대화를 실험 slug별로 패널 밖에 둔다(S13 패널). 언마운트·다시 마운트해도 대화가 이어진다.
     * slug가 바뀌면 부모가 `:key`로 다시 만들어야 한다.
     */
    persist?: boolean;
  }>(),
  {
    simulatorState: null,
    conversationId: null,
    variant: "panel",
    persist: false,
  },
);

const emit = defineEmits<{
  /** 실제로 질문에 실리는 실험 slug(불러온 대화의 실험이 우선) */
  context: [slug: string | null];
}>();

const route = useRoute();

const chat = useTaChat({
  experimentSlug: () => props.experimentSlug,
  simulatorState: () => props.simulatorState,
  persist: props.persist,
  // T2 단말기: 없는 실험 slug면 일반 질문으로 바꾼다. S13 패널은 실험 맥락을 유지한다.
  generalFallback: props.variant === "page",
});

const {
  messages,
  draft,
  draftLength,
  draftTooLong,
  hintLevel,
  conversationId: activeConversationId,
  contextSlug,
  sending,
  requestError,
  access,
  usage,
  historyLoading,
  historyError,
  canSend,
} = chat;

const scrollerRef = ref<HTMLElement | null>(null);
const inputRef = ref<HTMLTextAreaElement | null>(null);
const inputId = `ta-input-${Math.random().toString(36).slice(2, 9)}`;
const counterId = `${inputId}-counter`;

const loginTo = computed(() => {
  const back = route?.fullPath;
  return back ? `/login?redirect=${encodeURIComponent(back)}` : "/login";
});

const accessReason = computed(() => {
  const value = access.value;
  return value === "login" || value === "guest" || value === "email" ? value : null;
});

const lastAssistantId = computed(() => {
  const last = messages.value[messages.value.length - 1];
  return last && last.role === "assistant" ? last.localId : null;
});

const unlimited = computed(() => usage.value?.unlimited === true);
const outOfQuestions = computed(
  () => usage.value !== null && !unlimited.value && usage.value.remaining <= 0,
);

/** 실험 화면 패널은 자리가 좁아 이만큼 길어졌을 때부터 글자 수를 보인다. */
const COUNTER_FROM = 1500;
/** 맨 아래에서 이 거리(px) 안이면 "맨 아래에 있음"으로 본다. */
const NEAR_BOTTOM_PX = 48;
/** 사용자가 맨 아래 근처에 있으면 true. 위로 올려 읽는 중이면 토큰이 와도 끌어내리지 않는다. */
let followBottom = true;
let lastScrollTop = 0;

function scrollToBottom(): void {
  const el = scrollerRef.value;
  if (!el) return;
  el.scrollTop = el.scrollHeight;
  lastScrollTop = el.scrollTop;
}

function onScroll(): void {
  const el = scrollerRef.value;
  if (!el) return;
  const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
  // 내용이 늘어나도 scrollTop은 그대로라, 위로 올린 경우에만 따라 내리기를 멈춘다.
  if (distance <= NEAR_BOTTOM_PX) followBottom = true;
  else if (el.scrollTop < lastScrollTop) followBottom = false;
  lastScrollTop = el.scrollTop;
}

/** 답이 끝나면 답의 첫 줄부터 보이게 한다. 다 보이는 짧은 답이면 맨 아래 그대로다. */
function showAnswerStart(): void {
  const el = scrollerRef.value;
  const answer = el?.querySelector<HTMLElement>(".ta-message-item:last-child");
  if (!el || !answer) return;
  const top = answer.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop;
  el.scrollTop = Math.min(el.scrollHeight - el.clientHeight, top - 4);
  lastScrollTop = el.scrollTop;
}

function showLatest(): void {
  if (messages.value.at(-1)?.status === "done") showAnswerStart();
  else scrollToBottom();
}

/** 새 질문을 보낼 때는 어디에 있든 맨 아래로 내린다. */
function forceFollowBottom(): void {
  followBottom = true;
  scrollToBottom();
}

// 새 메시지·토큰·끝난 뒤 출처/오류 안내가 붙을 때, 맨 아래 근처에 있으면 따라 내린다.
// 중간 오류의 "다시 시도" 버튼은 오류 안내보다 한 박자 늦게(`sending`이 false가 될 때) 나타난다.
watch(
  () => {
    const last = messages.value[messages.value.length - 1];
    return [
      messages.value.length,
      last?.content.length ?? 0,
      last?.status,
      last?.sources.length,
      sending.value,
    ];
  },
  async () => {
    await nextTick();
    if (followBottom) showLatest();
  },
);

watch(contextSlug, (slug) => emit("context", slug), { immediate: true });

async function onSubmit(): Promise<void> {
  forceFollowBottom();
  await chat.send();
  await nextTick();
  inputRef.value?.focus();
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) {
    return;
  }
  event.preventDefault();
  void onSubmit();
}

function onRetry(): void {
  forceFollowBottom();
  void chat.retry();
}

function startNewConversation(): void {
  chat.reset();
  void nextTick(() => inputRef.value?.focus());
}

onMounted(() => {
  if (props.conversationId) void chat.loadConversation(props.conversationId);
  // 다시 마운트된 패널(보관된 대화)은 마지막 답부터 보이게 한다.
  else if (messages.value.length > 0) void nextTick(showLatest);
});

defineExpose({ chat });
</script>

<template>
  <div class="ta-chat d-flex flex-column gap-2" :class="`ta-chat-${variant}`" data-testid="ta-chat">
    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 small">
      <div class="d-flex flex-wrap align-items-center gap-2">
        <AiModeBadge :ai-mode="usage?.ai_mode ?? null" />
        <span
          v-if="usage && access === 'ok'"
          class="text-ink-muted"
          :class="{ 'text-ink-strong fw-semibold': outOfQuestions }"
          data-testid="ta-usage"
        >
          {{
            unlimited
              ? "질문 수 제한 없음"
              : `오늘 남은 질문 ${usage.remaining} / ${usage.daily_limit}`
          }}
        </span>
      </div>
      <button
        v-if="access === 'ok'"
        type="button"
        class="btn btn-sm btn-outline-light"
        :disabled="messages.length === 0 && activeConversationId === null && !requestError"
        data-testid="ta-new-conversation"
        @click="startNewConversation"
      >
        새 대화
      </button>
    </div>

    <LoadingState v-if="access === 'pending'" label="로그인 상태를 확인하고 있어요…" />

    <div v-else-if="accessReason" class="ta-notice" data-testid="ta-access-notice">
      <AiAccessNotice :reason="accessReason" :login-to="loginTo" />
    </div>

    <template v-else>
      <!-- 안내는 라이브 영역 밖에 둬서 두 번 읽히지 않게 한다. -->
      <LoadingState v-if="historyLoading" label="대화 기록을 불러오는 중…" />
      <div
        v-else-if="historyError"
        role="alert"
        class="small text-ink-muted p-2"
        data-testid="ta-history-error"
      >
        {{
          historyError.code === "NOT_FOUND"
            ? "대화 기록을 찾을 수 없어요. 새 대화로 질문할 수 있어요."
            : "대화 기록을 불러오지 못했어요. 새 대화로 질문할 수 있어요."
        }}
      </div>

      <!-- 답변 중·기록을 불러오는 중에는 aria-busy로 한꺼번에 읽히지 않게 한다. -->
      <div
        ref="scrollerRef"
        class="ta-messages d-flex flex-column gap-2"
        aria-live="polite"
        :aria-busy="sending || historyLoading ? 'true' : 'false'"
        aria-label="조교 대화"
        tabindex="0"
        data-testid="ta-messages"
        @scroll.passive="onScroll"
      >
        <div
          v-if="!historyLoading && messages.length === 0"
          class="ta-empty small text-ink-muted p-2"
          data-testid="ta-empty"
        >
          <p class="mb-1 text-ink">
            {{
              contextSlug
                ? "지금 보고 있는 실험에 대해 물어보세요."
                : "CS 개념이 헷갈리면 무엇이든 물어보세요."
            }}
          </p>
          <p class="mb-0">힌트 단계를 고르면 조교가 되묻기 → 개념 힌트 → 정답 순서로 도와줘요.</p>
        </div>

        <TaMessageBubble
          v-for="message in messages"
          :key="message.localId"
          class="ta-message-item"
          :message="message"
          :can-retry="message.localId === lastAssistantId && !sending"
          @retry="onRetry"
        />
      </div>

      <div
        v-if="requestError"
        role="alert"
        class="ta-request-error small p-2 d-flex flex-wrap align-items-center justify-content-between gap-2"
        data-testid="ta-request-error"
      >
        <span>{{ requestError.message }}</span>
        <button
          v-if="requestError.retryable"
          type="button"
          class="btn btn-sm btn-outline-light"
          :disabled="!canSend"
          data-testid="ta-request-retry"
          @click="onSubmit"
        >
          다시 시도
        </button>
      </div>

      <p v-if="outOfQuestions" class="small text-ink-muted mb-0" data-testid="ta-out-of-questions">
        오늘 질문 한도를 다 썼어요. 질문하면 기본 힌트만 보여 드려요.
      </p>

      <HintLevelPicker v-model="hintLevel" :disabled="sending" />

      <form
        :class="variant === 'page' ? 'ta-composer' : 'ta-form'"
        data-testid="ta-form"
        @submit.prevent="onSubmit"
      >
        <label :for="inputId" class="visually-hidden">조교에게 질문</label>
        <textarea
          :id="inputId"
          ref="inputRef"
          v-model="draft"
          class="form-control ta-input"
          :rows="variant === 'page' ? 1 : 2"
          :placeholder="
            variant === 'page' ? '질문을 입력하세요' : '질문을 입력하세요 (Enter로 보내기)'
          "
          :aria-invalid="draftTooLong ? 'true' : 'false'"
          :aria-describedby="counterId"
          :disabled="historyLoading"
          data-testid="ta-input"
          @keydown="onKeydown"
        />
        <div class="ta-composer-bar d-flex align-items-center justify-content-between gap-2">
          <span
            :id="counterId"
            class="small font-mono"
            :class="
              draftTooLong
                ? 'text-ink-strong fw-semibold'
                : ['text-ink-subtle', { 'ta-counter-idle': draftLength < COUNTER_FROM }]
            "
            data-testid="ta-counter"
          >
            {{ draftLength }} / {{ TA_MESSAGE_MAX_CHARS }}
            <span v-if="draftTooLong"> · 2000자 이하로 줄여 주세요</span>
          </span>
          <div class="d-flex gap-2">
            <button
              v-if="sending"
              type="button"
              class="btn btn-sm btn-outline-light"
              data-testid="ta-stop"
              @click="chat.abort"
            >
              멈추기
            </button>
            <button
              type="submit"
              class="btn btn-sm btn-light ta-send"
              :disabled="!canSend"
              data-testid="ta-send"
            >
              <svg v-if="variant === 'page'" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 19V5M5.500 11.500 12 5l6.500 6.500" />
              </svg>
              <span :class="{ 'visually-hidden': variant === 'page' }">
                {{ sending ? "답변 중…" : "보내기" }}
              </span>
            </button>
          </div>
        </div>
      </form>
    </template>
  </div>
</template>

<style scoped>
.ta-chat {
  min-height: 0;
}

.ta-messages {
  flex: 1 1 auto;
  min-height: 8rem;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0.25rem;
  margin: 0 -0.25rem;
}

.ta-messages:focus-visible {
  outline: 2px solid var(--color-line);
  outline-offset: 2px;
}

.ta-request-error,
.ta-notice {
  background-color: var(--fill);
  border-radius: 1rem;
}

.ta-input {
  resize: vertical;
  min-height: 3.25rem;
  max-height: 10rem;
  background-color: var(--fill);
  color: var(--color-ink-strong);
}

.ta-input::placeholder {
  color: var(--color-ink-subtle);
}

/* 실험 화면 패널: 보내기 단추를 입력 칸 옆에 두어 대화가 보이는 자리를 넓힌다. */
.ta-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 0.25rem 0.5rem;
  align-items: end;
}

.ta-form .ta-composer-bar {
  display: contents !important;
}

.ta-form [data-testid="ta-counter"] {
  grid-column: 1 / -1;
  order: 1;
}

.ta-form .ta-counter-idle {
  display: none;
}

.ta-chat-page {
  flex: 1 1 auto;
}

/* 단말기(T2): iOS 메시지 앱의 말풍선과 입력 칸 */
.ta-chat-page .ta-empty {
  margin: auto;
  text-align: center;
  word-break: keep-all;
}

.ta-chat-page :deep(.ta-bubble) {
  max-width: 85%;
  padding: 0.55rem 0.85rem;
  border: 0;
  border-radius: 1.2rem;
}

.ta-chat-page :deep(.ta-bubble-assistant) {
  align-self: flex-start !important;
  background-color: var(--ios-fill);
  border-bottom-left-radius: 0.35rem;
}

.ta-chat-page :deep(.ta-bubble-user) {
  background-color: var(--ios-tint-fill);
  border-bottom-right-radius: 0.35rem;
}

.ta-chat-page :deep(.ta-bubble-user .ta-plain),
.ta-chat-page :deep(.ta-bubble-user .ta-bubble-meta) {
  color: var(--ios-on-tint);
}

.ta-composer {
  position: relative;
}

.ta-composer .ta-input {
  min-height: 2.75rem;
  max-height: 7rem;
  padding: 0.6rem 3.25rem 0.6rem 1rem;
  resize: none;
  background-color: var(--color-card);
  border-color: var(--color-line);
  border-radius: 1.4rem;
  field-sizing: content;
}

.ta-composer-bar {
  min-height: 1.4rem;
  padding-left: 1rem;
}

/* 누르는 칸은 44px이고 보이는 동그라미만 작다. */
.ta-composer .ta-send {
  position: absolute;
  top: 0;
  right: 0;
  padding: 0;
  background: none;
}

.ta-send svg {
  width: 1.9rem;
  height: 1.9rem;
  padding: 0.35rem;
  color: var(--ios-on-tint);
  fill: none;
  stroke: currentcolor;
  stroke-width: 2.8;
  stroke-linecap: round;
  stroke-linejoin: round;
  background-color: var(--ios-tint-fill);
  border-radius: 50%;
}

.ta-send:disabled svg {
  color: var(--ios-label-2);
  background-color: var(--ios-fill);
}
</style>
