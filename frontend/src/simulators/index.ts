/**
 * 시뮬레이터 엔진 등록표 (`type_key` → 순수 TS 엔진).
 *
 * - API·과제 config는 부분일 수 있으니 `withDefaults`를 거친 값만 완성형으로 다룬다.
 * - 폼 초기값은 `withDefaults({})`로 복사본을 만든다(`DEFAULT_CONFIG`를 직접 reactive로 묶지 않는다).
 */
import * as cpuScheduler from "./cpu_scheduler";
import * as dbIndex from "./db_index";
import * as hashTable from "./hash_table";
import * as urlJourney from "./url_journey";

export interface SimulatorTypes {
  cpu_scheduler: {
    config: cpuScheduler.CpuSchedulerConfig;
    result: cpuScheduler.CpuSchedulerResult;
    state: cpuScheduler.CpuSchedulerState;
  };
  url_journey: {
    config: urlJourney.UrlJourneyConfig;
    result: urlJourney.UrlJourneyResult;
    state: urlJourney.UrlJourneyState;
  };
  db_index: {
    config: dbIndex.DbIndexConfig;
    result: dbIndex.DbIndexResult;
    state: dbIndex.DbIndexState;
  };
  hash_table: {
    config: hashTable.HashTableConfig;
    result: hashTable.HashTableResult;
    state: hashTable.HashTableState;
  };
}

export type SimulatorTypeKey = keyof SimulatorTypes;
export type SimulatorConfigInput<K extends SimulatorTypeKey> = Partial<SimulatorTypes[K]["config"]>;

export interface SimulatorEntry<K extends SimulatorTypeKey> {
  run(input?: SimulatorConfigInput<K>): SimulatorTypes[K]["result"];
  withDefaults(config?: SimulatorConfigInput<K>): SimulatorTypes[K]["config"];
  validateConfig(config: SimulatorTypes[K]["config"]): void;
  /** rival은 나란히 돌린 상대의 결과. 대결이 있는 시뮬레이터만 쓴다. */
  toSimulatorState(
    result: SimulatorTypes[K]["result"],
    t: number,
    rival?: SimulatorTypes[K]["result"] | null,
  ): SimulatorTypes[K]["state"];
  DEFAULT_CONFIG: SimulatorTypes[K]["config"];
}

export const SIMULATORS: { readonly [K in SimulatorTypeKey]: SimulatorEntry<K> } = {
  cpu_scheduler: {
    run: cpuScheduler.run,
    withDefaults: cpuScheduler.withDefaults,
    validateConfig: cpuScheduler.validateConfig,
    toSimulatorState: cpuScheduler.toSimulatorState,
    DEFAULT_CONFIG: cpuScheduler.DEFAULT_CONFIG,
  },
  url_journey: {
    run: urlJourney.run,
    withDefaults: urlJourney.withDefaults,
    validateConfig: urlJourney.validateConfig,
    toSimulatorState: urlJourney.toSimulatorState,
    DEFAULT_CONFIG: urlJourney.DEFAULT_CONFIG,
  },
  db_index: {
    run: dbIndex.run,
    withDefaults: dbIndex.withDefaults,
    validateConfig: dbIndex.validateConfig,
    toSimulatorState: dbIndex.toSimulatorState,
    DEFAULT_CONFIG: dbIndex.DEFAULT_CONFIG,
  },
  hash_table: {
    run: hashTable.run,
    withDefaults: hashTable.withDefaults,
    validateConfig: hashTable.validateConfig,
    toSimulatorState: hashTable.toSimulatorState,
    DEFAULT_CONFIG: hashTable.DEFAULT_CONFIG,
  },
};

export function isSimulatorTypeKey(v: string): v is SimulatorTypeKey {
  return Object.hasOwn(SIMULATORS, v);
}

export { SIMULATOR_STATE_MAX_BYTES, type SimulatorStateBase } from "./types";
export type {
  CacheToggleConfig,
  CpuSchedulerConfig,
  DbIndexConfig,
  HashTableConfig,
  PanelConfig,
  UrlJourneyConfig,
} from "./config.generated";
