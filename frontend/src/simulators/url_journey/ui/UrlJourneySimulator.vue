<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";

import { SIMULATORS, type SimulatorConfigInput } from "@/simulators";
import type {
  StageSpan,
  UrlJourneyConfig,
  UrlJourneyResult,
  UrlJourneyState,
} from "@/simulators/url_journey";

import {
  buildSliderText,
  buildStageAnnouncement,
  buildTimeTicks,
  compareVariants,
  displayUrl,
  ENDPOINT_LABELS,
  fieldErrors,
  formatMs,
  nextBoundary,
  percentOf,
  REQUEST_LABELS,
  requestPath,
  secondRequestReason,
  spanAt,
  spanStatus,
  STAGE_LABELS,
  STAGE_SHORT,
  STAGE_STATIONS,
  stageColorVar,
  stageRows,
  stationsAt,
  tcpAckNote,
  type CompareVariant,
  type UrlJourneyField,
} from "./urlJourneyHelpers";

export interface UrlJourneySimulatorMetrics {
  total_ms: number;
  request_1_ms: number;
  request_2_ms: number;
  retransmissions: number;
}

/** 배속별로 전체 여정을 재생하는 데 걸리는 실제 시간 (총 시간과 상관없이 같은 길이로 보여 준다) */
const SPEED_OPTIONS = [
  { label: "0.5x", playbackMs: 14000 },
  { label: "1x", playbackMs: 7000 },
  { label: "2x", playbackMs: 3500 },
] as const;

/** 프레임 하나에 나아가는 실제 시간 상한. 숨은 탭에서 멈췄다 돌아와도 여정을 건너뛰지 않는다 */
const MAX_FRAME_MS = 100;

const props = withDefaults(
  defineProps<{
    initialConfig?: SimulatorConfigInput<"url_journey">;
    initialTick?: number;
    predictionSummary?: string | null;
  }>(),
  {
    initialConfig: undefined,
    initialTick: 0,
    predictionSummary: null,
  },
);

const emit = defineEmits<{
  activity: [payload: { tick: number; isFinished: boolean }];
  metricsChange: [metrics: UrlJourneySimulatorMetrics | null];
}>();

function cloneConfig(input?: SimulatorConfigInput<"url_journey">): UrlJourneyConfig {
  return SIMULATORS.url_journey.withDefaults(input ?? {});
}

const formConfig = ref<UrlJourneyConfig>(cloneConfig(props.initialConfig));
const currentT = ref(
  Number.isFinite(props.initialTick) ? Math.max(0, Math.trunc(props.initialTick)) : 0,
);
const playing = ref(false);
/** 재생을 일시정지해 둔 상태 (화면 읽기 안내용). 시각이 바뀌면 풀린다 */
const paused = ref(false);
const speedIndex = ref(1);
const compareKey = ref<CompareVariant["key"] | null>(null);
const prefersReducedMotion = ref(
  typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
    : false,
);

let rafId: number | null = null;
let lastFrameAt = 0;
/** 재생 중인 시각의 소수까지 (currentT는 정수 ms) */
let playT = 0;
let lastAnnouncedSpanKey = "";
let mediaQuery: MediaQueryList | null = null;

function handleMotionChange(event: MediaQueryListEvent): void {
  prefersReducedMotion.value = event.matches;
}

onMounted(() => {
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    mediaQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    prefersReducedMotion.value = mediaQuery.matches;
    mediaQuery.addEventListener?.("change", handleMotionChange);
  }
});

onBeforeUnmount(() => {
  stopPlayback();
  mediaQuery?.removeEventListener?.("change", handleMotionChange);
});

const errors = computed(() => fieldErrors(formConfig.value));

const validationError = computed<string | null>(() => {
  try {
    SIMULATORS.url_journey.validateConfig(formConfig.value);
    return null;
  } catch (err: unknown) {
    return err instanceof Error ? err.message : "설정을 확인해 주세요.";
  }
});

const simulationResult = computed<UrlJourneyResult | null>(() => {
  if (validationError.value !== null) return null;
  try {
    return SIMULATORS.url_journey.run(formConfig.value);
  } catch {
    return null;
  }
});

const totalMs = computed(() => simulationResult.value?.total_ms ?? 0);
const isFinished = computed(
  () => simulationResult.value !== null && currentT.value >= simulationResult.value.total_ms,
);

const currentSpan = computed<StageSpan | null>(() => {
  const res = simulationResult.value;
  return res ? spanAt(res, currentT.value) : null;
});

const currentState = computed<UrlJourneyState | null>(() => {
  const res = simulationResult.value;
  return res ? SIMULATORS.url_journey.toSimulatorState(res, currentT.value) : null;
});

const stationView = computed(() => {
  const res = simulationResult.value;
  return res ? stationsAt(res, currentT.value) : null;
});

const rows = computed(() => (simulationResult.value ? stageRows(simulationResult.value) : []));
const timeTicks = computed(() => buildTimeTicks(totalMs.value));
const playheadPercent = computed(() => percentOf(currentT.value, totalMs.value));

const lostMarks = computed(() => {
  const res = simulationResult.value;
  if (!res) return [];
  return res.packets
    .filter((p) => p.lost)
    .map((p, idx) => ({
      key: `lost-${idx}-${p.sent_ms}`,
      request: p.request,
      left: percentOf(p.sent_ms, res.total_ms),
      label: `${p.label} 손실 (${formatMs(p.sent_ms)})`,
    }));
});

