import { shallowRef } from "vue";

/**
 * 지금 화면이 홈으로 가기 전에 묻는 창을 여는 함수. 묻지 않는 화면에서는 null이다.
 * 홈 버튼이 등록하고, 상단 로고가 같은 창을 열 때 쓴다.
 */
export const homePrompt = shallowRef<(() => void) | null>(null);
