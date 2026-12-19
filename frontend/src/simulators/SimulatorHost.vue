<script setup lang="ts">
import { computed, ref } from "vue";

import { EmptyState } from "@/components/states";
import type { PanelConfig } from "@/simulators/config.generated";
import PanelSimulator from "@/simulators/panel/ui/PanelSimulator.vue";
import type { SimulatorState } from "@/simulators/simulatorState";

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
  metricsChange: [metrics: SimulatorMetrics | null];
}>();

const panelRef = ref<InstanceType<typeof PanelSimulator> | null>(null);

const panelConfig = computed<PanelConfig>(() => {
  const raw = props.config as Partial<PanelConfig> | null | undefined;
  return {
    steps: Array.isArray(raw?.steps) ? raw.steps : [],
  };
});

function getSimulatorState(): SimulatorState | null {
  if (props.typeKey === "panel") {
    return panelRef.value?.getSimulatorState() ?? null;
  }
  return null;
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
      @state-change="emit('stateChange', $event)"
    />

    <div
      v-else-if="typeKey === 'cpu_scheduler'"
      class="p-3 text-ink-muted"
      data-testid="cpu-simulator-placeholder"
    >
      CPU 스케줄링 시뮬레이터 준비 중
    </div>

    <EmptyState
      v-else
      title="이 시뮬레이터는 준비 중이에요"
      description="곧 조작 화면이 열릴 예정이에요. 설명과 퀴즈 결과는 지금도 확인할 수 있어요."
      data-testid="unsupported-simulator"
    />
  </div>
</template>