/** 단계가 바뀔 때·멈출 때·끝날 때만 문구가 달라진다. 흐르는 시각은 슬라이더의 aria-valuetext가 맡는다 */
const liveAnnouncement = computed(() => {
  const res = simulationResult.value;
  if (!res) return "";
  const text = buildStageAnnouncement(res, currentT.value);
  return paused.value ? `t=${currentT.value}ms에서 일시정지. ${text}` : text;
});

const sliderValueText = computed(() => {
  const res = simulationResult.value;
  return res ? buildSliderText(res, currentT.value) : `t=${currentT.value}ms`;
});

const variants = computed(() => compareVariants(formConfig.value));

const compareResult = computed<{ variant: CompareVariant; result: UrlJourneyResult } | null>(() => {
  if (compareKey.value === null || validationError.value !== null) return null;
  const variant = variants.value.find((v) => v.key === compareKey.value);
  if (!variant) return null;
  try {
    return {
      variant,
      result: SIMULATORS.url_journey.run({ ...formConfig.value, ...variant.patch }),
    };
  } catch {
    return null;
  }
});

const compareDiff = computed(() => {
  const res = simulationResult.value;
  const cmp = compareResult.value;
  if (!res || !cmp) return null;
  const diff = cmp.result.total_ms - res.total_ms;
  if (diff === 0) return "차이 없음";
  return diff < 0 ? `${formatMs(-diff)} 짧아요` : `${formatMs(diff)} 길어요`;
});

function emitActivity(): void {
  emit("activity", {
    tick: currentT.value,
    isFinished: isFinished.value,
  });
}

function spanKey(span: StageSpan | null): string {
  return span ? `${span.request}-${span.stage}` : "done";
}

/** 재생 중에는 프레임마다가 아니라 단계가 바뀔 때만 activity를 보낸다 (진행 저장 부하) */
function emitActivityOnStageChange(): void {
  const key = spanKey(currentSpan.value);
  if (key !== lastAnnouncedSpanKey) {
    lastAnnouncedSpanKey = key;
    emitActivity();
  }
}

function setT(next: number): void {
  paused.value = false;
  currentT.value = Math.max(0, Math.min(Math.trunc(next), totalMs.value));
}

function stopPlayback(): void {
  playing.value = false;
  if (rafId !== null) {
    cancelAnimationFrame(rafId);
    rafId = null;
  }
}

function playLoop(now: number): void {
  const res = simulationResult.value;
  if (!playing.value || !res) {
    stopPlayback();
    return;
  }
  const playbackMs = SPEED_OPTIONS[speedIndex.value]?.playbackMs ?? 7000;
  const frameMs = Math.max(0, Math.min(now - lastFrameAt, MAX_FRAME_MS));
  lastFrameAt = now;
  playT += (frameMs / playbackMs) * res.total_ms;
  setT(playT);
  emitActivityOnStageChange();
  if (currentT.value >= res.total_ms) {
    stopPlayback();
    emitActivity();
    return;
  }
  rafId = requestAnimationFrame(playLoop);
}

function togglePlay(): void {
  if (!simulationResult.value) return;
  if (playing.value) {
    stopPlayback();
    paused.value = true;
    emitActivity();
    return;
  }
  setT(isFinished.value ? 0 : currentT.value);
  playing.value = true;
  lastAnnouncedSpanKey = spanKey(currentSpan.value);
  lastFrameAt = performance.now();
  playT = currentT.value;
  rafId = requestAnimationFrame(playLoop);
}

function selectSpeed(idx: number): void {
  speedIndex.value = idx;
}

function stepForward(): void {
  const res = simulationResult.value;
  if (!res) return;
  stopPlayback();
  setT(nextBoundary(res, currentT.value));
  emitActivity();
}

function runToEnd(): void {
  if (!simulationResult.value) return;
  stopPlayback();
  setT(simulationResult.value.total_ms);
  emitActivity();
}

function resetPlayback(): void {
  stopPlayback();
  setT(0);
  emitActivity();
}

function scrub(event: Event): void {
  stopPlayback();
  setT(Number((event.target as HTMLInputElement).value));
  emitActivity();
}

function jumpToSpan(span: StageSpan): void {
  stopPlayback();
  setT(span.start_ms);
  emitActivity();
}

function updateField<K extends UrlJourneyField>(field: K, value: UrlJourneyConfig[K]): void {
  stopPlayback();
  formConfig.value = { ...formConfig.value, [field]: value };
  setT(0);
  emitActivity();
}

/** 주소는 표시용이라 계산이 달라지지 않는다 → 재생과 시각을 그대로 둔다 */
function updateUrl(value: string): void {
  formConfig.value = { ...formConfig.value, url: value };
  emitActivity();
}

type NumberField = "rtt_ms" | "packet_loss" | "seed";

/**
 * 숫자 칸에 입력 중인 글자. 숫자로 바꾼 값을 칸에 다시 쓰면 "0.0"이 "0"이 되어
 * 0.05를 칠 수 없으므로, 입력을 마칠 때까지 친 글자를 그대로 보여 준다.
 */
const numberDrafts = ref<Partial<Record<NumberField, string>>>({});

