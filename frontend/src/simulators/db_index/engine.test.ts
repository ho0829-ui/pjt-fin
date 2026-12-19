import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { SIMULATOR_STATE_MAX_BYTES } from "../types";
import {
  btreeLevels,
  type DbIndexConfig,
  DbIndexConfigError,
  DEFAULT_CONFIG,
  MAX_FRAMES_PER_PHASE,
  RANDOM_PAGE_COST,
  resultRows,
  run,
} from "./engine";
import { toSimulatorState } from "./state";

const bytes = (v: unknown) => new TextEncoder().encode(JSON.stringify(v)).length;

describe("손 계산 기대값 (기본 100,000행 · 페이지당 100행 → 데이터 1,000페이지, fanout 100)", () => {
  it("인덱스 없음·point(기본값): 전체 1,000페이지 순차 스캔, 시간 1,000", () => {
    const r = run();
    expect(r).toMatchObject({
      data_pages: 1000,
      height: 0,
      pages_read: 1000,
      seq_reads: 1000,
      random_reads: 0,
      relative_time: 1000,
      path: [],
      leaf_range: null,
      visited_pages: [[0, 999]],
      result_rows: 1,
      target: [50000, 50000],
    });
  });

  it("btree·point: 레벨 [1, 10, 1000] → 높이 3, 경로 0→5→500, 3 + 데이터 1 = 4페이지 (시간 16)", () => {
    const r = run({ index: "btree" });
    expect(r).toMatchObject({
      level_nodes: [1, 10, 1000],
      height: 3,
      path: [0, 5, 500],
      leaf_range: [500, 500],
      pages_read: 4,
      seq_reads: 0,
      random_reads: 4,
      relative_time: 16,
      visited_pages: [[500, 500]],
    });
  });

  it("인덱스 없음·range: selectivity와 무관하게 전체 스캔", () => {
    expect(run({ query: "range" }).pages_read).toBe(1000);
    expect(run({ query: "range", selectivity: 0.5 }).relative_time).toBe(1000);
  });

  it("btree·range 1%: 1,000행 = 49,500~50,499 → 리프 495~504 (추가 9) → 3 + 9 + 1,000 = 1,012페이지, 시간 4,048 (전체 스캔보다 느리다)", () => {
    const r = run({ index: "btree", query: "range" });
    expect(r).toMatchObject({
      result_rows: 1000,
      target: [49500, 50499],
      leaf_range: [495, 504],
      pages_read: 1012,
      random_reads: 1012,
      relative_time: 4048,
      visited_pages: [[495, 504]],
    });
    expect(r.relative_time).toBeGreaterThan(run({ query: "range" }).relative_time);
  });

  it("분기점: 0.2%는 인덱스(204페이지, 816)가 빠르고 0.25%는 느리다(256페이지, 1,024)", () => {
    const fast = run({ index: "btree", query: "range", selectivity: 0.002 });
    expect(fast).toMatchObject({ result_rows: 200, leaf_range: [499, 500], pages_read: 204 });
    expect(fast.relative_time).toBe(816);
    const slow = run({ index: "btree", query: "range", selectivity: 0.0025 });
    expect(slow).toMatchObject({ result_rows: 250, leaf_range: [498, 501], pages_read: 256 });
    expect(slow.relative_time).toBe(1024);
  });

  it("fanout 4 · 1,000,000행: 높이 10", () => {
    expect(btreeLevels(1_000_000, 4)).toEqual([1, 4, 16, 62, 245, 977, 3907, 15625, 62500, 250000]);
    expect(run({ rows: 1_000_000, fanout: 4, index: "btree" }).pages_read).toBe(11);
  });

  it("1,000행 · fanout 200: 리프 5개 + 루트 → 높이 2", () => {
    expect(btreeLevels(1000, 200)).toEqual([1, 5]);
  });

  it("데이터 페이지 수는 올림: 1,001행 · 페이지당 10행 → 101페이지", () => {
    expect(run({ rows: 1001, rows_per_page: 10 }).data_pages).toBe(101);
  });
});

