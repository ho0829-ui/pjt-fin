import * as cpuScheduler from "./cpu_scheduler";
import * as dbIndex from "./db_index";
import * as hashTable from "./hash_table";
import * as urlJourney from "./url_journey";

export const SIMULATORS = {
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
} as const;

export type SimulatorTypeKey = keyof typeof SIMULATORS;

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
