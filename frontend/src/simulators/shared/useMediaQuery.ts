import { onBeforeUnmount, onMounted, type Ref, ref } from "vue";

export const REDUCED_MOTION_QUERY = "(prefers-reduced-motion: reduce)";

/** 미디어 쿼리 일치 여부. matchMedia가 없는 환경이면 항상 false */
export function useMediaQuery(query: string): Ref<boolean> {
  const matches = ref(false);
  let media: MediaQueryList | null = null;

  function onChange(event: MediaQueryListEvent): void {
    matches.value = event.matches;
  }

  onMounted(() => {
    if (typeof window.matchMedia !== "function") return;
    media = window.matchMedia(query);
    matches.value = media.matches;
    media.addEventListener?.("change", onChange);
  });
  onBeforeUnmount(() => media?.removeEventListener?.("change", onChange));

  return matches;
}
