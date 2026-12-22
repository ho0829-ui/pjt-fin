import { computed, onBeforeUnmount, ref } from "vue";

import { REDUCED_MOTION_QUERY, useMediaQuery } from "./useMediaQuery";

export const SPEED_OPTIONS = [
  { label: "0.5x", intervalMs: 900 },
  { label: "1x", intervalMs: 450 },
  { label: "2x", intervalMs: 200 },
] as const;

/**
 * 엔진이 미리 계산한 프레임(0 … lastFrame)을 재생한다.
 * lastFrame이 null이면 설정이 잘못된 상태라 재생할 수 없다.
 */
export function useFramePlayback(options: {
  lastFrame: () => number | null;
  initialTick: number;
  onChange: (tick: number, isFinished: boolean) => void;
}) {
  const tick = ref(Math.max(0, Math.trunc(options.initialTick) || 0));
  const playing = ref(false);
  const speedIndex = ref(1);
  const reducedMotion = useMediaQuery(REDUCED_MOTION_QUERY);

  const canPlay = computed(() => (options.lastFrame() ?? 0) > 0);
  const isFinished = computed(() => {
    const last = options.lastFrame();
    return last !== null && tick.value >= last;
  });

  let rafId: number | null = null;
  let lastTime = 0;

  function stop(): void {
    playing.value = false;
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  function moveTo(next: number): void {
    tick.value = next;
    options.onChange(tick.value, isFinished.value);
  }

  function loop(now: number): void {
    const last = options.lastFrame();
    if (!playing.value || last === null) {
      stop();
      return;
    }
    if (now - lastTime >= (SPEED_OPTIONS[speedIndex.value]?.intervalMs ?? 450)) {
      lastTime = now;
      if (tick.value < last) moveTo(tick.value + 1);
      if (tick.value >= last) {
        stop();
        return;
      }
    }
    rafId = requestAnimationFrame(loop);
  }

  function toggle(): void {
    if (playing.value) {
      stop();
      return;
    }
    if (!canPlay.value) return;
    if (isFinished.value) tick.value = 0;
    playing.value = true;
    lastTime = performance.now();
    rafId = requestAnimationFrame(loop);
  }

  function step(): void {
    stop();
    if (canPlay.value && !isFinished.value) moveTo(tick.value + 1);
  }

  function finish(): void {
    stop();
    const last = options.lastFrame();
    if (last !== null) moveTo(last);
  }

  function reset(): void {
    stop();
    moveTo(0);
  }

  onBeforeUnmount(stop);

  return {
    tick,
    playing,
    speedIndex,
    reducedMotion,
    canPlay,
    isFinished,
    toggle,
    step,
    finish,
    reset,
  };
}
