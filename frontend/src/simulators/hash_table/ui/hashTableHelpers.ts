import {
  hashCode,
  type HashFrame,
  type HashKey,
  type HashTableConfig,
  type HashTableResult,
  type InsertStep,
  validateConfig,
} from "../engine";

export const MAX_KEYS = 64;
export const RANDOM_KEY_COUNT = 10;

export const HASH_LABELS: Record<HashTableConfig["hash"], string> = {
  mod: "나머지 (mod)",
  multiplicative: "곱셈 (multiplicative)",
  bad: "항상 0번 (bad)",
};

export const COLLISION_LABELS: Record<HashTableConfig["collision"], string> = {
  chaining: "체이닝",
  linear_probing: "선형 탐사",
};

/** 입력 글자 → 키. 정수 모양이면 숫자, 아니면 문자열 (엔진에서 12와 "12"는 다른 키) */
export function parseKey(raw: string): HashKey {
  const text = raw.trim();
  return /^[+-]?\d+$/.test(text) ? Number(text) : text;
}

/** 키를 더한 설정이 엔진 규칙에 맞는지 확인한다. 맞지 않으면 오류 문구를 돌려준다 */
export function addKey(
  config: HashTableConfig,
  raw: string,
): { keys: HashKey[] } | { error: string } {
  if (raw.trim() === "") return { error: "추가할 키를 입력해 주세요." };
  const keys = [...config.keys, parseKey(raw)];
  try {
    // 다른 설정의 오류와 섞이지 않게 키만 검사한다
    validateConfig({
      capacity: 8,
      hash: "mod",
      collision: "chaining",
      max_load_factor: 0.75,
      keys,
    });
    return { keys };
  } catch (err: unknown) {
    return { error: err instanceof Error ? err.message : "키를 확인해 주세요." };
  }
}

/** 서로 다른 1~99 정수 count개 */
export function randomKeys(count = RANDOM_KEY_COUNT, random: () => number = Math.random): number[] {
  const pool = Array.from({ length: 99 }, (_, i) => i + 1);
  for (let i = 0; i < count; i++) {
    const j = i + Math.floor(random() * (pool.length - i));
    [pool[i], pool[j]] = [pool[j]!, pool[i]!];
  }
  return pool.slice(0, count);
}

const FIELD_MESSAGES: ReadonlyArray<[string, string]> = [
  ["capacity", "사물함 수는 4~64 사이의 정수로 입력해 주세요."],
  ["max_load_factor", "최대 적재율은 0.5~1 사이로 입력해 주세요."],
];

export function friendlyConfigError(message: string): string {
  return FIELD_MESSAGES.find(([field]) => message.startsWith(field))?.[1] ?? message;
}

/** 해시 기계에 보여 주는 계산식 */
export function hashFormula(step: InsertStep, hash: HashTableConfig["hash"]): string {
  const code = hashCode(step.key);
  switch (hash) {
    case "mod":
      return `${code} mod ${step.capacity} = ${step.home}`;
    case "multiplicative":
      return `⌊${step.capacity} × frac(${Math.abs(code)} × 0.618…)⌋ = ${step.home}`;
    case "bad":
      return `무엇이든 → ${step.home}`;
  }
}

/** t번째 키까지의 평균 탐색 길이 */
export function avgProbeAt(result: HashTableResult, t: number): number {
  const steps = result.steps.slice(0, t);
  return steps.length === 0 ? 0 : steps.reduce((sum, s) => sum + s.probes, 0) / steps.length;
}

/** 선형 탐사로 확인한 칸 번호 (home부터 차례로) */
export function probedCells(step: InsertStep): number[] {
  return Array.from({ length: step.probes }, (_, i) => (step.home + i) % step.capacity);
}

/** 이 장면의 사물함 벽이 삽입 때와 같은 벽인지 (삽입 뒤 리해시했으면 home·index가 맞지 않는다) */
export function isSameWall(frame: HashFrame): boolean {
  return frame.last !== null && frame.last.capacity === frame.capacity;
}

/** 지금 장면 한 줄 설명 (화면 문구와 aria-live에 함께 쓴다) */
export function describeFrame(result: HashTableResult, t: number): string {
  const frame = result.frames[Math.min(t, result.frames.length - 1)]!;
  const { last } = frame;
  if (!last) {
    return result.config.keys.length === 0
      ? "넣을 키를 추가해 주세요."
      : "실행을 누르면 키를 하나씩 넣어요.";
  }
  const { collision } = result.config;
  const parts = [`키 ${last.key} → 사물함 ${last.home}번`];
  if (!last.collided) parts.push("빈칸에 넣음");
  else if (collision === "chaining") parts.push(`충돌, 같은 칸 ${last.probes}번째에 쌓음`);
  else parts.push(`충돌, ${last.probes - 1}칸 이동해 ${last.index}번에 넣음`);
  let text = `${parts.join(", ")}.`;
  if (last.rehashed) {
    const before = result.frames[frame.t - 1]!.capacity;
    text += ` 사물함을 ${before}칸에서 ${frame.capacity}칸으로 늘리고 모든 키를 다시 넣었어요.`;
  }
  return text;
}
