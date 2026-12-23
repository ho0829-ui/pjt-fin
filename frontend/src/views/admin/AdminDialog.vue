<script setup lang="ts">
import { ref, useId } from "vue";

/** 되돌릴 수 없는 일을 하기 전에 한 번 묻는 창. 보내는 중에는 닫히지 않는다. */
const props = withDefaults(
  defineProps<{
    title: string;
    confirmLabel: string;
    busy?: boolean;
    /** 보내지 못한 이유. 창을 닫지 않고 그 자리에 보인다. */
    error?: string | null;
    confirmDisabled?: boolean;
  }>(),
  { busy: false, error: null, confirmDisabled: false },
);

const emit = defineEmits<{ confirm: []; closed: [] }>();

const dialog = ref<HTMLDialogElement | null>(null);
const titleId = useId();

function open(): void {
  if (dialog.value && !dialog.value.open) dialog.value.showModal();
}

function close(): void {
  dialog.value?.close();
}

function requestClose(): void {
  if (!props.busy) close();
}

function onCancel(event: Event): void {
  if (props.busy) event.preventDefault();
}

defineExpose({ open, close });
</script>

<template>
  <dialog
    ref="dialog"
    class="admin-dialog"
    :aria-labelledby="titleId"
    data-testid="admin-dialog"
    @cancel="onCancel"
    @close="emit('closed')"
    @click.self="requestClose"
  >
    <form class="p-4" novalidate @submit.prevent="emit('confirm')">
      <h2 :id="titleId" class="h5 text-ink-strong mb-3">{{ title }}</h2>
      <slot />
      <p v-if="error" class="text-danger mt-3 mb-0" role="alert" data-testid="admin-dialog-error">
        {{ error }}
      </p>
      <div class="d-flex flex-wrap justify-content-end gap-2 mt-4">
        <button
          type="button"
          class="btn btn-outline-light"
          :disabled="busy"
          data-testid="admin-dialog-cancel"
          @click="requestClose"
        >
          취소
        </button>
        <button
          type="submit"
          class="btn btn-light"
          :disabled="busy || confirmDisabled"
          data-testid="admin-dialog-confirm"
        >
          {{ busy ? "보내는 중…" : confirmLabel }}
        </button>
      </div>
    </form>
  </dialog>
</template>

<style scoped>
.admin-dialog {
  width: min(30rem, calc(100vw - 2rem));
  max-height: calc(100dvh - 2rem);
  padding: 0;
  overflow-y: auto;
  color: var(--color-ink);
  word-break: keep-all;
  overflow-wrap: anywhere;
  background-color: var(--color-card);
  border: 0;
  border-radius: 1.5rem;
  box-shadow: 0 24px 64px color-mix(in srgb, black 35%, transparent);
}

.admin-dialog::backdrop {
  background-color: black;
  opacity: 0.55;
}
</style>
