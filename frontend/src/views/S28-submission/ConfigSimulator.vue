<script setup lang="ts">
import { computed, ref, watch } from "vue";

import SimulatorHost from "@/simulators/SimulatorHost.vue";
import { buildingColorVar } from "@/styles/tokens";
import { typeMeta } from "@/views/S23-conference/galleryQuery";

import { configKey, fullConfig } from "./submissionFormat";

/**
 * S13 ②와 같은 시뮬레이터를 받은 설정으로 연다. 값은 시뮬레이터 안의 설정 칸에서 바꾸고,
 * 바뀐 설정은 `change`로 알린다. 저장은 하지 않는다. 다른 설정을 열려면 `key`를 바꾼다.
 */
const props = defineProps<{
  typeKey: string;
  /** 처음 열 때의 설정. 되돌리기 전까지는 바뀌어도 화면에 반영하지 않는다. */
  config: unknown;
  /** 되돌릴 설정. 없으면 처음 연 설정 */
  resetTo?: unknown;
  resetLabel: string;
}>();

const emit = defineEmits<{
  /** 고칠 곳이 있는 설정이면 null */
  change: [config: unknown];
}>();

const hostRef = ref<InstanceType<typeof SimulatorHost> | null>(null);
const resetCount = ref(0);
/** 지금 화면을 연 설정. 되돌리면 `target`으로 바뀐다. */
const openConfig = ref<unknown>(props.config);
const target = computed(() => fullConfig(props.typeKey, props.resetTo ?? openConfig.value));

/** 재생 중에도 같은 설정이면 같은 객체라 다시 알리지 않는다. */
const current = computed<unknown>(() => {
  const state = hostRef.value?.getSimulatorState();
  return state ? state.config : null;
});
const changed = computed(
  () => current.value === null || configKey(current.value) !== configKey(target.value),
);

const frameStyle = computed(() => {
  const meta = typeMeta(props.typeKey);
  return meta ? { "--exp-accent": buildingColorVar(meta.building) } : undefined;
});

watch(current, (config) => {
  if (hostRef.value) emit("change", config);
});

function reset(): void {
  openConfig.value = target.value;
  resetCount.value += 1;
}
</script>

<template>
  <div class="d-flex flex-column gap-3">
    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2">
      <slot />
      <button
        type="button"
        class="btn btn-outline-light btn-sm"
        :disabled="!changed"
        data-testid="config-reset"
        @click="reset"
      >
        {{ resetLabel }}
      </button>
    </div>
    <div class="panel sim-frame" :style="frameStyle" data-testid="config-simulator">
      <SimulatorHost :key="resetCount" ref="hostRef" :type-key="typeKey" :config="openConfig" />
    </div>
  </div>
</template>

<style scoped>
.sim-frame {
  --sim-side-width: 24rem;

  min-width: 0;
  padding: 1rem;
}

@media (min-width: 992px) {
  .sim-frame {
    padding: 0;
    overflow: hidden;
  }
}
</style>