function numberText(field: NumberField): string {
  const value = formConfig.value[field];
  return numberDrafts.value[field] ?? (Number.isFinite(value) ? String(value) : "");
}

function setNumber(field: NumberField, value: number): void {
  // "0" → "0.0"처럼 값이 그대로면 재생을 되돌리지 않는다
  if (!Object.is(formConfig.value[field], value)) updateField(field, value);
}

function typeNumber(field: NumberField, event: Event): void {
  const raw = (event.target as HTMLInputElement).value;
  numberDrafts.value = { ...numberDrafts.value, [field]: raw };
  // 빈 칸은 NaN으로 두어 엔진 검증이 오류를 내게 한다
  setNumber(field, raw.trim() === "" ? Number.NaN : Number(raw));
}

function clearDraft(field: NumberField): void {
  numberDrafts.value = { ...numberDrafts.value, [field]: undefined };
}

function slideNumber(field: NumberField, event: Event): void {
  clearDraft(field);
  setNumber(field, Number((event.target as HTMLInputElement).value));
}

function readChecked(event: Event): boolean {
  return (event.target as HTMLInputElement).checked;
}

function toggleCompare(key: CompareVariant["key"]): void {
  compareKey.value = compareKey.value === key ? null : key;
}

function getSimulatorState(): UrlJourneyState | null {
  return currentState.value;
}

watch(
  simulationResult,
  (res) => {
    if (!res) {
      emit("metricsChange", null);
      return;
    }
    if (currentT.value > res.total_ms) {
      currentT.value = res.total_ms;
    }
    emit("metricsChange", {
      total_ms: res.total_ms,
      request_1_ms: res.requests[0]?.ms ?? 0,
      request_2_ms: res.requests[1]?.ms ?? 0,
      retransmissions: res.retransmissions,
    });
  },
  { immediate: true },
);

watch(variants, (list) => {
  if (compareKey.value !== null && !list.some((v) => v.key === compareKey.value)) {
    compareKey.value = null;
  }
});

defineExpose({
  getSimulatorState,
});
</script>

