import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { SIMULATOR_STATE_MAX_BYTES } from "../types";
import {
  DEFAULT_CONFIG,
  type HashKey,
  type HashTableConfig,
  HashTableConfigError,
  hashCode,
  homeIndex,
  MAX_STRING_KEY_LENGTH,
  run,
} from "./engine";
import { toSimulatorState } from "./state";

const bytes = (v: unknown) => new TextEncoder().encode(JSON.stringify(v)).length;

describe("손 계산 기대값 (기본 키 [12, 7, 33, 21, 5], 8칸)", () => {
  it("mod·체이닝(기본값): 5가 21과 같은 5번 칸 → 충돌 1, 평균 탐색 1.2", () => {
    const r = run();
    expect(r.buckets).toEqual([[], [33], [], [], [12], [21, 5], [], [7]]);
    expect(r).toMatchObject({ collisions: 1, avg_probe: 1.2, rehashes: 0, capacity: 8 });
    expect(r.load_factor).toBe(5 / 8);
  });

  it("mod·선형 탐사: 5는 5번이 차 있어 6번으로", () => {
    const r = run({ collision: "linear_probing" });
    expect(r.buckets).toEqual([[], [33], [], [], [12], [21], [5], [7]]);
    expect(r.steps.at(-1)).toMatchObject({ key: 5, home: 5, index: 6, probes: 2, collided: true });
    expect(r).toMatchObject({ collisions: 1, avg_probe: 1.2 });
  });

  it("bad·선형 탐사: 모두 0번에서 출발 → 탐색 1,2,3,4,5 (평균 3), 충돌 4", () => {
    const r = run({ hash: "bad", collision: "linear_probing" });
    expect(r.steps.map((s) => s.probes)).toEqual([1, 2, 3, 4, 5]);
    expect(r.buckets.slice(0, 5)).toEqual([[12], [7], [33], [21], [5]]);
    expect(r).toMatchObject({ collisions: 4, avg_probe: 3 });
  });

  it("bad·체이닝: 0번 칸 한 줄에 모두", () => {
    const r = run({ hash: "bad" });
    expect(r.buckets[0]).toEqual([12, 7, 33, 21, 5]);
    expect(r).toMatchObject({ collisions: 4, avg_probe: 3 });
  });

  it("multiplicative: floor(8 × frac(k × 0.618…)) → 12·33이 3번에서 충돌", () => {
    expect([12, 7, 33, 21, 5].map((k) => homeIndex(k, 8, "multiplicative"))).toEqual([
      3, 2, 3, 7, 0,
    ]);
    const r = run({ hash: "multiplicative" });
    expect(r.buckets).toEqual([[5], [], [7], [12, 33], [], [], [], [21]]);
    expect(r.collisions).toBe(1);
  });
});

describe("경계 규칙 (2026-12-10 결정)", () => {
  it("규칙 3: 적재율이 기준과 같으면 리해시하지 않고, 넘으면 2배로 늘려 넣은 순서대로 다시 넣는다", () => {
    const r = run({ capacity: 4, keys: [1, 2, 3, 4, 5] });
    // 3개 = 0.75 → 그대로, 4개 = 1.0 > 0.75 → 8칸
    expect(r.frames[3]!.capacity).toBe(4);
    expect(r.frames[4]!.capacity).toBe(8);
    expect(r.steps[3]).toMatchObject({ key: 4, home: 0, index: 0, capacity: 4, rehashed: true });
    expect(r.frames[4]!.buckets).toEqual([[], [1], [2], [3], [4], [], [], []]);
    expect(r).toMatchObject({ rehashes: 1, capacity: 8, collisions: 0, avg_probe: 1 });
  });

  it("규칙 4: 선형 탐사·적재율 1.0으로 가득 차면 넣기 전에 리해시", () => {
    const r = run({
      capacity: 4,
      collision: "linear_probing",
      max_load_factor: 1,
      keys: [0, 1, 2, 3, 4],
    });
    expect(r.frames[4]!.capacity).toBe(4); // 4/4 = 1.0은 넘지 않음
    expect(r.steps[4]).toMatchObject({ key: 4, capacity: 8, index: 4, probes: 1, rehashed: true });
    expect(r).toMatchObject({ rehashes: 1, capacity: 8, collisions: 0 });
  });

  it("규칙 5: 리해시로 다시 넣을 때 생긴 충돌·탐색은 세지 않는다", () => {
    // bad·체이닝 4칸: 삽입 충돌 3회(2·3·4번째), 4번째 뒤 리해시 — 다시 넣으며 생긴 충돌 3회는 제외
    const r = run({ capacity: 4, hash: "bad", keys: [1, 2, 3, 4] });
    expect(r.rehashes).toBe(1);
    expect(r.collisions).toBe(3);
    expect(r.avg_probe).toBe((1 + 2 + 3 + 4) / 4);
    expect(r.buckets[0]).toEqual([1, 2, 3, 4]);
  });

  it("규칙 1: mod는 음수 키도 0 이상의 칸", () => {
    expect(homeIndex(-3, 8, "mod")).toBe(5);
    expect(run({ keys: [-3] }).buckets[5]).toEqual([-3]);
  });

  it("규칙 2: 문자열은 Java hashCode (32비트)", () => {
    expect(hashCode("a")).toBe(97);
    expect(hashCode("hello")).toBe(99162322);
    expect(hashCode("polygenelubricants")).toBe(-2147483648); // 32비트 넘침
    expect(homeIndex("polygenelubricants", 8, "mod")).toBe(0);
    expect(homeIndex("a", 8, "mod")).toBe(1);
  });

  it('규칙 6: 같은 키는 에러, 12와 "12"는 다른 키', () => {
    expect(() => run({ keys: [12, 12] })).toThrow(/중복/);
    expect(run({ keys: [12, "12"] }).steps).toHaveLength(2);
  });

  it("키가 없으면 빈 테이블, 평균 0", () => {
    const r = run({ keys: [] });
    expect(r).toMatchObject({ collisions: 0, avg_probe: 0, rehashes: 0, capacity: 8 });
    expect(r.frames).toHaveLength(1);
  });
});

