import { describe, expect, it } from "vitest";

import {
  isSimulatorTypeKey,
  SIMULATOR_STATE_MAX_BYTES,
  SIMULATORS,
  type SimulatorTypeKey,
} from "./index";

const byteLength = (value: unknown) => new TextEncoder().encode(JSON.stringify(value)).length;

describe("SIMULATORS 등록표", () => {
  it("4개 시뮬레이터 type_key가 모두 등록돼 있고 panel·cache_toggle은 등록되지 않는다", () => {
    const keys = Object.keys(SIMULATORS).sort();
    expect(keys).toEqual(["cpu_scheduler", "db_index", "hash_table", "url_journey"]);

    for (const key of keys) {
      expect(isSimulatorTypeKey(key)).toBe(true);
    }
    expect(isSimulatorTypeKey("panel")).toBe(false);
    expect(isSimulatorTypeKey("cache_toggle")).toBe(false);
    expect(isSimulatorTypeKey("unknown")).toBe(false);
    expect(isSimulatorTypeKey("toString")).toBe(false);
  });

  it("각 엔진의 DEFAULT_CONFIG 실행 상태는 4KB 이하이고 type이 type_key와 같다", () => {
    const entries: [SimulatorTypeKey, () => { type: string }][] = [
      [
        "cpu_scheduler",
        () => {
          const eng = SIMULATORS.cpu_scheduler;
          return eng.toSimulatorState(eng.run(eng.DEFAULT_CONFIG), 0);
        },
      ],
      [
        "url_journey",
        () => {
          const eng = SIMULATORS.url_journey;
          return eng.toSimulatorState(eng.run(eng.DEFAULT_CONFIG), 0);
        },
      ],
      [
        "db_index",
        () => {
          const eng = SIMULATORS.db_index;
          return eng.toSimulatorState(eng.run(eng.DEFAULT_CONFIG), 0);
        },
      ],
      [
        "hash_table",
        () => {
          const eng = SIMULATORS.hash_table;
          return eng.toSimulatorState(eng.run(eng.DEFAULT_CONFIG), 0);
        },
      ],
    ];

    for (const [typeKey, buildState] of entries) {
      const state = buildState();
      expect(state.type).toBe(typeKey);
      expect(byteLength(state)).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    }
  });

  it("각 엔진의 종료 시점(t = Infinity 클램핑) 상태도 4KB 이하이고 type이 type_key와 같다", () => {
    const states = [
      SIMULATORS.cpu_scheduler.toSimulatorState(
        SIMULATORS.cpu_scheduler.run(SIMULATORS.cpu_scheduler.DEFAULT_CONFIG),
        Number.POSITIVE_INFINITY,
      ),
      SIMULATORS.url_journey.toSimulatorState(
        SIMULATORS.url_journey.run(SIMULATORS.url_journey.DEFAULT_CONFIG),
        Number.POSITIVE_INFINITY,
      ),
      SIMULATORS.db_index.toSimulatorState(
        SIMULATORS.db_index.run(SIMULATORS.db_index.DEFAULT_CONFIG),
        Number.POSITIVE_INFINITY,
      ),
      SIMULATORS.hash_table.toSimulatorState(
        SIMULATORS.hash_table.run(SIMULATORS.hash_table.DEFAULT_CONFIG),
        Number.POSITIVE_INFINITY,
      ),
    ];

    expect(states.map((s) => s.type)).toEqual([
      "cpu_scheduler",
      "url_journey",
      "db_index",
      "hash_table",
    ]);
    for (const state of states) {
      expect(byteLength(state)).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    }
  });
});