<template>
  <div
    class="url-simulator sim"
    :class="{ 'reduced-motion': prefersReducedMotion }"
    :data-reduced-motion="prefersReducedMotion ? 'true' : 'false'"
    data-testid="url-journey-simulator"
  >
    <p class="visually-hidden" aria-live="polite" data-testid="url-live-region">
      {{ liveAnnouncement }}
    </p>

    <!-- 설정 폼 -->
    <div class="sim-side">
      <form
        class="config-box p-3 d-flex flex-column gap-3"
        data-testid="url-config"
        @submit.prevent
      >
        <div class="d-flex flex-column gap-1">
          <label for="url-input" class="small text-ink-muted mb-0">주소 (표시용, 200자 이하)</label>
          <input
            id="url-input"
            type="text"
            :value="formConfig.url"
            class="form-control font-mono field-input"
            :class="{ 'is-invalid': errors.url }"
            :aria-invalid="errors.url ? 'true' : 'false'"
            :aria-describedby="errors.url ? 'url-input-error' : undefined"
            data-testid="url-input"
            @input="updateUrl(($event.target as HTMLInputElement).value)"
          />
          <p
            v-if="errors.url"
            id="url-input-error"
            class="field-error small mb-0"
            data-testid="url-error-url"
          >
            {{ errors.url }}
          </p>
        </div>

        <div class="toggle-grid">
          <label class="toggle-item form-check form-switch mb-0">
            <input
              type="checkbox"
              role="switch"
              class="form-check-input"
              :checked="formConfig.dns_cached"
              data-testid="url-dns-cached"
              @change="updateField('dns_cached', readChecked($event))"
            />
            <span class="form-check-label">
              DNS 캐시
              <span class="small text-ink-subtle d-block"
                >켜면 첫 요청의 DNS 조회를 건너뛰어요</span
              >
            </span>
          </label>
          <label class="toggle-item form-check form-switch mb-0">
            <input
              type="checkbox"
              role="switch"
              class="form-check-input"
              :checked="formConfig.https"
              data-testid="url-https"
              @change="updateField('https', readChecked($event))"
            />
            <span class="form-check-label">
              HTTPS
              <span class="small text-ink-subtle d-block">끄면 TLS 단계가 없어요</span>
            </span>
          </label>
          <label class="toggle-item form-check form-switch mb-0">
            <input
              type="checkbox"
              role="switch"
              class="form-check-input"
              :checked="formConfig.keep_alive"
              data-testid="url-keep-alive"
              @change="updateField('keep_alive', readChecked($event))"
            />
            <span class="form-check-label">
              Keep-Alive
              <span class="small text-ink-subtle d-block">두 번째 요청에서 연결을 재사용해요</span>
            </span>
          </label>
        </div>

        <div class="field-grid">
          <div class="d-flex flex-column gap-1">
            <span id="tls-label" class="small text-ink-muted">TLS 버전</span>
            <div
              class="seg-group d-inline-flex gap-1 p-1"
              role="group"
              aria-labelledby="tls-label"
              data-testid="url-tls-group"
            >
              <button
                v-for="ver in ['1.3', '1.2'] as const"
                :key="ver"
                type="button"
                class="btn btn-sm seg-btn"
                :class="{ 'seg-btn-active': formConfig.tls_version === ver }"
                :aria-pressed="formConfig.tls_version === ver"
                :disabled="!formConfig.https"
                :data-testid="`url-tls-${ver}`"
                @click="updateField('tls_version', ver)"
              >
                TLS {{ ver }}&nbsp;<span class="small"
                  >({{ ver === "1.3" ? "1 RTT" : "2 RTT" }})</span
                >
              </button>
            </div>
            <span v-if="!formConfig.https" class="small text-ink-subtle"
              >HTTPS를 켜면 고를 수 있어요</span
            >
          </div>

          <div class="d-flex flex-column gap-1">
            <label for="url-rtt" class="small text-ink-muted mb-0">왕복 지연 RTT (10~500ms)</label>
            <div class="d-flex align-items-center gap-2">
              <input
                type="range"
                min="10"
                max="500"
                step="10"
                :value="Number.isFinite(formConfig.rtt_ms) ? formConfig.rtt_ms : 50"
                class="form-range accent-range"
                aria-label="RTT 슬라이더"
                @input="slideNumber('rtt_ms', $event)"
              />
              <input
                id="url-rtt"
                type="number"
                min="10"
                max="500"
                step="1"
                :value="numberText('rtt_ms')"
                class="form-control font-mono num-input"
                :class="{ 'is-invalid': errors.rtt_ms }"
                :aria-invalid="errors.rtt_ms ? 'true' : 'false'"
                :aria-describedby="errors.rtt_ms ? 'url-rtt-error' : undefined"
                data-testid="url-rtt"
                @input="typeNumber('rtt_ms', $event)"
                @change="clearDraft('rtt_ms')"
              />
            </div>
            <p
              v-if="errors.rtt_ms"
              id="url-rtt-error"
              class="field-error small mb-0"
              data-testid="url-error-rtt_ms"
            >
              {{ errors.rtt_ms }}
            </p>
          </div>

          <div class="d-flex flex-column gap-1">
            <label for="url-loss" class="small text-ink-muted mb-0">
              패킷 손실률 (0~0.5)
              <span v-if="Number.isFinite(formConfig.packet_loss)" class="font-mono">
                · {{ Math.round(formConfig.packet_loss * 100) }}%
              </span>
            </label>
            <div class="d-flex align-items-center gap-2">
              <input
                type="range"
                min="0"
                max="0.5"
                step="0.05"
                :value="Number.isFinite(formConfig.packet_loss) ? formConfig.packet_loss : 0"
                class="form-range accent-range"
                aria-label="패킷 손실률 슬라이더"
                @input="slideNumber('packet_loss', $event)"
              />
              <input
                id="url-loss"
                type="number"
                min="0"
                max="0.5"
                step="0.05"
                :value="numberText('packet_loss')"
                class="form-control font-mono num-input"
                :class="{ 'is-invalid': errors.packet_loss }"
                :aria-invalid="errors.packet_loss ? 'true' : 'false'"
                :aria-describedby="errors.packet_loss ? 'url-loss-error' : undefined"
                data-testid="url-loss"
                @input="typeNumber('packet_loss', $event)"
                @change="clearDraft('packet_loss')"
              />
            </div>
            <p
              v-if="errors.packet_loss"
              id="url-loss-error"
              class="field-error small mb-0"
              data-testid="url-error-packet_loss"
            >
              {{ errors.packet_loss }}
            </p>
          </div>

          <div class="d-flex flex-column gap-1">
            <label for="url-seed" class="small text-ink-muted mb-0"
              >손실 시드 (같은 시드 = 같은 손실)</label
            >
            <input
              id="url-seed"
              type="number"
              step="1"
              :value="numberText('seed')"
              class="form-control font-mono num-input"
              :class="{ 'is-invalid': errors.seed }"
              :aria-invalid="errors.seed ? 'true' : 'false'"
              :aria-describedby="errors.seed ? 'url-seed-error' : undefined"
              data-testid="url-seed"
              @input="typeNumber('seed', $event)"
              @change="clearDraft('seed')"
            />
            <p
              v-if="errors.seed"
              id="url-seed-error"
              class="field-error small mb-0"
              data-testid="url-error-seed"
            >
              {{ errors.seed }}
            </p>
          </div>
        </div>
      </form>
    </div>

    <div class="sim-main">
      <p
        v-if="validationError"
        role="alert"
        class="config-error p-2 px-3 small mb-0"
        data-testid="url-config-error"
      >
        설정을 고치면 결과가 다시 그려져요. ({{ validationError }})
      </p>

      <!-- 재생 제어 -->
      <div class="d-flex flex-wrap align-items-center gap-2" data-testid="url-controls">
        <button
          type="button"
          class="btn accent-btn"
          :disabled="validationError !== null"
          data-testid="url-play-btn"
          @click="togglePlay"
        >
          {{ playing ? "일시정지" : "▶ 재생" }}
        </button>

        <div class="btn-group" role="group" aria-label="재생 속도">
          <button
            v-for="(spd, idx) in SPEED_OPTIONS"
            :key="spd.label"
            type="button"
            class="btn btn-outline-light btn-sm"
            :class="{ active: speedIndex === idx }"
            :aria-pressed="speedIndex === idx"
            :data-testid="`url-speed-btn-${spd.label}`"
            @click="selectSpeed(idx)"
          >
            {{ spd.label }}
          </button>
        </div>

        <button
          type="button"
          class="btn btn-outline-light"
          :disabled="validationError !== null || isFinished"
          data-testid="url-step-btn"
          @click="stepForward"
        >
          다음 단계
        </button>
        <button
          type="button"
          class="btn btn-outline-light"
          :disabled="validationError !== null || isFinished"
          data-testid="url-finish-btn"
          @click="runToEnd"
        >
          끝까지
        </button>
        <button
          type="button"
          class="btn btn-outline-light"
          :disabled="validationError !== null"
          data-testid="url-reset-btn"
          @click="resetPlayback"
        >
          처음으로
        </button>
      </div>

      <template v-if="simulationResult && stationView">
        <!-- 장면: 지금 요청이 지나는 정거장 + 주고받는 메시지 -->
        <div
          class="scene-box sim-scene p-3 p-md-4 d-flex flex-column gap-3"
          data-testid="url-scene"
        >
          <div class="d-flex flex-wrap align-items-baseline justify-content-between gap-2">
            <div>
              <span class="small text-ink-subtle d-block">현재 시각</span>
              <strong class="font-mono fs-4 text-ink-strong" data-testid="url-time">
                t = {{ currentT }}ms
              </strong>
              <span class="font-mono small text-ink-muted"> / {{ formatMs(totalMs) }}</span>
            </div>
            <div class="text-end">
              <strong class="text-ink-strong d-block" data-testid="url-current-request">
                {{ REQUEST_LABELS[stationView.request] }}
              </strong>
              <span class="font-mono small text-ink-muted text-break" data-testid="url-scene-url">{{
                displayUrl(formConfig)
              }}</span>
            </div>
          </div>

          <ol
            class="station-row list-unstyled mb-0"
            aria-label="단계 진행"
            data-testid="url-stations"
          >
            <li
              v-for="st in stationView.stations"
              :key="st.stage"
              class="station p-2 p-md-3"
              :class="`station-${st.status}`"
              :style="{ '--stage-color': stageColorVar(st.stage) }"
              :aria-current="st.status === 'active' ? 'step' : undefined"
              :data-testid="`url-station-${st.stage}`"
            >
              <span class="small text-ink-subtle d-block">{{ STAGE_STATIONS[st.stage] }}</span>
              <strong class="d-block text-ink-strong">{{ STAGE_LABELS[st.stage] }}</strong>
              <span class="station-status small" :data-testid="`url-station-status-${st.stage}`">
                <template v-if="st.status === 'skipped'">생략</template>
                <template v-else-if="st.status === 'active'">진행 중</template>
                <template v-else-if="st.status === 'done'">완료</template>
                <template v-else>대기</template>
                <template v-if="st.ms !== null"> · {{ formatMs(st.ms) }}</template>
                <template v-if="st.retransmissions > 0">
                  · 재전송 {{ st.retransmissions }}</template
                >
              </span>
            </li>
          </ol>

          <div class="packet-log p-2" data-testid="url-packets">
            <div class="small text-ink-muted mb-1">
              {{
                currentSpan
                  ? `지금 주고받는 메시지 (${STAGE_LABELS[currentSpan.stage]})`
                  : "두 요청이 모두 끝났어요"
              }}
            </div>
            <ul
              v-if="currentState && currentState.packets.length > 0"
              class="list-unstyled mb-0 d-flex flex-column gap-1"
            >
              <li
                v-for="(pkt, idx) in currentState.packets"
                :key="`${pkt.label}-${pkt.sent_ms}-${idx}`"
                class="packet-item d-flex flex-wrap align-items-center gap-2 small"
                :class="{ 'packet-lost': pkt.lost }"
              >
                <span class="font-mono text-ink-subtle">{{ pkt.sent_ms }}ms</span>
                <span class="text-ink">
                  {{ ENDPOINT_LABELS[pkt.from] }} → {{ ENDPOINT_LABELS[pkt.to] }}
                </span>
                <strong class="font-mono text-ink-strong">{{ pkt.label }}</strong>
                <span v-if="pkt.retransmit" class="tag tag-retransmit">재전송</span>
                <span v-if="pkt.lost" class="tag tag-lost">✕ 손실</span>
                <span v-else-if="pkt.arrive_ms !== null && pkt.arrive_ms > currentT" class="tag">
                  가는 중
                </span>
              </li>
            </ul>
            <p
              v-if="currentState && currentState.packets_omitted > 0"
              class="small text-ink-subtle mb-0"
            >
              앞선 메시지 {{ currentState.packets_omitted }}개는 줄였어요
            </p>
          </div>
        </div>

        <!-- 타임라인 (요청 2줄, 공통 시간축) -->
        <div class="d-flex flex-column gap-2" data-testid="url-timeline">
          <span class="small text-ink-muted">타임라인 (막대를 누르면 그 단계로 이동)</span>
          <div class="timeline-scroll" tabindex="0" aria-label="타임라인 (가로 스크롤)">
            <div class="timeline">
              <div
                v-for="req in [1, 2] as const"
                :key="req"
                class="lane"
                :data-testid="`url-lane-${req}`"
              >
                <div class="lane-label small">
                  <strong class="text-ink-strong d-block">{{ REQUEST_LABELS[req] }}</strong>
                  <span class="font-mono text-ink-subtle">
                    {{ formatMs(simulationResult.requests[req - 1]?.ms ?? 0) }}
                  </span>
                </div>
                <div class="lane-track">
                  <button
                    v-for="span in simulationResult.timeline.filter((s) => s.request === req)"
                    :key="`${span.request}-${span.stage}`"
                    type="button"
                    class="seg"
                    :class="[
                      `seg-${spanStatus(span, currentT)}`,
                      { 'seg-retransmit': span.retransmissions > 0 },
                    ]"
                    :style="{
                      left: `${percentOf(span.start_ms, totalMs)}%`,
                      width: `${percentOf(span.end_ms - span.start_ms, totalMs)}%`,
                      '--stage-color': stageColorVar(span.stage),
                    }"
                    :title="`${STAGE_LABELS[span.stage]} ${span.start_ms}~${span.end_ms}ms`"
                    :aria-label="`${REQUEST_LABELS[span.request]} ${STAGE_LABELS[span.stage]} ${formatMs(span.end_ms - span.start_ms)}${span.retransmissions > 0 ? `, 재전송 ${span.retransmissions}회` : ''}. 이 단계로 이동`"
                    :data-testid="`url-seg-${span.request}-${span.stage}`"
                    @click="jumpToSpan(span)"
                  >
                    <span class="seg-name">{{ STAGE_SHORT[span.stage] }}</span>
                    <span class="seg-ms font-mono">
                      {{ span.end_ms - span.start_ms
                      }}<template v-if="span.retransmissions > 0">
                        ↻{{ span.retransmissions }}</template
                      >
                    </span>
                  </button>
                  <span
                    v-for="mark in lostMarks.filter((m) => m.request === req)"
                    :key="mark.key"
                    class="lost-mark font-mono"
                    :style="{ left: `${mark.left}%` }"
                    :title="mark.label"
                    aria-hidden="true"
                    >✕</span
                  >
                  <span
                    class="playhead"
                    :style="{ left: `${playheadPercent}%` }"
                    aria-hidden="true"
                  />
                </div>
              </div>
              <div class="axis">
                <span class="lane-label" aria-hidden="true" />
                <div class="axis-track font-mono small text-ink-subtle">
                  <span
                    v-for="tick in timeTicks"
                    :key="tick"
                    class="axis-tick"
                    :style="{ left: `${percentOf(tick, totalMs)}%` }"
                    >{{ tick }}</span
                  >
                </div>
              </div>
            </div>
          </div>
          <label class="d-flex flex-column gap-1 mb-0">
            <span class="small text-ink-muted">시간 이동 (0~{{ totalMs }}ms)</span>
            <input
              type="range"
              min="0"
              :max="totalMs"
              step="1"
              :value="currentT"
              class="form-range accent-range time-range"
              aria-label="시간 t (ms)"
              :aria-valuetext="sliderValueText"
              data-testid="url-time-slider"
              @input="scrub"
            />
          </label>
          <p class="small text-ink-subtle mb-0">
            ✕ = 손실된 메시지, ↻ = 재전송 횟수. 손실되면 RTO(2×RTT)를 기다린 뒤 다시 보내요.
          </p>
          <!-- 단계에 따라 나타나면 재생 중 타임라인이 밀리므로 늘 보여 준다 -->
          <p class="small text-ink-subtle mb-0" data-testid="url-tcp-ack-note">
            {{ tcpAckNote(formConfig) }}
          </p>
        </div>

        <!-- 요약 -->
        <div class="row g-3">
          <div class="col-6 col-md-3">
            <div class="summary-card p-3 h-100">
              <span class="small text-ink-muted d-block mb-1">총 시간</span>
              <strong class="font-mono fs-4 text-ink-strong" data-testid="url-total">
                {{ formatMs(simulationResult.total_ms) }}
              </strong>
            </div>
          </div>
          <div class="col-6 col-md-3">
            <div class="summary-card p-3 h-100">
              <span class="small text-ink-muted d-block mb-1">재전송</span>
              <strong class="font-mono fs-4 text-ink-strong" data-testid="url-retransmissions">
                {{ simulationResult.retransmissions }}회
              </strong>
            </div>
          </div>
          <div class="col-12 col-md-6">
            <div class="summary-card p-3 h-100" data-testid="url-second-request">
              <span class="small text-ink-muted d-block mb-1">첫 요청 vs 두 번째 요청</span>
              <div class="small text-ink">
                <div>
                  요청 1 <span class="font-mono">{{ requestPath(simulationResult, 1) }}</span> ·
                  <strong class="font-mono text-ink-strong">{{
                    formatMs(simulationResult.requests[0]?.ms ?? 0)
                  }}</strong>
                </div>
                <div>
                  요청 2 <span class="font-mono">{{ requestPath(simulationResult, 2) }}</span> ·
                  <strong class="font-mono text-ink-strong">{{
                    formatMs(simulationResult.requests[1]?.ms ?? 0)
                  }}</strong>
                </div>
                <div class="text-ink-subtle mt-1">{{ secondRequestReason(formConfig) }}</div>
              </div>
            </div>
          </div>
        </div>

        <div class="table-responsive" data-testid="url-stage-table">
          <table
            class="table table-dark table-sm align-middle mb-0 small result-table"
            aria-label="단계별 소요 시간"
          >
            <thead>
              <tr>
                <th scope="col">단계</th>
                <th scope="col">요청 1</th>
                <th scope="col">요청 2</th>
                <th scope="col">합계</th>
                <th scope="col">재전송</th>
              </tr>
            </thead>
            <tbody class="font-mono">
              <tr v-for="row in rows" :key="row.stage" :data-testid="`url-row-${row.stage}`">
                <th scope="row" class="fw-normal">{{ STAGE_LABELS[row.stage] }}</th>
                <td>{{ row.request1 === null ? "생략" : formatMs(row.request1) }}</td>
                <td>{{ row.request2 === null ? "생략" : formatMs(row.request2) }}</td>
                <td>{{ formatMs(row.total) }}</td>
                <td>{{ row.retransmissions }}</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div class="row g-3">
          <div v-if="predictionSummary" class="col-12 col-md-4">
            <div class="summary-card p-3 h-100">
              <span class="small text-ink-muted d-block mb-1">내 예측 (② 단계)</span>
              <strong class="text-ink-strong">{{ predictionSummary }}</strong>
            </div>
          </div>
          <div :class="predictionSummary ? 'col-12 col-md-8' : 'col-12'">
            <div
              class="summary-card p-3 h-100 d-flex flex-column gap-2"
              data-testid="url-compare-box"
            >
              <span class="small text-ink-muted">한 가지만 바꿔 보기</span>
              <div class="d-flex flex-wrap gap-2">
                <button
                  v-for="v in variants"
                  :key="v.key"
                  type="button"
                  class="btn btn-outline-light btn-sm"
                  :class="{ active: compareKey === v.key }"
                  :aria-pressed="compareKey === v.key"
                  :data-testid="`url-compare-btn-${v.key}`"
                  @click="toggleCompare(v.key)"
                >
                  {{ v.label }}?
                </button>
              </div>
              <div
                v-if="compareResult"
                class="small text-ink pt-1"
                data-testid="url-compare-result"
              >
                지금 <strong class="font-mono">{{ formatMs(simulationResult.total_ms) }}</strong> vs
                {{ compareResult.variant.label }}
                <strong class="font-mono">{{ formatMs(compareResult.result.total_ms) }}</strong>
                ({{ compareDiff }}, 요청 2
                {{ formatMs(compareResult.result.requests[1]?.ms ?? 0) }})
              </div>
            </div>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.config-box,
