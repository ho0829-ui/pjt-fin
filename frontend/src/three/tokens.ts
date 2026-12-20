import * as THREE from "three";

export interface HslTuple {
  h: number;
  s: number;
  l: number;
}

/**
 * 런타임 CSS 디자인 토큰 값을 읽어 THREE.Color로 변환한다.
 * 코드에 HEX·rgb() 리터럴을 쓰지 않고, 토큰이 없는 환경(테스트)에서만 HSL 폴백을 사용한다.
 */
export function readCssTokenColor(varName: string, fallbackHsl: HslTuple): THREE.Color {
  const color = new THREE.Color();
  if (typeof window !== "undefined" && typeof document !== "undefined") {
    const raw = window.getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
    if (raw) {
      try {
        color.setStyle(raw);
        return color;
      } catch {
        // 해석 실패 시 HSL 폴백
      }
    }
  }
  color.setHSL(fallbackHsl.h, fallbackHsl.s, fallbackHsl.l);
  return color;
}
