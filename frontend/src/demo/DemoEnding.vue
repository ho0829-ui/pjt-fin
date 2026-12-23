<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";

import ServiceLogo from "@/components/ServiceLogo.vue";
import { detectDeviceQuality } from "@/three/quality";

import type { TechStageHandle } from "./createTechStage";
import { TECH_ICONS } from "./techIcons";

/** 발표의 끝. 쓴 기술의 로고 블록이 분야별로 쌓이고, 다음 장면에서 모두 비키면 인사가 나온다. */
const props = defineProps<{ thanks: boolean }>();

const canvasRef = ref<HTMLCanvasElement | null>(null);
/** 3D를 못 열면 같은 로고를 그림으로 늘어놓는다. */
const flat = ref(false);
const places = ref<({ x: number; y: number } | null)[]>(TECH_ICONS.map(() => null));
const groups = ref<Record<string, { x: number; y: number }>>({});
let stage: TechStageHandle | null = null;
let unmounted = false;

function dropStage(): void {
  stage?.dispose();
  stage = null;
  flat.value = true;
}

watch(
  () => props.thanks,
  (thanks) => stage?.setThanks(thanks),
);

onMounted(async () => {
  try {
    const { quality } = await detectDeviceQuality({ isMobile: false, userPref: "3d" });
    const { createTechStage } = await import("./createTechStage");
    if (unmounted || !canvasRef.value) return;
    if (quality === "2d") {
      flat.value = true;
      return;
    }
    stage = createTechStage(canvasRef.value, {
      quality,
      icons: TECH_ICONS,
      onPlace: (index, x, y) => {
        const now = places.value[index];
        if (now && Math.abs(now.x - x) < 0.5 && Math.abs(now.y - y) < 0.5) return;
        places.value[index] = { x, y };
      },
      onGroup: (name, x, y) => {
        const now = groups.value[name];
        if (now && Math.abs(now.x - x) < 0.5 && Math.abs(now.y - y) < 0.5) return;
        groups.value[name] = { x, y };
      },
      onLost: dropStage,
    });
    stage.setThanks(props.thanks);
  } catch {
    dropStage();
  }
});

onBeforeUnmount(() => {
  unmounted = true;
  stage?.dispose();
  stage = null;
});
</script>

<template>
  <div class="ending" :class="{ 'ending--thanks': thanks }" data-testid="demo-ending">
    <canvas v-show="!flat" ref="canvasRef" class="ending__canvas" aria-hidden="true" />
    <ul v-if="!flat" class="ending__groups">
      <li
        v-for="({ x, y }, name) in groups"
        :key="name"
        :style="{ left: `${x}px`, top: `${y}px` }"
        data-testid="demo-tech-group"
      >
        {{ name }}
      </li>
    </ul>
    <ul class="ending__names" :class="{ 'ending__names--flat': flat }">
      <li
        v-for="(icon, index) in TECH_ICONS"
        :key="icon.name"
        :class="{ 'is-placed': flat || places[index] }"
        :style="
          places[index] && !flat
            ? { left: `${places[index]!.x}px`, top: `${places[index]!.y}px` }
            : undefined
        "
      >
        <svg v-if="flat" viewBox="0 0 24 24" aria-hidden="true">
          <path :d="icon.path" :fill="icon.color" />
        </svg>
        {{ icon.name }}
      </li>
    </ul>
    <Transition name="ending-thanks">
      <div v-if="thanks" class="ending__thanks" data-testid="demo-thanks">
        <ServiceLogo class="ending__logo" />
        <p>감사합니다</p>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.ending {
  position: absolute;
  inset: 0;
  overflow: hidden;
  background: radial-gradient(circle at 50% 38%, white, var(--color-base) 75%);
}

.ending__canvas {
  display: block;
  width: 100%;
  height: 100%;
}

.ending__names {
  padding: 0;
  margin: 0;
  color: var(--color-ink-strong);
  font-size: clamp(1.125rem, 1.6vw, 1.75rem);
  font-weight: 800;
  list-style: none;
  transition: opacity 300ms ease;
}

.ending__names li {
  position: absolute;
  opacity: 0;
  transform: translateX(-50%);
  transition: opacity 500ms ease 450ms;
}

.ending__names li.is-placed {
  opacity: 1;
}

.ending__groups {
  padding: 0;
  margin: 0;
  font-size: clamp(1.125rem, 1.5vw, 1.625rem);
  font-weight: 800;
  list-style: none;
  transition: opacity 300ms ease;
}

.ending__groups li {
  position: absolute;
  padding: 0.25em 1em;
  color: var(--color-ink-strong);
  background-color: color-mix(in srgb, var(--logo-orange) 24%, transparent);
  border-radius: 999px;
  transform: translate(-50%, -50%);
}

.ending--thanks :is(.ending__names, .ending__groups) {
  opacity: 0;
}

.ending__names--flat {
  position: absolute;
  inset: 0;
  display: grid;
  grid-template-columns: repeat(5, 10rem);
  gap: 3rem 2rem;
  place-content: center;
}

.ending__names--flat li {
  position: static;
  display: grid;
  gap: 0.75rem;
  justify-items: center;
  transform: none;
}

.ending__names--flat svg {
  width: 5rem;
  height: 5rem;
}

.ending__thanks {
  position: absolute;
  inset: 0;
  display: grid;
  gap: 2rem;
  place-content: center;
  justify-items: center;
  color: var(--color-ink-strong);
}

.ending__thanks p {
  margin: 0;
  font-size: clamp(4rem, 9vw, 9rem);
  font-weight: 800;
  line-height: 1.1;
  letter-spacing: -0.03em;
}

.ending__logo {
  --logo-word: var(--color-ink-strong);

  font-size: clamp(2rem, 3.4vw, 3.5rem);
}

.ending-thanks-enter-active {
  transition:
    opacity 600ms ease 350ms,
    transform 700ms cubic-bezier(0.2, 1.3, 0.4, 1) 350ms;
}

.ending-thanks-enter-from {
  opacity: 0;
  transform: translateY(1.5rem) scale(0.94);
}

.ending-thanks-leave-active {
  transition: opacity 200ms ease;
}

.ending-thanks-leave-to {
  opacity: 0;
}
</style>