.scene-box,
.summary-card {
  background-color: var(--color-card);
  border-radius: 1.125rem;
}

.field-input,
.num-input {
  min-height: var(--touch-min);
}

.num-input {
  width: 6.5rem;
  flex-shrink: 0;
}

.toggle-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0.5rem;
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1rem;
}

@media (max-width: 767.98px) {
  .toggle-grid,
  .field-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

.toggle-item {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  min-height: var(--touch-min);
  padding: 0.5rem 0.75rem 0.5rem 3rem;
  background-color: var(--fill);
  border-radius: 1rem;
  cursor: pointer;
}

.toggle-item .form-check-input {
  width: 2.25rem;
  height: 1.25rem;
  margin-top: 0;
  cursor: pointer;
}

.toggle-item .form-check-input:checked {
  background-color: var(--exp-accent, var(--color-building-network));
  border-color: var(--exp-accent, var(--color-building-network));
}

.seg-group {
  background-color: var(--fill);
  border-radius: 1.125rem;
  align-self: flex-start;
}

.seg-btn {
  min-height: var(--touch-min);
  border: 0;
  background-color: transparent;
  color: var(--color-ink-muted);
}

.seg-btn-active {
  background-color: var(--exp-accent, var(--color-building-network));
  color: var(--color-on-accent);
  font-weight: 700;
}

.seg-btn:disabled {
  background-color: transparent;
  color: var(--color-ink-subtle);
  opacity: 1;
}

/* 잠긴 동안에도 골라 둔 버전은 테두리로 알 수 있게 한다 */
.seg-btn-active:disabled {
  box-shadow: inset 0 0 0 1px var(--color-ink-subtle);
  color: var(--color-ink-muted);
}

/* Bootstrap .btn이 지운 전역 포커스 외곽선을 되살린다 */
.seg-btn:focus-visible,
.accent-btn:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.accent-range {
  flex: 1 1 auto;
  min-width: 0;
  min-height: var(--touch-min);
  accent-color: var(--exp-accent, var(--color-building-network));
}

.accent-range::-webkit-slider-runnable-track {
  height: 0.35rem;
  border-radius: 999px;
  background-color: var(--color-line);
}

.accent-range::-moz-range-track {
  height: 0.35rem;
  border-radius: 999px;
  background-color: var(--color-line);
}

.accent-range::-webkit-slider-thumb {
  background-color: var(--exp-accent, var(--color-building-network));
  border: 2px solid var(--color-ink-strong);
  margin-top: -0.325rem;
}

.accent-range::-moz-range-thumb {
  background-color: var(--exp-accent, var(--color-building-network));
  border: 2px solid var(--color-ink-strong);
}

.accent-range:focus-visible::-webkit-slider-thumb {
  box-shadow: 0 0 0 0.2rem
    color-mix(in srgb, var(--exp-accent, var(--color-building-network)) 45%, transparent);
}

.field-error {
  color: color-mix(
    in srgb,
    var(--color-building-lounge) var(--accent-text-mix),
    var(--color-ink-strong)
  );
}

.config-error {
  background-color: color-mix(in srgb, var(--color-building-lounge) 18%, transparent);
  border-radius: 1rem;
  color: var(--color-ink-strong);
}

.accent-btn {
  background-color: var(--exp-accent, var(--color-building-network));
  border-color: var(--exp-accent, var(--color-building-network));
  color: var(--color-on-accent);
  font-weight: 700;
}

[data-testid="url-controls"] .btn {
  min-height: var(--touch-min);
}

.station-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0.5rem;
}

