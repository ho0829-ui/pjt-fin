<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { RouterLink } from "vue-router";

import {
  getContentSyncStatus,
  startContentSync,
  type AiMode,
  type ContentSyncStatus,
} from "@/api/admin";
import { getAiUsage } from "@/api/assistant";
import { normalizeApiError, type ApiError } from "@/api/errors";
import Panel from "@/components/Panel.vue";
import { ErrorState, LoadingState } from "@/components/states";
import { formatKstDateTime } from "@/views/S22-lounge/loungeFormat";

import AdminDialog from "./AdminDialog.vue";
import { describeAdminError } from "./adminErrors";
import {
  describeFailure,
  describeOutcome,
  lastResultTag,
  POLL_INTERVAL_MS,
  POLL_LIMIT_MS,
} from "./contentSync";

const status = ref<ContentSyncStatus | null>(null);
const loading = ref(true);
const loadError = ref<ApiError | null>(null);

/** 끝나기를 기다리는 중이면 true. 몇 초마다 상태를 다시 읽는다. */
const watching = ref(false);
const pollFailed = ref(false);
const stalled = ref(false);
const message = ref<string | null>(null);

const dialog = ref<InstanceType<typeof AdminDialog> | null>(null);
const mode = ref<AiMode | null>(null);
const modeError = ref<string | null>(null);
const understood = ref(false);
const starting = ref(false);
const startError = ref<string | null>(null);

let myMessageId: string | null = null;
let timer: ReturnType<typeof setTimeout> | null = null;
let watchUntil = 0;
let modeSeq = 0;
let disposed = false;

const last = computed(() => status.value?.last_result ?? null);
const lastTag = computed(() => (status.value ? lastResultTag(status.value) : null));
const failures = computed(() => status.value?.recent_failures ?? []);

async function load(): Promise<void> {
  loading.value = true;
  loadError.value = null;
  try {
    const next = await getContentSyncStatus();
    if (disposed) return;
    status.value = next;
    if (next.pending > 0) startWatching();
  } catch (err: unknown) {
    if (!disposed) loadError.value = normalizeApiError(err);
  } finally {
    if (!disposed) loading.value = false;
  }
}

function startWatching(): void {
  if (timer) clearTimeout(timer);
  watching.value = true;
  stalled.value = false;
  pollFailed.value = false;
  watchUntil = Date.now() + POLL_LIMIT_MS;
  timer = setTimeout(() => void poll(), POLL_INTERVAL_MS);
}

function stopWatching(): void {
  watching.value = false;
  if (timer) clearTimeout(timer);
  timer = null;
}

async function poll(): Promise<void> {
  try {
    const next = await getContentSyncStatus();
    if (disposed) return;
    pollFailed.value = false;
    status.value = next;
    if (next.pending === 0) {
      stopWatching();
      message.value = describeOutcome(next, myMessageId);
      myMessageId = null;
      return;
    }
  } catch (err: unknown) {
    if (disposed) return;
    const apiError = normalizeApiError(err);
    if (apiError.status === 401 || apiError.status === 403) {
      stopWatching();
      message.value = describeAdminError(apiError);
      return;
    }
    // 잠깐 끊긴 것일 수 있으니 알리기만 하고 계속 읽는다.
    pollFailed.value = true;
  }
  if (Date.now() >= watchUntil) {
    stopWatching();
    stalled.value = true;
    return;
  }
  timer = setTimeout(() => void poll(), POLL_INTERVAL_MS);
}

/** 웹 서버가 아는 모드만 읽는다. GMS를 부르는 점검 API는 쓰지 않는다. */
async function loadMode(): Promise<void> {
  const seq = ++modeSeq;
  mode.value = null;
  modeError.value = null;
  try {
    const usage = await getAiUsage();
    if (!disposed && seq === modeSeq) mode.value = usage.ai_mode;
  } catch (err: unknown) {
    if (!disposed && seq === modeSeq) modeError.value = describeAdminError(normalizeApiError(err));
  }
}

async function askSync(): Promise<void> {
  understood.value = false;
  startError.value = null;
  void loadMode();
  await nextTick();
  dialog.value?.open();
}

const canStart = computed(
  () => mode.value === "live" || (mode.value === "mock" && understood.value),
);

async function start(): Promise<void> {
  if (starting.value || !canStart.value) return;
  starting.value = true;
  startError.value = null;
  try {
    const accepted = await startContentSync();
    if (disposed) return;
    myMessageId = accepted.message_id;
    message.value = null;
    dialog.value?.close();
    startWatching();
  } catch (err: unknown) {
    if (!disposed) startError.value = describeAdminError(normalizeApiError(err));
  } finally {
    starting.value = false;
  }
}

onMounted(() => void load());
onBeforeUnmount(() => {
  disposed = true;
  stopWatching();
});
</script>

