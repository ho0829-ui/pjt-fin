import { detectDeviceQuality } from "@/three/quality";
import { isMobileViewport } from "@/views/S12-lab/labHelpers";

export const INTRO_SEEN_KEY = "s01-intro-seen:v1";

function introSeen(): boolean {
  try {
    return window.sessionStorage.getItem(INTRO_SEEN_KEY) !== null;
  } catch {
    // 기억할 수 없으면 화면을 옮길 때마다 다시 나오므로 본 것으로 친다.
    return true;
  }
}

export function markIntroSeen(): void {
  try {
    window.sessionStorage.setItem(INTRO_SEEN_KEY, "1");
  } catch {
    // 저장할 수 없는 환경에서는 처음부터 자동으로 틀지 않는다.
  }
}

/** 인트로를 틀 수 있는 화면인지. 작은 화면과 모션 줄이기에서는 첫 화면을 바로 보여 준다. */
export function canPlayIntro(): boolean {
  if (typeof window.matchMedia !== "function") return false;
  return !window.matchMedia("(prefers-reduced-motion: reduce)").matches && !isMobileViewport();
}

/** 탭마다 처음 한 번만 자동으로 튼다. */
export function shouldAutoPlayIntro(): boolean {
  return canPlayIntro() && !introSeen();
}

/** 인트로 화질. 캠퍼스 지도를 3D로 못 여는 기기면 null */
export async function introQuality(): Promise<{ bloom: boolean; pixelRatio: number } | null> {
  const { quality } = await detectDeviceQuality({ isMobile: false });
  if (quality === "2d" || quality === "low") return null;
  const ratio = window.devicePixelRatio || 1;
  return quality === "high"
    ? { bloom: true, pixelRatio: Math.min(ratio, 1.5) }
    : { bloom: false, pixelRatio: Math.min(ratio, 1) };
}