describe("경계 규칙 (2026-12-10 결정)", () => {
  it("규칙 5: 결과 행 수는 올림, 최소 1, 부동소수 오차(100,000 × 0.07 = 7000.000…01)는 무시", () => {
    expect(resultRows(100_000, 0.07)).toBe(7000);
    expect(resultRows(100_000, 0.0003)).toBe(30);
    expect(resultRows(3000, 0.29)).toBe(870);
    expect(resultRows(1000, 0.0001)).toBe(1);
    expect(resultRows(1500, 0.001)).toBe(2);
    expect(resultRows(5000, 1)).toBe(5000);
  });

  it("selectivity 1: 모든 행 → 시작 0, 리프 전부", () => {
    const r = run({ rows: 1000, fanout: 10, index: "btree", query: "range", selectivity: 1 });
    expect(r.target).toEqual([0, 999]);
    expect(r.leaf_range).toEqual([0, 99]);
    expect(r.pages_read).toBe(3 + 99 + 1000);
  });

  it("point는 selectivity를 쓰지 않는다", () => {
    expect(run({ index: "btree", selectivity: 1 }).pages_read).toBe(4);
  });

  it("규칙 6: 인덱스 읽기는 무작위 (비용 4)", () => {
    expect(RANDOM_PAGE_COST).toBe(4);
    const r = run({ index: "btree", query: "range", selectivity: 0.3 });
    expect(r.relative_time).toBe(r.random_reads * 4);
  });
});

describe("재생 프레임", () => {
  it("btree·point: 시작 → 루트·중간·리프 → 데이터 (5장면)", () => {
    const r = run({ index: "btree" });
    expect(r.frames.map((f) => f.phase)).toEqual([
      "start",
      "descend",
      "descend",
      "descend",
      "data",
    ]);
    expect(r.frames.map((f) => f.path)).toEqual([[], [0], [0, 5], [0, 5, 500], [0, 5, 500]]);
    expect(r.frames[2]!.leaf_range).toBeNull();
    expect(r.frames[3]!.leaf_range).toEqual([500, 500]);
  });

  it("전체 스캔 1,000페이지는 24장면으로 묶는다", () => {
    const r = run();
    expect(r.frames).toHaveLength(1 + MAX_FRAMES_PER_PHASE);
    expect(r.frames[1]!.visited_pages).toEqual([[0, 41]]);
    expect(r.frames[0]!.visited_pages).toEqual([]);
  });

  it("프레임은 서로 다른 배열 (뒤 장면이 앞 장면을 바꾸지 않는다)", () => {
    const r = run({ index: "btree", query: "range" });
    expect(r.frames[1]!.path).toEqual([0]);
    expect(r.frames[3]!.leaf_range).toEqual([495, 495]);
  });
});

