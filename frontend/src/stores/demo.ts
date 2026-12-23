import { defineStore } from "pinia";
import { ref, shallowRef } from "vue";

import type { CampusShot } from "@/three/createCampusScene";

const STORAGE_KEY = "campus-demo";

/** `/?demo`로 열면 발표 화면이 켜진다. 로그인하고 돌아와도 이 탭에서는 유지된다. */
function openedForDemo(): boolean {
  try {
    if (new URLSearchParams(window.location.search).has("demo")) {
      window.sessionStorage.setItem(STORAGE_KEY, "1");
    }
    return window.sessionStorage.getItem(STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

/** 발표 화면. 켜져 있지 않으면 어떤 화면도 달라지지 않는다. */
export const useDemoStore = defineStore("demo", () => {
  const active = ref(openedForDemo());
  /** 캠퍼스 지도의 카메라. 발표 화면이 정하고 지도가 따른다. */
  const campusShot = shallowRef<CampusShot | null>(null);

  /** 연구실에 물건이 들어온 단계(0~8). 정해져 있으면 빈 방에서 시작해 여기까지 채워 보인다. 기록은 그대로다. */
  const roomStage = ref<number | null>(null);

  function exit(): void {
    active.value = false;
    campusShot.value = null;
    roomStage.value = null;
    try {
      window.sessionStorage.removeItem(STORAGE_KEY);
    } catch {
      // 저장소를 못 써도 이 화면에서는 꺼진다.
    }
  }

  return { active, campusShot, roomStage, exit };
});
