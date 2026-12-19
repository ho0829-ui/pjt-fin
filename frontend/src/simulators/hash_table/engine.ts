import type { HashTableConfig as HashTableConfigSchema } from "../config.generated";

/**
 * 해시 테이블 시뮬레이터 엔진 (F-SIM, docs/spec/11-experiment-types.md#hash_table).
 * `run(config) → 결과` 순수 함수. 화면·브라우저 API에 의존하지 않는다
 * (콘텐츠 정답 검증 스크립트가 Node에서 같은 엔진을 쓴다 — D29).
 *
 * 명세에 없는 규칙 (2026-12-10 결정, 명세 반영 요청):
 * 1. 해시 함수 (m = 현재 칸 수, h = 키의 정수 해시)
 *    - mod: h mod m (음수도 0 이상의 칸)
 *    - multiplicative: floor(m × frac(|h| × A)), A = (√5 − 1) / 2 (크누스)
 *    - bad: 항상 0번 칸
 * 2. 키의 정수 해시: 정수 키는 그대로, 문자열 키는 31진법 (Java String.hashCode, 32비트 부호 있는 정수)
 * 3. 리해시: 키를 넣은 "뒤" 적재율(키 수 / 칸 수)이 max_load_factor를 "넘으면"(같으면 아님) 칸 수를 2배로 늘리고,
 *    지금까지 넣은 순서대로 다시 넣는다. 칸 수는 64를 넘어도 늘어난다 (키 64개 × 적재율 0.5 → 최대 128칸)
 * 4. 선형 탐사에서 빈칸이 없으면(max_load_factor = 1.0으로 가득 찬 경우) 넣기 "전"에 리해시한다
 * 5. 충돌 = 처음 계산한 칸(home)이 이미 차 있었던 삽입 1회.
 *    탐색 길이 = 삽입 때 확인한 칸 수 (선형 탐사: home부터 빈칸까지, 체이닝: 그 칸 목록 길이 + 1).
 *    avg_probe = 탐색 길이 평균. 리해시로 다시 넣는 것은 충돌·탐색 길이에 세지 않는다
 * 6. 같은 키가 두 번 나오면 에러 (정수 12와 문자열 "12"는 다른 키)
 * 7. 문자열 키는 1~10자 (simulator_state 4KB 상한), 정수 키는 안전한 정수 범위
 * 8. 평균값은 반올림하지 않는다 (표시할 때 반올림)
 */

/** 설정 형식 = openapi 스키마에서 생성된 타입 (손으로 만들지 않는다) */
export type HashTableConfig = HashTableConfigSchema;
export type HashKey = HashTableConfig["keys"][number];
export type HashFunction = HashTableConfig["hash"];
export type CollisionPolicy = HashTableConfig["collision"];

/** 스키마 기본값 (docs/openapi/schemas/experiment-types/hash_table.json, 테스트로 일치 확인) */
export const DEFAULT_CONFIG: HashTableConfig = {
  capacity: 8,
  hash: "mod",
  collision: "chaining",
  max_load_factor: 0.75,
  keys: [12, 7, 33, 21, 5],
};

export const MAX_STRING_KEY_LENGTH = 10;

/** 크누스의 곱셈 상수 */
const KNUTH_A = (Math.sqrt(5) - 1) / 2;

/**
 * 칸 목록. 각 칸은 들어 있는 키 배열 (체이닝은 0개 이상, 선형 탐사는 0개 또는 1개).
 * 두 방식을 같은 형태로 다뤄 화면·상태 직렬화를 하나로 쓴다
 */
export type Buckets = HashKey[][];

/** 키 하나를 넣은 기록 */
export interface InsertStep {
  key: HashKey;
  /** 처음 계산한 칸 (넣을 때의 칸 수 기준) */
  home: number;
  /** 실제로 들어간 칸 (리해시 전) */
  index: number;
  probes: number;
  collided: boolean;
  /** 키가 들어간 테이블의 칸 수 (이 삽입 뒤 리해시 전. home·index의 기준) */
  capacity: number;
  /** 이 삽입 때문에(규칙 3·4) 리해시가 일어났는지 */
  rehashed: boolean;
}