describe("기본값·검증", () => {
  it("DEFAULT_CONFIG가 openapi 스키마 기본값과 같다", () => {
    const schemaPath = resolve(
      import.meta.dirname,
      "../../../../docs/openapi/schemas/experiment-types/db_index.json",
    );
    const { properties } = JSON.parse(readFileSync(schemaPath, "utf-8"));
    expect(DEFAULT_CONFIG).toEqual(
      Object.fromEntries(
        Object.entries(properties).map(([k, v]) => [k, (v as { default: unknown }).default]),
      ),
    );
  });

  it.each([
    [{ rows: 999 }, /rows/],
    [{ rows: 1_000_001 }, /rows/],
    [{ rows: 1000.5 }, /rows/],
    [{ rows: "1000" }, /rows/],
    [{ index: "hash" }, /인덱스/],
    [{ query: "join" }, /조회/],
    [{ selectivity: 0 }, /selectivity/],
    [{ selectivity: 1.1 }, /selectivity/],
    [{ selectivity: Number.NaN }, /selectivity/],
    [{ fanout: 3 }, /fanout/],
    [{ fanout: 201 }, /fanout/],
    [{ rows_per_page: 9 }, /rows_per_page/],
    [{ rows_per_page: 201 }, /rows_per_page/],
  ])("잘못된 설정은 에러 %#", (cfg, message) => {
    expect(() => run(cfg as never)).toThrow(DbIndexConfigError);
    expect(() => run(cfg as never)).toThrow(message);
  });

  it("순수 함수: 같은 입력 → 같은 결과, 입력을 바꾸지 않는다", () => {
    const input = { ...DEFAULT_CONFIG, index: "btree" as const };
    const frozen = structuredClone(input);
    expect(run(input)).toEqual(run(input));
    expect(input).toEqual(frozen);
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

describe("불변 조건 (무작위 설정 400개)", () => {
  const rand = rng(20261210);
  const int = (min: number, max: number) => min + Math.floor(rand() * (max - min + 1));
  const configs: DbIndexConfig[] = Array.from({ length: 400 }, (_, i) => ({
    rows: i % 10 === 0 ? 1_000_000 : int(1000, 1_000_000),
    index: rand() < 0.5 ? "none" : "btree",
    query: rand() < 0.5 ? "point" : "range",
    selectivity: i % 7 === 0 ? 1 : Math.max(0.0001, Math.round(rand() ** 3 * 10000) / 10000),
    fanout: int(4, 200),
    rows_per_page: int(10, 200),
  }));

  it("모든 설정에서 페이지 수·높이·프레임·4KB 규칙을 지킨다", () => {
    for (const config of configs) check(config);
  });

  function check(config: DbIndexConfig) {
    const r = run(config);
    const { rows, fanout, rows_per_page: rpp } = config;
    expect(r.data_pages).toBe(Math.ceil(rows / rpp));
    expect(r.relative_time).toBe(r.seq_reads + r.random_reads * RANDOM_PAGE_COST);
    expect(r.pages_read).toBe(r.seq_reads + r.random_reads);

    if (config.index === "none") {
      expect(r).toMatchObject({ pages_read: r.data_pages, random_reads: 0, height: 0 });
    } else {
      // 높이: fanout^(높이-2) < 리프 수 ≤ fanout^(높이-1)
      const leaves = Math.ceil(rows / fanout);
      expect(r.level_nodes.at(-1)).toBe(leaves);
      expect(r.level_nodes[0]).toBe(1);
      expect(fanout ** (r.height - 1)).toBeGreaterThanOrEqual(leaves);
      if (r.height > 1) expect(fanout ** (r.height - 2)).toBeLessThan(leaves);
      const [a, b] = r.leaf_range!;
      expect(a).toBe(Math.floor(r.target[0] / fanout));
      expect(b).toBe(Math.floor(r.target[1] / fanout));
      expect(r.path.at(-1)).toBe(a);
      expect(r.pages_read).toBe(r.height + (b - a) + r.result_rows);
      expect(r.seq_reads).toBe(0);
    }
    expect(r.target[1] - r.target[0] + 1).toBe(r.result_rows);
    expect(r.target[0]).toBeGreaterThanOrEqual(0);
    expect(r.target[1]).toBeLessThan(rows);

    // 프레임: 개수 상한, t 번호, 읽기 수는 줄지 않고 마지막 = 결과
    expect(r.frames.length).toBeLessThanOrEqual(1 + r.height + 2 * MAX_FRAMES_PER_PHASE);
    r.frames.forEach((f, t) => {
      expect(f.t).toBe(t);
      if (t > 0) expect(f.pages_read).toBeGreaterThan(r.frames[t - 1]!.pages_read);
    });
    expect(r.frames.at(-1)).toMatchObject({ pages_read: r.pages_read, path: r.path });
    for (const t of [0, Math.floor(r.frames.length / 2), r.frames.length - 1]) {
      expect(bytes(toSimulatorState(r, t))).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    }
  }
});

describe("simulator_state", () => {
  it("t번째 프레임의 phase·visited_pages·path를 담는다", () => {
    const r = run({ index: "btree" });
    expect(toSimulatorState(r, 2)).toEqual({
      type: "db_index",
      config: r.config,
      t: 2,
      phase: "descend",
      visited_pages: [],
      path: [0, 5],
      leaf_range: null,
      pages_read: 2,
    });
  });

  it.each([
    [Number.NaN, 0],
    [-3, 0],
    [2.9, 2],
    [Number.POSITIVE_INFINITY, 4],
  ])("t = %d → %d", (t, expected) => {
    const s = toSimulatorState(run({ index: "btree" }), t);
    expect(s.t).toBe(expected);
    expect(JSON.parse(JSON.stringify(s)).t).toBe(expected);
  });

  it("가장 큰 설정(1,000,000행 · 페이지당 10행 · fanout 4 · range 100%)도 4KB 이내", () => {
    const r = run({
      rows: 1_000_000,
      rows_per_page: 10,
      fanout: 4,
      index: "btree",
      query: "range",
      selectivity: 1,
    });
    for (let t = 0; t < r.frames.length; t++) {
      expect(bytes(toSimulatorState(r, t))).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    }
  });
});
