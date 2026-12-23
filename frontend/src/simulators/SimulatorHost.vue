<script setup lang="ts">
import { computed, ref } from "vue";

import { EmptyState } from "@/components/states";
import type { SimulatorConfigInput } from "@/simulators";
import type { PanelConfig } from "@/simulators/config.generated";
import CpuSchedulerSimulator from "@/simulators/cpu_scheduler/ui/CpuSchedulerSimulator.vue";
import DbIndexSimulator from "@/simulators/db_index/ui/DbIndexSimulator.vue";
import HashTableSimulator from "@/simulators/hash_table/ui/HashTableSimulator.vue";
import { panelLabFor } from "@/simulators/panel/labs";
import PanelSimulator from "@/simulators/panel/ui/PanelSimulator.vue";
import type { SimulatorState } from "@/simulators/simulatorState";
import UrlJourneySimulator from "@/simulators/url_journey/ui/UrlJourneySimulator.vue";

export interface SimulatorMetrics {
  avg_wait?: number;
  avg_turnaround?: number;
  context_switches?: number;
  [key: string]: number | string | undefined;
}

const props = withDefaults(
  defineProps<{
    typeKey: string;
    /** 직접 조작하는 무대가 있는 단계 카드 실험을 찾는 데 쓴다. */
    slug?: string;
    config: unknown;
    initialTick?: number;
    initialPanelStep?: number;
    /** `getLabState()`로 받아 둔 무대 상태. 화면을 여는 동안만 쓰고 저장하지 않는다. */
    initialLabState?: unknown;
    /** 과제로 열면 카드가 과제의 새 설명이므로 처음부터 펼쳐 둔다. */
    cardsOpen?: boolean;
  }>(),
  {
    slug: undefined,
    initialTick: 0,
    initialPanelStep: 0,
    initialLabState: undefined,
    cardsOpen: false,
  },
);

const emit = defineEmits<{
  stateChange: [state: SimulatorState];
  activity: [];
  metricsChange: [metrics: SimulatorMetrics | null];
}>();

const panelRef = ref<InstanceType<typeof PanelSimulator> | null>(null);
const labRef = ref<{ getLabState?: () => unknown } | null>(null);
const cpuRef = ref<InstanceType<typeof CpuSchedulerSimulator> | null>(null);
const urlJourneyRef = ref<InstanceType<typeof UrlJourneySimulator> | null>(null);
const dbIndexRef = ref<InstanceType<typeof DbIndexSimulator> | null>(null);
const hashTableRef = ref<InstanceType<typeof HashTableSimulator> | null>(null);

const panelLab = computed(() => (props.typeKey === "panel" ? panelLabFor(props.slug) : null));

const panelConfig = computed<PanelConfig>(() => {
  const raw = props.config as Partial<PanelConfig> | null | undefined;
  return {
    steps: Array.isArray(raw?.steps) ? raw.steps : [],
  };
});

const cpuConfig = computed<SimulatorConfigInput<"cpu_scheduler">>(() => {
  const raw = props.config;
  return typeof raw === "object" && raw !== null
    ? (raw as SimulatorConfigInput<"cpu_scheduler">)
    : {};
});

const urlJourneyConfig = computed<SimulatorConfigInput<"url_journey">>(() => {
  const raw = props.config;
  return typeof raw === "object" && raw !== null
    ? (raw as SimulatorConfigInput<"url_journey">)
    : {};
});

const dbIndexConfig = computed<SimulatorConfigInput<"db_index">>(() => {
  const raw = props.config;
  return typeof raw === "object" && raw !== null ? (raw as SimulatorConfigInput<"db_index">) : {};
});

const hashTableConfig = computed<SimulatorConfigInput<"hash_table">>(() => {
  const raw = props.config;
  return typeof raw === "object" && raw !== null ? (raw as SimulatorConfigInput<"hash_table">) : {};
});

function getSimulatorState(): SimulatorState | null {
  if (props.typeKey === "panel") {
    return panelRef.value?.getSimulatorState() ?? null;
  }
  if (props.typeKey === "cpu_scheduler") {
    return cpuRef.value?.getSimulatorState() ?? null;
  }
  if (props.typeKey === "url_journey") {
    return urlJourneyRef.value?.getSimulatorState() ?? null;
  }
  if (props.typeKey === "db_index") {
    return dbIndexRef.value?.getSimulatorState() ?? null;
  }
  if (props.typeKey === "hash_table") {
    return hashTableRef.value?.getSimulatorState() ?? null;
  }
  return null;
}

function handlePanelStateChange(state: SimulatorState): void {
  emit("stateChange", state);
  emit("activity");
}

/** 저장 형식(`last_state`)에 없는 무대의 진행 상태. 다른 단계에 다녀올 때만 쓴다. */
function getLabState(): unknown {
  return labRef.value?.getLabState?.() ?? null;
}

defineExpose({
  getSimulatorState,
  getLabState,
});
</script>

<template>
  <div data-testid="simulator-host">
    <component
      :is="panelLab"
      v-if="panelLab"
      ref="labRef"
      :initial-state="initialLabState"
      @activity="emit('activity')"
    >
      <details class="panel-cards" :open="cardsOpen || initialPanelStep > 0">
        <summary>설명 카드 보기</summary>
        <PanelSimulator
          ref="panelRef"
          :config="panelConfig"
          :initial-step="initialPanelStep"
          @state-change="handlePanelStateChange"
        />
      </details>
    </component>

    <PanelSimulator
      v-else-if="typeKey === 'panel'"
      ref="panelRef"
      :config="panelConfig"
      :initial-step="initialPanelStep"
      @state-change="handlePanelStateChange"
    />

    <CpuSchedulerSimulator
      v-else-if="typeKey === 'cpu_scheduler'"
      ref="cpuRef"
      :initial-config="cpuConfig"
      :initial-tick="initialTick"
      @activity="emit('activity')"
      @metrics-change="emit('metricsChange', $event)"
    />

    <UrlJourneySimulator
      v-else-if="typeKey === 'url_journey'"
      ref="urlJourneyRef"
      :initial-config="urlJourneyConfig"
      :initial-tick="initialTick"
      @activity="emit('activity')"
      @metrics-change="emit('metricsChange', $event ? { ...$event } : null)"
    />

    <DbIndexSimulator
      v-else-if="typeKey === 'db_index'"
      ref="dbIndexRef"
      :initial-config="dbIndexConfig"
      :initial-tick="initialTick"
      @activity="emit('activity')"
      @metrics-change="emit('metricsChange', $event)"
    />

    <HashTableSimulator
      v-else-if="typeKey === 'hash_table'"
      ref="hashTableRef"
      :initial-config="hashTableConfig"
      :initial-tick="initialTick"
      @activity="emit('activity')"
      @metrics-change="emit('metricsChange', $event)"
    />

    <EmptyState
      v-else
      title="이 시뮬레이터는 준비 중이에요"
      description="곧 조작 화면이 열릴 예정이에요. 설명과 퀴즈 결과는 지금도 확인할 수 있어요."
      data-testid="unsupported-simulator"
    />
  </div>
</template>

<style scoped>
.panel-cards > summary {
  margin-bottom: 0.75rem;
  font-weight: 600;
  color: var(--color-ink-muted);
  cursor: pointer;
}
</style>