/** 키 t개를 넣은 뒤의 상태 (t = 0 … keys.length) */
export interface HashFrame {
  t: number;
  capacity: number;
  buckets: Buckets;
  /** 아직 넣지 않은 키 (넣는 순서) */
  pending_keys: HashKey[];
  collisions: number;
  rehashes: number;
  /** 직전 삽입 (t = 0이면 null) */
  last: InsertStep | null;
}

export interface HashTableResult {
  /** 기본값을 채운 실제 설정 */
  config: HashTableConfig;
  /** 최종 칸 수 */
  capacity: number;
  buckets: Buckets;
  steps: InsertStep[];
  collisions: number;
  avg_probe: number;
  rehashes: number;
  load_factor: number;
  /** t = 0 … keys.length 의 단계별 상태 (한 단계씩 실행·simulator_state용) */
  frames: HashFrame[];
}

export class HashTableConfigError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "HashTableConfigError";
  }
}

/** 설정 일부만 줘도 동작하게 기본값을 채운다 (공통 규칙: 모든 필드는 기본값이 있다) */
export function withDefaults(config: Partial<HashTableConfig> = {}): HashTableConfig {
  const keys: unknown = config.keys ?? DEFAULT_CONFIG.keys;
  return {
    capacity: config.capacity ?? DEFAULT_CONFIG.capacity,
    hash: config.hash ?? DEFAULT_CONFIG.hash,
    collision: config.collision ?? DEFAULT_CONFIG.collision,
    max_load_factor: config.max_load_factor ?? DEFAULT_CONFIG.max_load_factor,
    // 배열이 아니면(콘텐츠 JSON 오류) 그대로 넘겨 validateConfig가 에러를 내게 한다
    keys: Array.isArray(keys) ? [...(keys as HashKey[])] : (keys as HashKey[]),
  };
}

/** 같은 키 판별용 (정수 12와 문자열 "12"는 다르다) */
const keyId = (key: HashKey) => `${typeof key}:${String(key)}`;

/** 스키마 범위 + 키 형식·중복 검사. 콘텐츠 JSON이 그대로 들어와도 안전하게 */
export function validateConfig(config: HashTableConfig): void {
  const { capacity, hash, collision, max_load_factor, keys } = config;
  if (!Number.isInteger(capacity) || capacity < 4 || capacity > 64) {
    throw new HashTableConfigError("capacity는 4~64 정수");
  }
  if (!["mod", "multiplicative", "bad"].includes(hash)) {
    throw new HashTableConfigError(`알 수 없는 해시 함수: ${String(hash)}`);
  }
  if (!["chaining", "linear_probing"].includes(collision)) {
    throw new HashTableConfigError(`알 수 없는 충돌 처리: ${String(collision)}`);
  }
  if (typeof max_load_factor !== "number" || !(max_load_factor >= 0.5 && max_load_factor <= 1.0)) {
    throw new HashTableConfigError("max_load_factor는 0.5~1.0");
  }
  if (!Array.isArray(keys)) throw new HashTableConfigError("keys는 배열");
  if (keys.length > 64) throw new HashTableConfigError("키는 0~64개");
  const seen = new Set<string>();
  for (const key of keys as unknown[]) {
    if (typeof key === "number") {
      if (!Number.isSafeInteger(key)) {
        throw new HashTableConfigError(`정수 키는 안전한 정수 범위: ${key}`);
      }
    } else if (typeof key === "string") {
      if (key.length < 1 || key.length > MAX_STRING_KEY_LENGTH) {
        throw new HashTableConfigError(`문자열 키는 1~${MAX_STRING_KEY_LENGTH}자: "${key}"`);
      }
    } else {
      throw new HashTableConfigError(`키는 정수 또는 문자열: ${JSON.stringify(key)}`);
    }
    const id = keyId(key);
    if (seen.has(id)) throw new HashTableConfigError(`키 중복: ${JSON.stringify(key)}`);
    seen.add(id);
  }
}