@media (max-width: 575.98px) {
  .station-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.station {
  background-color: color-mix(in srgb, var(--stage-color) 24%, var(--color-card));
  border-radius: 1.125rem;
  transition: box-shadow 0.2s ease;
}

.station-active {
  background-color: color-mix(in srgb, var(--stage-color) 48%, var(--color-card));
  box-shadow: inset 0 0 0 2px var(--stage-color);
}

.station-active .station-status {
  color: var(--color-ink-strong);
  font-weight: 700;
}

.station-done .station-status,
.station-pending .station-status {
  color: var(--color-ink);
}

.station-skipped {
  background-color: var(--fill);
}

.station-skipped .station-status {
  color: var(--color-ink-muted);
}

.packet-log {
  background-color: var(--color-device);
  border-radius: 1.125rem;
  /* 메시지 2개 높이를 미리 잡아 재생 중 아래 타임라인이 밀리지 않게 한다 */
  min-height: 5.75rem;
}

@media (max-width: 575.98px) {
  /* 좁은 화면에서는 메시지가 두 줄로 접힌다 */
  .packet-log {
    min-height: 9.5rem;
  }
}

.tag-retransmit {
  --tag: var(--color-building-hall);
}

.tag-lost {
  --tag: var(--color-building-lounge);
}

.packet-lost strong {
  text-decoration: line-through;
}

.timeline-scroll {
  overflow-x: auto;
  border-radius: 1.125rem;
  background-color: var(--color-device);
}

.timeline-scroll:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 2px;
}

