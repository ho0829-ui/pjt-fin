import * as THREE from "three";

const NEUTRAL_FALLBACK_SCALAR = 0.5;

/**
 * 런타임 CSS 디자인 토큰 값을 읽어 THREE.Color로 변환한다.
 * 토큰이 없는 테스트 환경에서는 단일 중립 회색 스칼라로 폴백한다.
 */
export function readCssTokenColor(
  varName: string,
  fallbackScalar = NEUTRAL_FALLBACK_SCALAR,
): THREE.Color {
  const color = new THREE.Color();
  if (typeof window !== "undefined" && typeof document !== "undefined") {
    const raw = window.getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
    if (raw) {
      try {
        color.setStyle(raw);
        return color;
      } catch {
        // 해석 실패 시 중립 스칼라 폴백
      }
    }
  }
  color.setScalar(fallbackScalar);
  return color;
}