<template>
  <div class="d-flex flex-column gap-4">
    <Panel v-if="loading">
      <LoadingState label="동기화 상태를 불러오는 중…" variant="skeleton" />
    </Panel>
    <Panel v-else-if="loadError">
      <ErrorState :error="loadError" title="동기화 상태를 불러오지 못했어요" @retry="load" />
    </Panel>
    <template v-else-if="status">
      <div role="status" aria-live="polite" class="live-region">
        <div v-if="watching" class="tint-box px-4 py-3" data-testid="a3-watching">
          <span class="spinner-border spinner-border-sm me-2" aria-hidden="true" />
          동기화하는 중이에요. 이 화면을 닫아도 계속돼요.
          <span v-if="pollFailed">지금은 상태를 읽지 못해 다시 시도하고 있어요.</span>
        </div>
        <div
          v-else-if="stalled"
          class="tint-box d-flex flex-wrap align-items-center justify-content-between gap-2 px-4 py-3"
          data-testid="a3-stalled"
        >
          <span>오래 기다려도 끝나지 않았어요. 작업 서버(Celery)가 켜져 있는지 확인해 주세요.</span>
          <button type="button" class="btn btn-outline-light btn-sm" @click="startWatching">
            다시 확인
          </button>
        </div>
        <div v-else-if="message" class="tint-box px-4 py-3" data-testid="a3-message">
          {{ message }}
        </div>
      </div>

      <Panel as="section" aria-labelledby="a3-last-title">
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-3 mb-3">
          <h3 id="a3-last-title" class="section-title">최근 결과</h3>
          <button
            type="button"
            class="btn btn-light"
            :disabled="watching"
            data-testid="a3-sync"
            @click="askSync"
          >
            {{ watching ? "동기화 중…" : "지금 동기화" }}
          </button>
        </div>
        <div
          v-if="last"
          class="d-flex flex-wrap align-items-center gap-2 mb-3"
          data-testid="a3-last"
        >
          <span class="tag" :class="lastTag?.tag">{{ lastTag?.label }}</span>
          <span class="text-ink-muted">
            {{ formatKstDateTime(last.finished_at) }} · {{ last.only ?? "전체" }}
          </span>
        </div>
        <p v-else class="text-ink-muted" data-testid="a3-never">아직 동기화한 기록이 없어요.</p>
        <div class="metric-grid">
          <div class="metric soft-box">
            <span class="metric__label">대기</span>
            <span class="metric__value" data-testid="a3-pending">{{ status.pending }}</span>
          </div>
          <div class="metric soft-box">
            <span class="metric__label">최근 실패</span>
            <span class="metric__value" data-testid="a3-failed">{{ failures.length }}</span>
          </div>
          <template v-if="last">
            <div class="metric soft-box">
              <span class="metric__label">바뀐 항목</span>
              <span class="metric__value">{{ last.total_changes }}</span>
            </div>
            <div class="metric soft-box">
              <span class="metric__label">경고</span>
              <span class="metric__value">{{ last.warnings }}</span>
            </div>
            <div class="metric soft-box">
              <span class="metric__label">오류</span>
              <span class="metric__value">{{ last.errors }}</span>
            </div>
          </template>
        </div>
      </Panel>

      <Panel v-if="failures.length" as="section" aria-labelledby="a3-failures-title">
        <h3 id="a3-failures-title" class="section-title mb-2">최근 실패 기록</h3>
        <ul class="list-unstyled mb-0 d-flex flex-column gap-2" data-testid="a3-failures">
          <li
            v-for="failure in failures"
            :key="`${failure.message_id}-${failure.failed_at}`"
            class="soft-box px-3 py-2"
          >
            <span class="text-ink-strong">{{ describeFailure(failure.reason) }}</span>
            <span class="d-block small text-ink-muted">
              {{ formatKstDateTime(failure.failed_at) }} · {{ failure.only ?? "전체" }}
            </span>
          </li>
        </ul>
      </Panel>
    </template>

    <AdminDialog
      ref="dialog"
      title="지금 동기화할까요?"
      :confirm-label="mode === 'mock' ? '그래도 동기화' : '동기화'"
      :busy="starting"
      :error="startError"
      :confirm-disabled="!canStart"
      @confirm="start"
    >
      <div v-if="modeError" role="alert" data-testid="a3-mode-error">
        <p class="mb-2">AI 모드를 확인하지 못해 동기화를 시작할 수 없어요. {{ modeError }}</p>
        <button type="button" class="btn btn-outline-light btn-sm" @click="loadMode">
          다시 확인
        </button>
      </div>
      <p v-else-if="mode === null" class="mb-0">지금 AI 모드를 확인하는 중…</p>
      <template v-else>
        <p class="mb-2">
          지금 AI 모드는
          <strong data-testid="a3-mode">{{ mode === "mock" ? "목업" : "실제 AI" }}</strong>{{
            mode === "mock" ? "이에요" : "예요"
          }}.
        </p>
        <div v-if="mode === 'mock'" class="warn-box px-3 py-3" data-testid="a3-mock-warning">
          <p class="fw-bold text-ink-strong mb-1">실제 AI로 만든 검색 자료가 지워져요</p>
          <p class="mb-2">
            목업 모드로 동기화하면 가짜 자료로 바뀌어서 조교와 도서관이 엉뚱한 글을 찾아요.
            되돌리려면 실제 AI로 처음부터 다시 만들어야 해요.
          </p>
          <label class="d-flex align-items-center gap-2 touch-label">
            <input
              v-model="understood"
              type="checkbox"
              class="form-check-input m-0"
              :disabled="starting"
              data-testid="a3-understood"
            />
            검색 자료가 지워져도 괜찮아요
          </label>
        </div>
        <p v-else class="mb-0" data-testid="a3-live-note">
          바뀐 글만 반영하고, 그 글의 검색 자료를 실제 AI로 다시 만들어요. 이 값은 웹 서버의
          설정이에요. AI 서버가 목업으로 켜져 있으면 검색 자료가 지워지니, 확실하지 않으면
          <RouterLink to="/admin/ai">AI 연결</RouterLink>에서 먼저 점검해 주세요.
        </p>
      </template>
    </AdminDialog>
  </div>
</template>

<style scoped>
/* 알릴 것이 없을 때 빈 줄 간격을 남기지 않는다. */
.live-region:empty {
  margin-bottom: -1.5rem;
}

.touch-label .form-check-input {
  border: 1.5px solid var(--color-ink-muted);
}

.warn-box {
  background-color: color-mix(in srgb, var(--color-building-lounge) 18%, var(--color-card));
  border-radius: 1rem;
}

.touch-label {
  min-height: var(--touch-min);
  cursor: pointer;
}
</style>