.timeline {
  min-width: 600px;
  padding: 0.75rem;
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.lane,
.axis {
  display: grid;
  grid-template-columns: 7.5rem minmax(0, 1fr);
  gap: 0.5rem;
  align-items: center;
}

.lane-track {
  position: relative;
  height: 3rem;
  background-color: var(--color-base);
  border-radius: var(--panel-radius-sm);
}

.seg {
  position: absolute;
  top: 0;
  bottom: 0;
  min-width: 2px;
  padding: 0 0.25rem;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  white-space: nowrap;
  line-height: 1.15;
  font-size: 0.75rem;
  color: var(--color-on-accent);
  background-color: var(--stage-color);
  border: 0;
  border-radius: 0.625rem;
  cursor: pointer;
}

.seg:focus-visible {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: 1px;
  z-index: 2;
}

.seg-name {
  font-weight: 700;
}

.seg-pending {
  background-color: color-mix(in srgb, var(--stage-color) 24%, var(--color-card));
  color: var(--color-ink);
}

.seg-active {
  outline: 2px solid var(--color-ink-strong);
  outline-offset: -2px;
  box-shadow: 0 0 12px color-mix(in srgb, var(--stage-color) 55%, transparent);
  z-index: 1;
}

.seg-retransmit {
  background-image: repeating-linear-gradient(
    -45deg,
    transparent,
    transparent 5px,
    color-mix(in srgb, var(--color-building-lounge) 30%, transparent) 5px,
    color-mix(in srgb, var(--color-building-lounge) 30%, transparent) 8px
  );
}

.lost-mark {
  position: absolute;
  top: -0.45rem;
  transform: translateX(-50%);
  padding: 0 0.15rem;
  font-size: 0.8rem;
  line-height: 1;
  background-color: var(--color-base);
  border-radius: 4px;
  font-weight: 700;
  color: color-mix(
    in srgb,
    var(--color-building-lounge) var(--accent-text-mix),
    var(--color-ink-strong)
  );
  pointer-events: none;
  z-index: 3;
}

.playhead {
  position: absolute;
  top: -0.25rem;
  bottom: -0.25rem;
  width: 2px;
  margin-left: -1px;
  background-color: var(--color-ink-strong);
  pointer-events: none;
  z-index: 4;
}

.axis-track {
  position: relative;
  height: 1.25rem;
}

.axis-tick {
  position: absolute;
  transform: translateX(-50%);
}

.axis-tick:first-child {
  transform: none;
}

.axis-tick:last-child {
  transform: translateX(-100%);
}

.result-table th,
.result-table td {
  white-space: nowrap;
}

.reduced-motion .station {
  transition: none;
}

@media (prefers-reduced-motion: reduce) {
  .station {
    transition: none;
  }
}

@media (min-width: 992px) {
  .toggle-grid,
  .field-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .station {
    padding: 1.25rem !important;
    font-size: 1.125rem;
  }

  .lane-track {
    height: 3.75rem;
  }
}

/* 아주 넓은 화면에서는 단계 표와 비교를 나란히 두어 한 화면에 담는다. */
@media (min-width: 1600px) {
  .sim-main {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-auto-rows: max-content;
    align-content: start;
  }

  .sim-main > * {
    grid-column: 1 / -1;
  }

  .sim-main > [data-testid="url-stage-table"],
  .sim-main > [data-testid="url-stage-table"] ~ .row {
    grid-column: auto;
  }
}
</style>
