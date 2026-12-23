<script setup lang="ts">
import { onBeforeUnmount, ref, useId, watch } from "vue";
import { RouterLink, useRouter } from "vue-router";

import { homePrompt } from "./homePrompt";

/** 캠퍼스 지도(홈)로 가는 버튼. 하던 일이 있는 화면에서는 한 번 묻고, 없으면 바로 간다. */
const props = defineProps<{
  /** 나가면 지금까지 한 내용이 어떻게 되는지 알려 주는 문장. 없으면 묻지 않는다. */
  message?: string;
  /** 지금 있는 건물 색(CSS 값) */
  accent?: string;
}>();

const router = useRouter();
const dialog = ref<HTMLDialogElement | null>(null);
const titleId = useId();
const messageId = useId();

function ask(): void {
  dialog.value?.showModal();
}

// 상단 로고도 이 화면에서는 같은 창으로 묻게 한다.
watch(
  () => Boolean(props.message),
  (asks) => {
    if (asks) homePrompt.value = ask;
    else if (homePrompt.value === ask) homePrompt.value = null;
  },
  { immediate: true },
);
onBeforeUnmount(() => {
  if (homePrompt.value === ask) homePrompt.value = null;
});

function close(): void {
  dialog.value?.close();
}

function goHome(): void {
  close();
  void router.push("/campus");
}

/** 창 바깥(어두운 배경)을 누르면 닫는다. 안쪽 여백은 내용 상자가 채우므로 배경만 dialog 자신이다. */
function handleBackdrop(ev: MouseEvent): void {
  if (ev.target === dialog.value) close();
}
</script>

<template>
  <component
    :is="message ? 'button' : RouterLink"
    v-bind="message ? { type: 'button' } : { to: '/campus' }"
    class="btn btn-outline-light btn-sm home-button"
    :class="{ 'home-button--accent': accent }"
    :style="accent ? { '--home-accent': accent } : undefined"
    data-testid="home-button"
    @click="message && ask()"
  >
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M2 7.5 8 2.5l6 5M3.8 6.5v7h8.4v-7M6.6 13.5V9.8h2.8v3.7"
        stroke="currentColor"
        stroke-width="1.4"
        stroke-linecap="round"
        stroke-linejoin="round"
      />
    </svg>
    홈
  </component>
  <dialog
    v-if="message"
    ref="dialog"
    class="home-dialog"
    :aria-labelledby="titleId"
    :aria-describedby="messageId"
    :style="accent ? { '--home-accent': accent } : undefined"
    data-testid="home-dialog"
    @click="handleBackdrop"
  >
    <div class="p-4">
      <h2 :id="titleId" class="h5 text-ink-strong mb-2">홈으로 돌아갈까요?</h2>
      <p :id="messageId" class="text-ink mb-4">{{ message }}</p>
      <div class="d-flex flex-wrap justify-content-end gap-2">
        <button
          type="button"
          class="btn btn-outline-light"
          autofocus
          data-testid="home-dialog-cancel"
          @click="close"
        >
          계속하기
        </button>
        <button
          type="button"
          class="btn btn-light home-dialog__confirm"
          data-testid="home-dialog-confirm"
          @click="goHome"
        >
          홈으로 돌아가기
        </button>
      </div>
    </div>
  </dialog>
</template>

<style scoped>
.home-button {
  gap: 0.375rem;
}

/* 건물 색을 옅게 깔고 아이콘과 글자도 같은 색으로 맞춘다. */
.home-button--accent {
  --bs-btn-color: color-mix(
    in srgb,
    var(--home-accent) var(--accent-text-mix),
    var(--color-ink-strong)
  );
  --bs-btn-bg: color-mix(in srgb, var(--home-accent) 18%, var(--color-card));
  --bs-btn-hover-color: var(--bs-btn-color);
  --bs-btn-hover-bg: color-mix(in srgb, var(--home-accent) 28%, var(--color-card));
  --bs-btn-active-color: var(--bs-btn-color);
  --bs-btn-active-bg: color-mix(in srgb, var(--home-accent) 36%, var(--color-card));
}

.home-dialog__confirm {
  --btn-accent: var(--home-accent, var(--accent));
}

.home-dialog {
  width: min(26rem, calc(100vw - 2rem));
  padding: 0;
  word-break: keep-all;
  color: var(--color-ink);
  background-color: var(--color-card);
  border: 0;
  border-radius: 1.5rem;
  box-shadow: 0 24px 64px color-mix(in srgb, black 35%, transparent);
}

.home-dialog::backdrop {
  background-color: black;
  opacity: 0.55;
}
</style>
