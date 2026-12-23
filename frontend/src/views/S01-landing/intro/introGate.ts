import { detectDeviceQuality, SOFTWARE_RENDERER } from "@/three/quality";
import { isMobileViewport } from "@/views/S12-lab/labHelpers";

/**
 * 인트로가 끝난 까닭.
 * - `ended`: 끝까지 봤거나 직접 건너뛰었다.
 * - `unsupported`: 이 브라우저가 3D를 그래픽 장치로 그리지 못한다.
 * - `interrupted`: 불러오기가 늦거나 실패했거나, 너무 느려서 멈췄다.
 */
export type IntroOutcome = "ended" | "unsupported" | "interrupted";

/** 페이지를 새로 열면 처음으로 돌아간다. 저장해 두면 한 번 끊긴 탭에서 새로고침해도 다시 나오지 않는다. */
let autoPlayed = false;

export function markIntroAutoPlayed(): void {
  autoPlayed = true;
}

/** 사이트를 첫 화면 주소로 열었는지. 다른 화면에서 옮겨 온 것(로그아웃 등)과 구분한다. */
function openedAtLanding(): boolean {
  const entry = performance.getEntriesByType?.("navigation")[0];
  return !entry || new URL(entry.name).pathname === "/";
}

/** "인트로 보기"를 내놓을 화면인지. 직접 누르는 것이라 모션 줄이기에서도 볼 수 있다. */
export function canPlayIntro(): boolean {
  return typeof window.matchMedia === "function" && !isMobileViewport();
}

/** 첫 화면을 열거나 새로고침할 때마다 한 번 저절로 튼다. */
export function shouldAutoPlayIntro(): boolean {
  return (
    canPlayIntro() &&
    !window.matchMedia("(prefers-reduced-motion: reduce)").matches &&
    !autoPlayed &&
    openedAtLanding()
  );
}

/** 그래픽 장치 없이 CPU로 그리는 브라우저인지. 이때는 한 장에 몇 초씩 걸려 화면이 멈춘다. */
function drawsInSoftware(): boolean {
  const gl = document.createElement("canvas").getContext("webgl");
  const info = gl?.getExtension("WEBGL_debug_renderer_info");
  const renderer = gl && info ? String(gl.getParameter(info.UNMASKED_RENDERER_WEBGL)) : "";
  gl?.getExtension("WEBGL_lose_context")?.loseContext();
  return SOFTWARE_RENDERER.test(renderer);
}

/**
 * 인트로 화질. 3D를 그릴 수 없으면 null.
 * 등급이 낮거나 알 수 없는 그래픽도 화질을 낮춰 틀어 본다. 실제로 느리면 재생 쪽에서 멈춘다.
 */
export async function introQuality(): Promise<{ bloom: boolean; pixelRatio: number } | null> {
  const { quality, reason } = await detectDeviceQuality({ isMobile: false, userPref: "3d" });
  if (reason === "webgl-unsupported" || drawsInSoftware()) return null;
  const ratio = window.devicePixelRatio || 1;
  if (quality === "high") return { bloom: true, pixelRatio: Math.min(ratio, 1.25) };
  return { bloom: false, pixelRatio: Math.min(ratio, quality === "medium" ? 1 : 0.7) };
}
