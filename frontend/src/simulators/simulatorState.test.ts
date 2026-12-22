import { describe, expect, it } from "vitest";

import { SIMULATORS } from "./index";
import { simulatorMetricBoxes } from "./metricBoxes";
import { formatSimulatorStateSummary, type SimulatorState } from "./simulatorState";

describe("formatSimulatorStateSummary", () => {
  it("db_index·hash_table 설정을 내부 값이 아니라 화면 이름으로 보여 준다", () => {
    const db = SIMULATORS.db_index;
    const range = db.toSimulatorState(db.run({ index: "btree", query: "range" }), 0);
    expect(formatSimulatorStateSummary(range)).toBe("B+트리 · 범위 조회 · 읽은 페이지 0");
    const point = db.toSimulatorState(db.run({ index: "none", query: "point" }), 0);
    expect(formatSimulatorStateSummary(point)).toBe("인덱스 없음 · 한 건 조회 · 읽은 페이지 0");

    const ht = SIMULATORS.hash_table;
    const chaining = ht.toSimulatorState(ht.run(), 2);
    expect(formatSimulatorStateSummary(chaining)).toBe("나머지 (mod) · 체이닝 · t=2");
    const probing = ht.toSimulatorState(
      ht.run({ hash: "multiplicative", collision: "linear_probing" }),
      1,
    );
    expect(formatSimulatorStateSummary(probing)).toBe("곱셈 (multiplicative) · 선형 탐사 · t=1");
  });

  it("url_journey 단계도 화면 이름으로 보여 준다", () => {
    const url = SIMULATORS.url_journey;
    const result = url.run();
    expect(formatSimulatorStateSummary(url.toSimulatorState(result, 0))).toBe(
      "TLS 1.3 · DNS 조회 · t=0ms",
    );
    expect(formatSimulatorStateSummary(url.toSimulatorState(result, result.total_ms))).toBe(
      `TLS 1.3 · 완료 · t=${result.total_ms}ms`,
    );
  });

  it("요약을 만들어도 조교에게 보내는 상태 값은 그대로다", () => {
    const db = SIMULATORS.db_index;
    const state = db.toSimulatorState(db.run({ index: "btree", query: "range" }), 1);
    const before = JSON.stringify(state);
    formatSimulatorStateSummary(state);
    expect(JSON.stringify(state)).toBe(before);
    expect(state.config).toMatchObject({ index: "btree", query: "range" });
  });

  it("이름표에 없는 값은 받은 그대로 보여 준다", () => {
    const odd = {
      type: "hash_table",
      config: { hash: "constructor", collision: "cuckoo" },
      t: 3,
    } as unknown as SimulatorState;
    expect(formatSimulatorStateSummary(odd)).toBe("constructor · cuckoo · t=3");
  });
});

describe("simulatorMetricBoxes", () => {
  const boxes = (metrics: Record<string, unknown> | null) =>
    simulatorMetricBoxes(metrics).map(({ label, value }) => [label, value]);

  it("세 시뮬레이터의 엔진 결과를 화면 이름과 단위로 보여 준다", () => {
    // url_journey 화면은 요청별 시간을 풀어서 넘긴다 (값 연결은 S13 테스트가 지킨다)
    expect(boxes({ total_ms: 1450, request_1_ms: 1250, request_2_ms: 200 })).toEqual([
      ["총 시간", "1,450ms"],
      ["요청 1 · HTML", "1,250ms"],
      ["요청 2 · 리소스", "200ms"],
    ]);
    expect(
      boxes({ ...SIMULATORS.db_index.run({ index: "btree", query: "range", selectivity: 0.01 }) }),
    ).toEqual([
      ["읽은 페이지", "1,012쪽"],
      ["상대 소요 시간", "4,048"],
    ]);
    expect(boxes({ ...SIMULATORS.hash_table.run() })).toEqual([
      ["충돌", "1회"],
      ["평균 탐색 길이", "1.20"],
      ["리해시", "0회"],
    ]);
  });

  it("지표가 없거나 숫자가 아니면 건너뛴다", () => {
    expect(boxes(null)).toEqual([]);
    expect(boxes({ avg_wait: 4, total_ms: Number.NaN, collisions: "1" })).toEqual([]);
  });
});
