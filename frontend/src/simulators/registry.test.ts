import { describe, expect, it } from "vitest";

import * as cpuScheduler from "./cpu_scheduler";
import * as dbIndex from "./db_index";
import * as hashTable from "./hash_table";
import {
  isSimulatorTypeKey,
  SIMULATOR_STATE_MAX_BYTES,
  SIMULATORS,
  type SimulatorConfigInput,
  type SimulatorTypeKey,
  type SimulatorTypes,
} from "./index";
import * as urlJourney from "./url_journey";

const byteLength = (value: unknown) => new TextEncoder().encode(JSON.stringify(value)).length;

function step<K extends SimulatorTypeKey>(
  k: K,
  cfg: SimulatorConfigInput<K>,
  t: number,
): SimulatorTypes[K]["state"] {
  const entry = SIMULATORS[k];
  return entry.toSimulatorState(entry.run(cfg), t);
}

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

  it("4개 엔진의 5개 멤버가 각 엔진 모듈의 실제 export와 동일한 참조다", () => {
    const expectedModules = {
      cpu_scheduler: cpuScheduler,
      url_journey: urlJourney,
      db_index: dbIndex,
      hash_table: hashTable,
    } as const;

    for (const [key, mod] of Object.entries(expectedModules) as [
      SimulatorTypeKey,
      (typeof expectedModules)[SimulatorTypeKey],
    ][]) {
      const entry = SIMULATORS[key];
      expect(entry.run).toBe(mod.run);
      expect(entry.withDefaults).toBe(mod.withDefaults);
      expect(entry.validateConfig).toBe(mod.validateConfig);
      expect(entry.toSimulatorState).toBe(mod.toSimulatorState);
      expect(entry.DEFAULT_CONFIG).toBe(mod.DEFAULT_CONFIG);
    }
  });

  it("각 엔진의 DEFAULT_CONFIG 실행 상태는 4KB 이하이고 type이 type_key와 같다", () => {
    const keys: SimulatorTypeKey[] = ["cpu_scheduler", "url_journey", "db_index", "hash_table"];

    for (const typeKey of keys) {
      const state = step(typeKey, SIMULATORS[typeKey].DEFAULT_CONFIG, 0);
      expect(state.type).toBe(typeKey);
      expect(byteLength(state)).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    }
  });

  it("각 엔진의 종료 시점(t = Infinity 클램핑) 상태도 4KB 이하이고 type이 type_key와 같다", () => {
    const keys: SimulatorTypeKey[] = ["cpu_scheduler", "url_journey", "db_index", "hash_table"];
    const states = keys.map((typeKey) =>
      step(typeKey, SIMULATORS[typeKey].DEFAULT_CONFIG, Number.POSITIVE_INFINITY),
    );

    expect(states.map((s) => s.type)).toEqual(keys);
    for (const state of states) {
      expect(byteLength(state)).toBeLessThanOrEqual(SIMULATOR_STATE_MAX_BYTES);
    }
  });

  it("제네릭 type_key로 run→toSimulatorState를 호출할 수 있고, 맞지 않는 키·설정은 컴파일 오류로 막힌다", () => {
    expect(step("cpu_scheduler", { algorithm: "RR" }, 0).type).toBe("cpu_scheduler");
    expect(step("url_journey", { keep_alive: true }, 0).type).toBe("url_journey");
    expect(step("db_index", { index: "btree" }, 0).type).toBe("db_index");
    expect(step("hash_table", { collision: "linear_probing" }, 0).type).toBe("hash_table");

    // 아래 호출은 컴파일 타임 타입 검증 전용이며 실행하지 않는다.
    const invalidTypeUsages = () => {
      // @ts-expect-error db_index에는 cpu_scheduler 전용 필드 algorithm을 넘길 수 없다
      step("db_index", { algorithm: "RR" }, 0);
      // @ts-expect-error cpu_scheduler에는 db_index 전용 필드 fanout을 넘길 수 없다
      step("cpu_scheduler", { fanout: 10 }, 0);
      // @ts-expect-error panel은 등록된 시뮬레이터 키가 아니다
      step("panel", {}, 0);
      // @ts-expect-error 다른 엔진의 설정 객체를 validateConfig에 넘길 수 없다
      SIMULATORS.hash_table.validateConfig(SIMULATORS.cpu_scheduler.DEFAULT_CONFIG);
    };

    expect(typeof invalidTypeUsages).toBe("function");
  });
});
