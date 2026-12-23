/** 인트로의 시간표(초). 장면의 모든 값은 이 시각만으로 정해져, 어느 순간이든 똑같이 다시 그릴 수 있다. */
export const INTRO = {
  /** 주황 블록이 호수에 닿는 순간. 여기서 빛의 파문이 시작된다. */
  impact: 1.5,
  /** 파문이 캠퍼스 끝까지 퍼진다. */
  revealEnd: 5.4,
  /** 연구동 네 곳에서 블록이 떠오른다. */
  ignite: 5.0,
  /** 네 블록이 화면 가운데로 모여 로고가 된다. */
  assemble: 6.5,
  assembled: 8.1,
  /** 주황 블록이 원정을 떠나듯 한 칸 튀어 나간다. */
  hop: 8.2,
  word: 8.45,
  /** 낮 화면이면 새벽이 밝아 온다. */
  dawn: 9.7,
  end: 11.4,
} as const;

export const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
/** a에서 b까지 0 → 1 */
export const span = (t: number, a: number, b: number) => clamp01((t - a) / (b - a));
export const smooth = (x: number) => x * x * (3 - 2 * x);
export const easeOut = (x: number) => 1 - (1 - x) ** 3;
export const easeInOut = (x: number) => (x < 0.5 ? 4 * x ** 3 : 1 - (-2 * x + 2) ** 3 / 2);
export const easeOutBack = (x: number) => 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2;

export type Key = readonly [time: number, ...values: number[]];

/** 시각이 고르지 않은 열쇠 값 사이를 끊김 없이 잇는다(에르미트 보간). */
export function sampleTrack(keys: readonly Key[], t: number): number[] {
  const first = keys[0]!;
  const last = keys[keys.length - 1]!;
  if (t <= first[0]) return first.slice(1);
  if (t >= last[0]) return last.slice(1);
  const i = keys.findIndex((key) => key[0] > t) - 1;
  const [a, b] = [keys[i]!, keys[i + 1]!];
  const h = b[0] - a[0];
  const u = (t - a[0]) / h;
  /** 처음과 끝에서는 멈춰 있다. */
  const slope = (k: number, c: number) => {
    const [prev, next] = [keys[k - 1], keys[k + 1]];
    return prev && next ? (next[c]! - prev[c]!) / (next[0] - prev[0]) : 0;
  };
  return a.slice(1).map((_, n) => {
    const c = n + 1;
    return (
      (2 * u ** 3 - 3 * u ** 2 + 1) * a[c]! +
      (u ** 3 - 2 * u ** 2 + u) * h * slope(i, c) +
      (-2 * u ** 3 + 3 * u ** 2) * b[c]! +
      (u ** 3 - u ** 2) * h * slope(i + 1, c)
    );
  });
}

/** 빛의 파문이 퍼진 거리(m). 처음에는 천천히, 갈수록 빠르게 퍼진다. */
export function revealRadius(t: number): number {
  const u = span(t, INTRO.impact, INTRO.revealEnd);
  return 640 * (0.22 * u + 0.78 * u ** 2.4);
}