/** 키의 정수 해시 (규칙 2) */
export function hashCode(key: HashKey): number {
  if (typeof key === "number") return key;
  let h = 0;
  for (let i = 0; i < key.length; i++) h = (Math.imul(h, 31) + key.charCodeAt(i)) | 0;
  return h;
}

/** 키가 처음 가는 칸 (규칙 1) */
export function homeIndex(key: HashKey, capacity: number, hash: HashFunction): number {
  const h = hashCode(key);
  switch (hash) {
    case "mod":
      return ((h % capacity) + capacity) % capacity;
    case "multiplicative": {
      const x = Math.abs(h) * KNUTH_A;
      return Math.min(capacity - 1, Math.floor(capacity * (x - Math.floor(x))));
    }
    case "bad":
      return 0;
  }
}

interface Placement {
  home: number;
  index: number;
  probes: number;
  collided: boolean;
}

/** 빈 테이블 위에 키 하나를 놓는다 (buckets를 바꾼다). 선형 탐사에서 빈칸이 없으면 null */
function place(
  buckets: Buckets,
  key: HashKey,
  hash: HashFunction,
  collision: CollisionPolicy,
): Placement | null {
  const capacity = buckets.length;
  const home = homeIndex(key, capacity, hash);
  if (collision === "chaining") {
    const chain = buckets[home]!;
    const placement = { home, index: home, probes: chain.length + 1, collided: chain.length > 0 };
    chain.push(key);
    return placement;
  }
  for (let probes = 1; probes <= capacity; probes++) {
    const index = (home + probes - 1) % capacity;
    if (buckets[index]!.length === 0) {
      buckets[index]!.push(key);
      return { home, index, probes, collided: probes > 1 };
    }
  }
  return null;
}

const emptyBuckets = (capacity: number): Buckets => Array.from({ length: capacity }, () => []);

/** 칸 수를 2배로 늘리고 넣은 순서대로 다시 넣는다 (규칙 3) */
function rehash(inserted: HashKey[], capacity: number, config: HashTableConfig): Buckets {
  const buckets = emptyBuckets(capacity * 2);
  for (const key of inserted) place(buckets, key, config.hash, config.collision);
  return buckets;
}

const cloneBuckets = (buckets: Buckets): Buckets => buckets.map((b) => [...b]);

/** 설정을 받아 키를 모두 넣은 결과를 계산한다 */
export function run(input: Partial<HashTableConfig> = {}): HashTableResult {
  const config = withDefaults(input);
  validateConfig(config);

  let buckets = emptyBuckets(config.capacity);
  const inserted: HashKey[] = [];
  const steps: InsertStep[] = [];
  let collisions = 0;
  let rehashes = 0;
  let totalProbes = 0;

  const frame = (last: InsertStep | null): HashFrame => ({
    t: inserted.length,
    capacity: buckets.length,
    buckets: cloneBuckets(buckets),
    pending_keys: config.keys.slice(inserted.length),
    collisions,
    rehashes,
    last,
  });
  const frames: HashFrame[] = [frame(null)];

  for (const key of config.keys) {
    let rehashed = false;
    let placement = place(buckets, key, config.hash, config.collision);
    if (placement === null) {
      // 규칙 4: 선형 탐사에서 빈칸이 없으면 넣기 전에 리해시
      buckets = rehash(inserted, buckets.length, config);
      rehashes += 1;
      rehashed = true;
      placement = place(buckets, key, config.hash, config.collision)!;
    }
    const capacity = buckets.length;
    inserted.push(key);
    collisions += placement.collided ? 1 : 0;
    totalProbes += placement.probes;

    if (inserted.length / capacity > config.max_load_factor) {
      buckets = rehash(inserted, capacity, config);
      rehashes += 1;
      rehashed = true;
    }
    const step: InsertStep = { key, ...placement, capacity, rehashed };
    steps.push(step);
    frames.push(frame(step));
  }

  return {
    config,
    capacity: buckets.length,
    buckets,
    steps,
    collisions,
    avg_probe: inserted.length === 0 ? 0 : totalProbes / inserted.length,
    rehashes,
    load_factor: inserted.length / buckets.length,
    frames,
  };
}
