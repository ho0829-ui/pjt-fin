import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from "vue";

import {
  getControlRoomMetrics,
  type CacheToggleState,
  type ControlRoomMetrics,
} from "@/api/controlRoom";
import { normalizeApiError, type ApiError } from "@/api/errors";

import {
  addCacheState,
  addPoint,
  toMs,
  type CacheSnapshot,
  type HistoryPoint,
  type OffSpan,
} from "./metricHistory";

export const POLL_MS = 5_000;
/** 한 번은 흔들릴 수 있으니 두 번 이어서 실패하면 끊긴 것으로 본다. */
const FAILURES_TO_DISCONNECT = 2;
const COUNTDOWN_TICK_MS = 500;

/** 관제실 지표를 5초마다 읽고, 화면을 연 뒤의 값과 캐시를 끈 구간을 모은다. */
export function useControlRoom() {
  const metrics = shallowRef<ControlRoomMetrics | null>(null);
  const error = shallowRef<ApiError | null>(null);
  const failures = ref(0);
  const points = shallowRef<readonly HistoryPoint[]>([]);
  const offSpans = shallowRef<readonly OffSpan[]>([]);
  const cacheState = shallowRef<CacheSnapshot | null>(null);

  /** 서버 시계 − 이 기기의 시계. 응답이 가장 빨리 온 때의 값이 실제에 가깝다. */
  const clockOffset = ref(Number.NEGATIVE_INFINITY);
  const localNow = ref(Date.now());

  const disconnected = computed(() => failures.value >= FAILURES_TO_DISCONNECT);
  const offLeftSec = computed(() => {
    const state = cacheState.value;
    if (state?.enabled !== false || state.until === null) return null;
    const left = state.until - (localNow.value + clockOffset.value);
    return left > 0 ? Math.ceil(left / 1000) : null;
  });
  /** 지금 캐시가 켜져 있는지. 끈 시간이 지나면 다음 응답을 기다리지 않고 켜진 것으로 본다. */
  const cacheEnabled = computed<boolean | null>(() => {
    const state = cacheState.value;
    if (state === null) return null;
    if (state.enabled === false && state.until !== null) return offLeftSec.value === null;
    return state.enabled;
  });

  let disposed = false;
  let request: AbortController | null = null;
  let pollTimer: ReturnType<typeof setTimeout> | undefined;
  let tickTimer: ReturnType<typeof setInterval> | undefined;

  function syncClock(serverMs: number): void {
    localNow.value = Date.now();
    clockOffset.value = Math.max(clockOffset.value, serverMs - localNow.value);
  }

  function tick(): void {
    localNow.value = Date.now();
    if (offLeftSec.value !== null) return;
    stopTicking();
    // 시간이 다 돼 캐시가 켜졌다. 바로 확인한다.
    if (!document.hidden) void refresh();
  }

  function stopTicking(): void {
    clearInterval(tickTimer);
    tickTimer = undefined;
  }

  function applyCacheState(next: CacheSnapshot): void {
    // 캐시를 바꾸기 전에 계산한 지표가 늦게 와도 바꾼 상태를 되돌리지 않는다.
    if (cacheState.value !== null && next.at < cacheState.value.at) return;
    cacheState.value = next;
    offSpans.value = addCacheState(offSpans.value, next);
    if (offLeftSec.value === null) stopTicking();
    else tickTimer ??= setInterval(tick, COUNTDOWN_TICK_MS);
  }

  function applyToggle(state: CacheToggleState): void {
    if (disposed) return;
    const at = toMs(state.changed_at) ?? Date.now();
    syncClock(at);
    applyCacheState({ at, enabled: state.enabled, until: toMs(state.disabled_until) });
  }

  function applyMetrics(next: ControlRoomMetrics): void {
    metrics.value = next;
    points.value = addPoint(points.value, next);
    const at = toMs(next.generated_at);
    if (at === null) return;
    syncClock(at);
    applyCacheState({
      at,
      enabled: next.cache.enabled,
      until: toMs(next.cache.disabled_until),
    });
  }

  /** 지금 바로 읽는다. 앞서 보낸 요청은 버린다. */
  async function refresh(): Promise<void> {
    if (disposed) return;
    clearTimeout(pollTimer);
    request?.abort();
    const current = new AbortController();
    request = current;
    const startedAt = Date.now();
    try {
      const next = await getControlRoomMetrics(current.signal);
      if (request !== current) return;
      failures.value = 0;
      error.value = null;
      applyMetrics(next);
    } catch (err: unknown) {
      if (request !== current) return;
      failures.value += 1;
      error.value = normalizeApiError(err);
    }
    request = null;
    if (!disposed && !document.hidden) {
      pollTimer = setTimeout(() => void refresh(), Math.max(0, startedAt + POLL_MS - Date.now()));
    }
  }

  function onVisibilityChange(): void {
    clearTimeout(pollTimer);
    if (!document.hidden) void refresh();
  }

  onMounted(() => {
    document.addEventListener("visibilitychange", onVisibilityChange);
    if (!document.hidden) void refresh();
  });

  onBeforeUnmount(() => {
    disposed = true;
    document.removeEventListener("visibilitychange", onVisibilityChange);
    clearTimeout(pollTimer);
    stopTicking();
    request?.abort();
    request = null;
  });

  return {
    metrics,
    error,
    disconnected,
    points,
    offSpans,
    cacheEnabled,
    offLeftSec,
    refresh,
    applyToggle,
  };
}
