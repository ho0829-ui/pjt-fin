import { defineStore } from "pinia";
import { computed, ref, watch } from "vue";

import {
  type CampusTime,
  initialCampusTime,
  saveCampusTime,
} from "@/views/S10-campus-map/campusTime";

/**
 * 웹 전체의 밝은·어두운 테마. 캠퍼스 지도의 낮·밤과 같은 값을 쓴다.
 * `<html data-bs-theme>`만 바꾸면 tokens.css와 Bootstrap이 함께 바뀐다.
 */
export const useThemeStore = defineStore("theme", () => {
  const time = ref<CampusTime>(initialCampusTime());
  const theme = computed(() => (time.value === "day" ? "light" : "dark"));

  watch(
    theme,
    (value) => {
      document.documentElement.dataset.bsTheme = value;
    },
    { immediate: true, flush: "sync" },
  );

  function toggle(): void {
    time.value = time.value === "day" ? "night" : "day";
    saveCampusTime(time.value);
  }

  return { time, theme, toggle };
});