describe("기본값·검증", () => {
  it("DEFAULT_CONFIG가 openapi 스키마 기본값과 같다", () => {
    const schemaPath = resolve(
      import.meta.dirname,
      "../../../../docs/openapi/schemas/experiment-types/hash_table.json",
    );
    const { properties } = JSON.parse(readFileSync(schemaPath, "utf-8"));
    expect(DEFAULT_CONFIG).toEqual({
      capacity: properties.capacity.default,
      hash: properties.hash.default,
      collision: properties.collision.default,
      max_load_factor: properties.max_load_factor.default,
      keys: properties.keys.default,
    });
  });

  it.each([
    [{ capacity: 3 }, /capacity/],
    [{ capacity: 65 }, /capacity/],
    [{ capacity: 8.5 }, /capacity/],
    [{ hash: "sha" }, /해시 함수/],
    [{ collision: "cuckoo" }, /충돌 처리/],
    [{ max_load_factor: 0.4 }, /max_load_factor/],
    [{ max_load_factor: Number.NaN }, /max_load_factor/],
    [{ keys: { a: 1 } }, /배열/],
    [{ keys: Array.from({ length: 65 }, (_, i) => i) }, /0~64/],
    [{ keys: [1.5] }, /안전한 정수/],
    [{ keys: [2 ** 60] }, /안전한 정수/],
    [{ keys: [""] }, /1~10자/],
    [{ keys: ["a".repeat(MAX_STRING_KEY_LENGTH + 1)] }, /1~10자/],
    [{ keys: [null] }, /정수 또는 문자열/],
    [{ keys: [true] }, /정수 또는 문자열/],
  ])("잘못된 설정은 에러 %#", (cfg, message) => {
    expect(() => run(cfg as never)).toThrow(HashTableConfigError);
    expect(() => run(cfg as never)).toThrow(message);
  });

  it("순수 함수: 같은 입력 → 같은 결과, 입력을 바꾸지 않는다", () => {
    const input = structuredClone(DEFAULT_CONFIG);
    const frozen = structuredClone(input);
    expect(run(input)).toEqual(run(input));
    expect(input).toEqual(frozen);
  });

  it("프레임은 서로 다른 배열 (뒤 단계가 앞 프레임을 바꾸지 않는다)", () => {
    const r = run();
    expect(r.frames[1]!.buckets).toEqual([[], [], [], [], [12], [], [], []]);
    expect(r.frames[1]!.pending_keys).toEqual([7, 33, 21, 5]);
  });
});

