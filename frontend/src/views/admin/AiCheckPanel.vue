<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

import { runAiCheck, type AiCheck, type AiCheckItem, type AiMode } from "@/api/admin";
import { getAiUsage } from "@/api/assistant";
import { normalizeApiError, type ApiError } from "@/api/errors";
import Panel from "@/components/Panel.vue";
import { ErrorState, LoadingState } from "@/components/states";
import { formatKstDateTime } from "@/views/S22-lounge/loungeFormat";

import { CHECK_LABELS, describeCheck, formatLatency } from "./aiCheck";

const MODE_LABEL: Record<AiMode, string> = { mock: "목업", live: "실제 AI" };

/** 웹 서버가 아는 모드. 점검을 하지 않아도 읽을 수 있다. */
const webMode = ref<AiMode | null>(null);
const modeFailed = ref(false);
const result = ref<AiCheck | null>(null);
const checking = ref(false);
const checkError = ref<ApiError | null>(null);
let disposed = false;

const mismatch = computed(
  () => result.value !== null && webMode.value !== null && result.value.ai_mode !== webMode.value,
);

/** 점검에서 본 AI 서버의 모드가 웹 서버의 설정보다 정확하다. */
const usesMock = computed(() => (result.value?.ai_mode ?? webMode.value) === "mock");

function tagOf(item: AiCheckItem): { label: string; tag: string } {
  if (item.skipped) return { label: "건너뜀", tag: "" };
  return item.ok ? { label: "정상", tag: "tag--good" } : { label: "실패", tag: "tag--bad" };
}

async function loadMode(): Promise<void> {
  try {
    const usage = await getAiUsage();
    if (!disposed) webMode.value = usage.ai_mode;
  } catch {
    if (!disposed) modeFailed.value = true;
  }
}

async function check(): Promise<void> {
  if (checking.value) return;
  checking.value = true;
  checkError.value = null;
  result.value = null;
  try {
    const next = await runAiCheck();
    if (!disposed) result.value = next;
  } catch (err: unknown) {
    if (!disposed) checkError.value = normalizeApiError(err);
  } finally {
    checking.value = false;
  }
}

onMounted(() => void loadMode());
onBeforeUnmount(() => {
  disposed = true;
});
</script>

<template>
  <div class="d-flex flex-column gap-4">
    <Panel>
      <div class="d-flex flex-wrap align-items-center justify-content-between gap-3">
        <div>
          <p class="metric__label mb-0">지금 모드</p>
          <p class="metric__value mb-0" data-testid="a4-mode">
            {{ webMode ? MODE_LABEL[webMode] : modeFailed ? "확인하지 못했어요" : "확인 중…" }}
          </p>
          <p class="small text-ink-muted mb-0">웹 서버에 설정된 값이에요.</p>
        </div>
        <div class="d-flex flex-column gap-1 align-items-start align-items-sm-end">
          <button
            type="button"
            class="btn btn-light"
            :disabled="checking"
            data-testid="a4-check"
            @click="check"
          >
            {{ checking ? "점검하는 중…" : result || checkError ? "다시 점검하기" : "점검하기" }}
          </button>
          <span class="small text-ink-muted" data-testid="a4-cost">
            {{
              usesMock
                ? "AI 서버도 목업이면 가짜 응답으로 점검해요. 1분까지 걸려요."
                : "실제 AI를 최대 5번 불러요. 1분까지 걸려요."
            }}
          </span>
        </div>
      </div>
    </Panel>

    <div aria-live="polite">
      <Panel v-if="checking">
        <LoadingState label="AI 서버에 다섯 가지를 물어보는 중…" />
      </Panel>
      <Panel v-else-if="checkError" data-testid="a4-error">
        <ErrorState
          :error="checkError"
          :title="
            checkError.code === 'AI_UNAVAILABLE'
              ? 'AI 서버에 연결하지 못했어요'
              : '점검하지 못했어요'
          "
          @retry="check"
        />
      </Panel>
      <Panel v-else-if="result" as="section" aria-labelledby="a4-result-title">
        <div class="d-flex flex-wrap align-items-center gap-2 mb-2">
          <h3 id="a4-result-title" class="section-title">
            {{ result.ok ? "모두 정상이에요" : "문제가 있어요" }}
          </h3>
          <span class="text-ink-muted small">
            {{ formatKstDateTime(result.checked_at) }} · AI 서버 모드
            {{ MODE_LABEL[result.ai_mode] }}
          </span>
        </div>
        <p v-if="mismatch" class="tint-box px-3 py-2 mb-2" data-testid="a4-mismatch">
          웹 서버와 AI 서버의 모드가 달라요. 두 서버의 LLM_MODE를 같게 맞춰 주세요.
        </p>
        <p v-if="result.ai_mode === 'mock'" class="tint-box px-3 py-2 mb-2" data-testid="a4-mock">
          목업 모드라 실제 AI를 부르지 않고 가짜 응답으로 확인했어요.
        </p>
        <ul class="feed">
          <li v-for="item in result.checks" :key="item.name" :data-testid="`a4-item-${item.name}`">
            <div class="feed__row check-row">
              <span class="tag check-row__tag" :class="tagOf(item).tag">{{
                tagOf(item).label
              }}</span>
              <div class="feed__text">
                <span class="feed__title">{{ CHECK_LABELS[item.name] }}</span>
                <span class="small text-ink-muted">{{ describeCheck(item, result.ai_mode) }}</span>
              </div>
              <span class="text-ink-strong fw-semibold">{{ formatLatency(item.latency_ms) }}</span>
            </div>
          </li>
        </ul>
      </Panel>
    </div>
  </div>
</template>

<style scoped>
.check-row__tag {
  justify-content: center;
  min-width: 3.75rem;
}
</style>
