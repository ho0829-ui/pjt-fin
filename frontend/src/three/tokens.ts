import * as THREE from "three";

/**
 * 토큰을 읽지 못한 환경(테스트)에서만 쓰는 무채색 폴백 2단계.
 * 색 리터럴이 아니라 밝기(0~1)이며, 호출부는 단계 이름(`dark`·`light`)만 고른다.
 */
export const NEUTRAL_FALLBACK = { dark: 0.15, light: 0.85 } as const;
export type NeutralFallback = keyof typeof NEUTRAL_FALLBACK;

/**
 * 런타임 CSS 디자인 토큰 값을 읽어 THREE.Color로 변환한다.
 * 토큰이 없는 테스트 환경에서는 중립 회색 2단계 중 하나로 폴백한다.
 */
export function readCssTokenColor(
  varName: string,
  fallback: NeutralFallback = "dark",
  theme: "dark" | "light" = "dark",
): THREE.Color {
  const color = new THREE.Color();
  if (typeof window !== "undefined" && typeof document !== "undefined") {
    // 3D 재질은 화면 테마와 상관없이 정해 둔 테마의 값을 쓴다(기본은 어두운 테마).
    const probe = document.createElement("div");
    probe.dataset.bsTheme = theme;
    document.documentElement.append(probe);
    const raw = window.getComputedStyle(probe).getPropertyValue(varName).trim();
    probe.remove();
    if (raw) {
      try {
        color.setStyle(raw);
        return color;
      } catch {
        // 해석 실패 시 중립 폴백
      }
    }
  }
  color.setScalar(NEUTRAL_FALLBACK[fallback]);
  return color;
}
