import { apiClient, unwrap, type ApiEnvelope } from "./client";
import type { components } from "./schema";

export type ControlRoomMetrics = components["schemas"]["ControlRoomMetrics"];
export type CacheToggleState = components["schemas"]["CacheToggleState"];

/** 서버가 느려도 5초마다 읽는 흐름이 멈추지 않게 한다. */
const METRICS_TIMEOUT_MS = 8_000;
/** 지표 응답은 `max-age=5`라 브라우저 사본이 남는다. 캐시를 끄고 켠 직후에 옛 값을 보지 않게 한다. */
const SKIP_BROWSER_CACHE = { "Cache-Control": "no-cache" };

/** `GET /control-room/metrics` — 최근 60초 지표. 읽지 못한 값은 null이다. */
export async function getControlRoomMetrics(signal?: AbortSignal): Promise<ControlRoomMetrics> {
  const res = await apiClient.get<ApiEnvelope<ControlRoomMetrics>>("/control-room/metrics", {
    headers: SKIP_BROWSER_CACHE,
    signal,
    timeout: METRICS_TIMEOUT_MS,
  });
  return unwrap(res).data;
}

/** `PUT /control-room/cache` — 공개 응답 캐시를 잠시 끈다(관리자 + 시연 환경). */
export async function turnCacheOff(durationSec: number): Promise<CacheToggleState> {
  const res = await apiClient.put<ApiEnvelope<CacheToggleState>>("/control-room/cache", {
    cache_enabled: false,
    duration_sec: durationSec,
  });
  return unwrap(res).data;
}

export async function turnCacheOn(): Promise<CacheToggleState> {
  const res = await apiClient.put<ApiEnvelope<CacheToggleState>>("/control-room/cache", {
    cache_enabled: true,
  });
  return unwrap(res).data;
}

/** 응답 시간을 재려고 공개 GET을 한 번 보낸다. 내용은 쓰지 않는다. */
export async function sendProbe(path: string, signal?: AbortSignal): Promise<void> {
  await apiClient.get(path, { headers: SKIP_BROWSER_CACHE, signal, timeout: METRICS_TIMEOUT_MS });
}
