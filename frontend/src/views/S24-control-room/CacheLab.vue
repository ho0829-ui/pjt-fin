<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref } from "vue";

import { turnCacheOff, turnCacheOn, type CacheToggleState } from "@/api/controlRoom";
import { normalizeApiError, type ApiError } from "@/api/errors";
import Panel from "@/components/Panel.vue";

import { formatDuration } from "./metricFormat";
import { PROBE_TOTAL, runProbe } from "./probe";

const props = defineProps<{
  /** null이면 서버가 캐시 상태를 읽지 못했다. */
  cacheEnabled: boolean | null;
  /** 저절로 켜지기까지 남은 초 */
  offLeftSec: number | null;
  /** 관리자이고 시연 환경일 때만 true */
  canToggle: boolean;
  /** 지표를 바로 다시 읽는다. */
  refresh: () => Promise<void>;
}>();

const emit = defineEmits<{ toggled: [state: CacheToggleState] }>();

const DURATIONS = [10, 30, 60, 120] as const;
/** 이보다 작은 차이는 측정할 때마다 뒤집힐 수 있어 차이로 보지 않는다. */
const CLEAR_RATIO = 1.2;

const duration = ref<number>(60);
const toggling = ref(false);
const toggleError = ref("");

const sent = ref<number | null>(null);
const probing = computed(() => sent.value !== null);
const probeNote = ref(`${PROBE_TOTAL}번을 보내 걸린 시간의 가운데 값을 보여 줘요.`);
/** 켰을 때와 껐을 때의 마지막 중앙값(ms) */
const results = ref<{ on: number | null; off: number | null }>({ on: null, off: null });

const isOff = computed(() => props.cacheEnabled === false);
const showOffResult = computed(() => props.canToggle || isOff.value || results.value.off !== null);

const comparison = computed(() => {
  const { on, off } = results.value;
  if (on === null || off === null) return "";
  const ratio = off / on;
  if (ratio >= CLEAR_RATIO) return `캐시를 끄니 ${ratio.toFixed(1)}배 걸렸어요.`;
  if (ratio <= 1 / CLEAR_RATIO) return "이번에는 캐시를 껐을 때가 더 빨랐어요.";
  return "이번에는 차이가 거의 없어요.";
});

function toggleErrorText(error: ApiError): string {
  switch (error.code) {
    case "AUTH_REQUIRED":
    case "AUTH_TOKEN_EXPIRED":
      return "로그인이 풀렸어요. 다시 로그인해 주세요.";
    case "FORBIDDEN":
      return error.details.reason === "demo_only"
        ? "시연 환경에서만 캐시를 끌 수 있어요."
        : "관리자만 캐시를 끌 수 있어요.";
    case "RATE_LIMITED":
      return "너무 자주 눌렀어요. 잠시 후 다시 눌러 주세요.";
    case "NETWORK_ERROR":
      return "서버에 연결하지 못했어요. 잠시 후 다시 눌러 주세요.";
    default:
      return "캐시를 바꾸지 못했어요. 잠시 후 다시 눌러 주세요.";
  }
}

async function toggle(): Promise<void> {
  // 재는 도중에 바꾸면 결과가 섞인다.
  if (toggling.value || probing.value) return;
  toggling.value = true;
  toggleError.value = "";
  try {
    emit("toggled", isOff.value ? await turnCacheOn() : await turnCacheOff(duration.value));
  } catch (err: unknown) {
    toggleError.value = toggleErrorText(normalizeApiError(err));
  } finally {
    toggling.value = false;
  }
  void props.refresh();
}

const abort = new AbortController();
onBeforeUnmount(() => abort.abort());

async function probe(): Promise<void> {
  if (probing.value || toggling.value) return;
  const before = props.cacheEnabled;
  sent.value = 0;
  const { medianMs, failed } = await runProbe((done) => (sent.value = done), abort.signal);
  if (abort.signal.aborted) return;
  await props.refresh();
  // 새로 읽은 캐시 상태가 props에 닿을 때까지 기다린다.
  await nextTick();
  if (abort.signal.aborted) return;
  sent.value = null;

  if (medianMs === null) {
    probeNote.value = "응답을 하나도 받지 못했어요. 잠시 후 다시 보내 주세요.";
    return;
  }
  const note = `${PROBE_TOTAL}번의 중앙값은 ${formatDuration(medianMs)}예요.`;
  const failedNote = failed > 0 ? ` ${failed}번은 실패해서 뺐어요.` : "";
  if (before === null || before !== props.cacheEnabled) {
    const reason = before === null ? "캐시 상태를 몰라" : "보내는 동안 캐시가 바뀌어";
    probeNote.value = `${note}${failedNote} ${reason} 비교에는 넣지 않았어요.`;
    return;
  }
  results.value = { ...results.value, [before ? "on" : "off"]: medianMs };
  probeNote.value = `${note}${failedNote}`;
}
</script>

