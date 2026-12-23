import { sendProbe } from "@/api/controlRoom";

export const PROBE_TOTAL = 30;
export const PROBE_CONCURRENCY = 3;
/** 응답 캐시를 쓰는 공개 GET */
const PROBE_PATHS = ["/campus/map", "/buildings/os", "/experiments/cpu-scheduling"] as const;

export interface ProbeResult {
  /** 성공한 응답 시간의 중앙값. 모두 실패했으면 null */
  medianMs: number | null;
  failed: number;
}

export function median(values: readonly number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1 ? sorted[middle]! : (sorted[middle - 1]! + sorted[middle]!) / 2;
}

/** 공개 GET을 모두 30번, 동시에 3개까지 보내고 응답 시간을 잰다. */
export async function runProbe(
  onProgress: (done: number) => void,
  signal: AbortSignal,
): Promise<ProbeResult> {
  const times: number[] = [];
  let next = 0;
  let done = 0;

  async function worker(): Promise<void> {
    while (next < PROBE_TOTAL && !signal.aborted) {
      const path = PROBE_PATHS[next % PROBE_PATHS.length]!;
      next += 1;
      const startedAt = performance.now();
      try {
        await sendProbe(path, signal);
        times.push(performance.now() - startedAt);
      } catch {
        // 실패한 요청은 중앙값에서 빼고 개수로 알린다.
      }
      done += 1;
      if (!signal.aborted) onProgress(done);
    }
  }

  await Promise.all(Array.from({ length: PROBE_CONCURRENCY }, worker));
  return { medianMs: median(times), failed: PROBE_TOTAL - times.length };
}
