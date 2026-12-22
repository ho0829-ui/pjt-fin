<script setup lang="ts">
import { ref, watch } from "vue";

/**
 * 숫자 칸. 재생 중에는 장면마다 화면을 다시 그려 칸이 원래 값으로 덮이므로,
 * 입력을 마칠 때까지 친 글자를 따로 들고 보여 준다. 빈 칸은 NaN으로 알린다.
 */
const props = defineProps<{ value: number }>();
const emit = defineEmits<{ commit: [value: number] }>();

const draft = ref<string | null>(null);

function commit(event: Event): void {
  const raw = (event.target as HTMLInputElement).value;
  draft.value = null;
  emit("commit", raw.trim() === "" ? Number.NaN : Number(raw));
}

watch(
  () => props.value,
  () => (draft.value = null),
);
</script>

<template>
  <input
    type="number"
    :value="draft ?? (Number.isFinite(value) ? value : '')"
    @input="draft = ($event.target as HTMLInputElement).value"
    @change="commit"
    @blur="draft = null"
  />
</template>
