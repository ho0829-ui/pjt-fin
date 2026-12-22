import { ref } from "vue";
import { defineStore } from "pinia";

/**
 * 관심사(T7)를 저장했다는 신호. 단말기 뒤에 떠 있는 캠퍼스처럼 화면을 새로 열지 않는 곳이
 * `savedCount`를 보고 추천만 다시 읽는다. 관심사 값 자체는 두지 않는다.
 */
export const useInterestsStore = defineStore("interests", () => {
  const savedCount = ref(0);

  function markSaved(): void {
    savedCount.value += 1;
  }

  return { savedCount, markSaved };
});
