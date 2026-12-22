<script setup lang="ts">
import { computed, ref } from "vue";

import { EmptyState } from "@/components/states";
import type { SimulatorConfigInput } from "@/simulators";
import type { PanelConfig } from "@/simulators/config.generated";
import CpuSchedulerSimulator from "@/simulators/cpu_scheduler/ui/CpuSchedulerSimulator.vue";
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
    config: unknown;
    initialTick?: number;
    initialPanelStep?: number;
    predictionSummary?: string | null;
  }>(),
  {
    initialTick: 0,
    initialPanelStep: 0,
    predictionSummary: null,
  },
);

const emit = defineEmits<{
  stateChange: [state: SimulatorState];
  activity: [];
  metricsChange: [metrics: SimulatorMetrics | null];
}>();

const panelRef = ref<InstanceType<typeof PanelSimulator> | null>(null);
const cpuRef = ref<InstanceType<typeof CpuSchedulerSimulator> | null>(null);
const urlJourneyRef = ref<InstanceType<typeof UrlJourneySimulator> | null>(null);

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
  return null;
}

function handlePanelStateChange(state: SimulatorState): void {
  emit("stateChange", state);
  emit("activity");
}

defineExpose({
  getSimulatorState,
});
</script>

<template>
  <div data-testid="simulator-host">
    <PanelSimulator
      v-if="typeKey === 'panel'"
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
      :prediction-summary="predictionSummary"
      @activity="emit('activity')"
      @metrics-change="emit('metricsChange', $event)"
    />

    <!-- url_journey 지표(total_ms 등)는 S13 결과 단계가 아직 표시하지 않아 넘기지 않는다 (빈 지표 카드 방지) -->
    <UrlJourneySimulator
      v-else-if="typeKey === 'url_journey'"
      ref="urlJourneyRef"
      :initial-config="urlJourneyConfig"
      :initial-tick="initialTick"
      :prediction-summary="predictionSummary"
      @activity="emit('activity')"
    />

    <EmptyState
      v-else
      title="이 시뮬레이터는 준비 중이에요"
      description="곧 조작 화면이 열릴 예정이에요. 설명과 퀴즈 결과는 지금도 확인할 수 있어요."
      data-testid="unsupported-simulator"
    />
  </div>
</template>