function rng(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let x = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

// 장비가 바쁘면 기본 5초를 넘을 때가 있어 이 묶음만 제한 시간을 늘린다
describe("불변 조건 (무작위 설정 400개)", { timeout: 20_000 }, () => {
  const rand = rng(20261210);
  const int = (min: number, max: number) => min + Math.floor(rand() * (max - min + 1));
  const hashes = ["mod", "multiplicative", "bad"] as const;
  const policies = ["chaining", "linear_probing"] as const;
  const configs = Array.from({ length: 400 }, (): HashTableConfig => {
    const keys = new Set<HashKey>();
    const n = int(0, 64);
    while (keys.size < n) {
      keys.add(rand() < 0.7 ? int(-500, 500) : `k${int(0, 9999)}`);
    }
    return {
      capacity: int(4, 64),
      hash: hashes[int(0, 2)]!,
      collision: policies[int(0, 1)]!,
      max_load_factor: 0.5 + int(0, 10) / 20,
      keys: [...keys],
    };
  });

  it("모든 키가 정확히 한 번 들어 있고, 각 키는 자기 home(또는 선형 탐사로 그 뒤)에 있다", () => {
    for (const cfg of configs) {
      const r = run(cfg);
      expect(r.buckets.flat().sort()).toEqual([...cfg.keys].sort());
      r.buckets.forEach((bucket, i) => {
        if (cfg.collision === "linear_probing") expect(bucket.length).toBeLessThanOrEqual(1);
        for (const key of bucket) {
          const home = homeIndex(key, r.capacity, cfg.hash);
          if (cfg.collision === "chaining") expect(i).toBe(home);
          // 선형 탐사: home부터 i까지 빈칸 없이 이어진다
          else
            for (let j = home; j !== i; j = (j + 1) % r.capacity)
              expect(r.buckets[j]).toHaveLength(1);
        }
      });
    }
  });

  it("최종 적재율 ≤ 기준, 칸 수 = 처음 × 2^리해시, 프레임 수 = 키 수 + 1", () => {
    for (const cfg of configs) {
      const r = run(cfg);
      expect(r.load_factor).toBeLessThanOrEqual(cfg.max_load_factor);
      expect(r.capacity).toBe(cfg.capacity * 2 ** r.rehashes);
      expect(r.frames).toHaveLength(cfg.keys.length + 1);
      expect(r.collisions).toBe(r.steps.filter((s) => s.collided).length);
      expect(r.avg_probe).toBeGreaterThanOrEqual(cfg.keys.length ? 1 : 0);
      r.frames.forEach((f, t) => {
        expect(f.t).toBe(t);
        expect(f.buckets.flat()).toHaveLength(t);
        expect(f.pending_keys).toEqual(cfg.keys.slice(t));
      });
    }
  });

  it("어느 단계의 simulator_state도 4KB 이내", () => {
    for (const cfg of configs.slice(0, 50)) {
      const r = run(cfg);
      for (let t = 0; t <= cfg.keys.length; t++) {
        expect(bytes(toSimulatorState(r, t))).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
      }
    }
  });
});

describe("simulator_state", () => {
  it("t개를 넣은 뒤의 칸·남은 키를 담는다", () => {
    const state = toSimulatorState(run(), 2);
    expect(state).toEqual({
      type: "hash_table",
      config: DEFAULT_CONFIG,
      t: 2,
      buckets: [[], [], [], [], [12], [], [], [7]],
      pending_keys: [33, 21, 5],
      key_format: "value",
    });
    expect(JSON.parse(JSON.stringify(state))).toEqual(state); // 직렬화 가능
  });

  it.each([
    [Number.NaN, 0],
    [-1, 0],
    [2.9, 2],
    [Number.POSITIVE_INFINITY, 5],
  ])("t=%s → %s (0 이상 정수, 키 수 이하)", (t, expected) => {
    const state = toSimulatorState(run(), t);
    expect(state.t).toBe(expected);
    expect(JSON.parse(JSON.stringify(state)).t).toBe(expected);
  });

  it("긴 문자열 키가 많아 4KB를 넘으면 config.keys 위치로 바꾼다", () => {
    // 한글 10자(30바이트) 키 64개 → 그대로면 config.keys와 겹쳐 4KB를 넘는다
    const keys = Array.from(
      { length: 64 },
      (_, i) => `가나다라마바사아자${String.fromCharCode(0xac00 + i)}`,
    );
    const r = run({ capacity: 4, max_load_factor: 0.5, keys });
    for (const t of [0, 32, 64]) {
      const state = toSimulatorState(r, t);
      expect(state.key_format).toBe("index");
      expect(bytes(state)).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
      // 위치를 되돌리면 원래 키와 같다
      const back = (state.buckets as number[][]).map((b) => b.map((i) => keys[i]));
      expect(back).toEqual(r.frames[t]!.buckets);
      expect((state.pending_keys as number[]).map((i) => keys[i])).toEqual(keys.slice(t));
    }
  });
});