<template>
  <Panel as="section" class="lab" aria-labelledby="s24-lab-title">
    <div class="lab__intro">
      <h2 id="s24-lab-title" class="section-title">캐시가 얼마나 빠르게 해 줄까요?</h2>
      <p class="small text-ink-muted mb-0">
        자주 보는 화면의 응답을 저장해 뒀다가 바로 돌려주는 것이 캐시예요. 요청을 보내 응답 시간을
        재 보세요.
      </p>
    </div>

    <div class="lab__actions">
      <button
        type="button"
        class="btn btn-light"
        :aria-disabled="probing || toggling ? 'true' : undefined"
        data-testid="s24-probe"
        @click="probe"
      >
        {{ probing ? `보내는 중 ${sent}/${PROBE_TOTAL}` : "요청 보내 보기" }}
      </button>

      <div v-if="canToggle" class="lab__toggle" data-testid="s24-toggle-area">
        <div v-if="!isOff" class="segment" role="group" aria-label="캐시를 끌 시간">
          <button
            v-for="seconds in DURATIONS"
            :key="seconds"
            type="button"
            :class="{ 'is-active': duration === seconds }"
            :aria-pressed="duration === seconds"
            @click="duration = seconds"
          >
            {{ seconds }}초
          </button>
        </div>
        <button
          type="button"
          class="btn btn-outline-light text-nowrap"
          :aria-disabled="toggling || probing ? 'true' : undefined"
          data-testid="s24-toggle"
          @click="toggle"
        >
          {{ isOff ? "캐시 다시 켜기" : "캐시 끄기" }}
        </button>
      </div>
    </div>

    <p v-if="toggleError" class="alert alert-danger small mb-0" role="alert">{{ toggleError }}</p>
    <p v-if="isOff" class="lab__off mb-0" data-testid="s24-countdown">
      <span class="lab__swatch" aria-hidden="true" />
      <span>
        캐시를 껐어요.
        <template v-if="offLeftSec !== null">
          <strong>{{ offLeftSec }}초</strong> 뒤에 저절로 켜져요.
        </template>
      </span>
    </p>

    <dl class="metric-grid mb-0">
      <div class="metric soft-box" data-testid="s24-result-on">
        <dt class="metric__label">캐시를 켰을 때</dt>
        <dd class="metric__value mb-0" :class="{ 'is-empty': results.on === null }">
          {{ results.on === null ? "아직 안 쟀어요" : formatDuration(results.on) }}
        </dd>
      </div>
      <div v-if="showOffResult" class="metric soft-box" data-testid="s24-result-off">
        <dt class="metric__label">캐시를 껐을 때</dt>
        <dd class="metric__value mb-0" :class="{ 'is-empty': results.off === null }">
          {{ results.off === null ? "아직 안 쟀어요" : formatDuration(results.off) }}
        </dd>
      </div>
    </dl>
    <p class="small mb-0" role="status" data-testid="s24-probe-note">
      <template v-if="!probing">
        <strong v-if="comparison">{{ comparison }}</strong>
        {{ probeNote }}
      </template>
      <template v-else>요청을 보내고 있어요.</template>
    </p>
  </Panel>
</template>

<style scoped>
.lab {
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.lab__intro {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  word-break: keep-all;
}

.lab__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  align-items: center;
  justify-content: space-between;
}

.lab__toggle {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  align-items: center;
}

.btn[aria-disabled="true"] {
  cursor: progress;
  opacity: 0.65;
}

.lab__off {
  display: flex;
  gap: 0.625rem;
  align-items: center;
}

.lab__swatch {
  flex-shrink: 0;
  width: 1.25rem;
  height: 1.25rem;
  border-radius: 0.375rem;
}

.is-empty {
  color: var(--color-ink-muted);
  font-size: 1rem;
  font-weight: 600;
  line-height: 2.4375rem;
}
</style>
