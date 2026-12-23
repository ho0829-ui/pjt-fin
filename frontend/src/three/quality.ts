import { getGPUTier, type ModelEntry, type TierResult } from "detect-gpu";

import type { ActiveQualityTier, QualityTier } from "./types";

export const GPU_TIER_CACHE_KEY = "s12-gpu-tier:v2";
export const DETECT_GPU_BENCHMARKS_URL = "/detect-gpu";
export const DETECT_GPU_TIMEOUT_MS = 3000;
export const FPS_WINDOW_MS = 5000;
export const FPS_TARGET_DESKTOP = 50;
export const FPS_TARGET_MOBILE = 25;
export const LOW_QUALITY_FPS_CAP = 30;
export const FPS_TARGET_LOW = 25;
export const FPS_MAX_FRAME_GAP_MS = 500;
/** 500ms 넘는 간격이 이만큼 연속되면 숨은 탭이 아니라 실제로 느린 기기로 보고 판정에 넣는다. */
export const FPS_SLOW_GAP_STREAK = 3;
export const FPS_WARMUP_MS = 1000;
export const MAX_FPS_DOWNGRADES = 2;

export interface QualityInput {
  tier: number | null;
  isMobile: boolean;
  webgl: boolean;
  userPref?: "3d" | "2d" | null;
}

/**
 * 2D로 보내거나 판별 없이 연 이유.
 * - `user-2d`: 사용자가 2D를 골랐다.
 * - `webgl-unsupported`: 브라우저가 WebGL을 지원하지 않는다.
 * - `detect-failed`: 벤치마크 로드 실패·시간 초과·목록에 없는 GPU(FALLBACK).
 * - `low-tier`: 벤치마크가 3D에 부족한 기기(tier 0)로 판별했다.
 */
export type QualityReason = "user-2d" | "webgl-unsupported" | "detect-failed" | "low-tier";

export interface DetectedQualityResult {
  quality: QualityTier;
  tier: number | null;
  gpu?: string;
  reason?: QualityReason;
}

/** 사용자가 3D를 명시적으로 골랐는데 성능을 판별하지 못했을 때 여는 품질. 캐시하지 않는다. */
export const EXPLICIT_3D_FALLBACK_QUALITY: ActiveQualityTier = "medium";

interface CachedGpuTier {
  tier: number;
  isMobile: boolean;
  gpu?: string;
}

/**
 * 기기 성능·WebGL 지원·사용자 선택에 따라 3D 품질 단계를 결정하는 순수 함수 (07 §5).
 */
export function pickQuality(input: QualityInput): QualityTier {
  if (input.userPref === "2d") return "2d";
  if (!input.webgl) return "2d";
  if (input.tier === null || !Number.isFinite(input.tier) || input.tier <= 0) {
    return "2d";
  }
  if (input.tier === 1) return "low";
  if (input.tier === 2) return "medium";
  return input.isMobile ? "medium" : "high";
}

/** 그래픽 장치 없이 CPU로 그리는 렌더러의 이름 */
export const SOFTWARE_RENDERER = /swiftshader|llvmpipe|basic render|software/i;

/**
 * 벤치마크 목록보다 새로 나온 그래픽 카드의 등급. 목록에 없다고 2D로 보내면 최신 컴퓨터일수록 3D를 못 본다.
 * 이름으로 확실히 아는 제품군만 받고, 나머지는 null(전처럼 2D)이다.
 */
export function unlistedGpuTier(gpu: string | undefined): number | null {
  if (!gpu || SOFTWARE_RENDERER.test(gpu)) return null;
  if (/geforce rtx \d{4}|radeon rx \d{4}/i.test(gpu)) return 3;
  // 노트북 내장 그래픽: Core Ultra, 라이젠 AI, 스냅드래곤 X
  if (/intel(\(r\))? (arc|graphics)|radeon(\(tm\))? (\d{3}m|graphics)|adreno.* x\d/i.test(gpu))
    return 2;
  return null;
}

export function stepDownQuality(current: ActiveQualityTier): ActiveQualityTier | null {
  if (current === "high") return "medium";
  if (current === "medium") return "low";
  return null;
}

export function qualityLabel(quality: ActiveQualityTier): string {
  if (quality === "high") return "높음";
  if (quality === "medium") return "중간";
  return "낮음";
}

export function hasWebGLSupport(): boolean {
  if (typeof document === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
    if (!gl) return false;
    const ext = gl.getExtension("WEBGL_lose_context");
    ext?.loseContext();
    return true;
  } catch {
    return false;
  }
}

function readCachedGpuTier(): CachedGpuTier | null {
  try {
    const raw = window.sessionStorage.getItem(GPU_TIER_CACHE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<CachedGpuTier>;
    if (typeof parsed.tier !== "number" || !Number.isFinite(parsed.tier)) return null;
    return {
      tier: parsed.tier,
      isMobile: Boolean(parsed.isMobile),
      gpu: typeof parsed.gpu === "string" ? parsed.gpu : undefined,
    };
  } catch {
    return null;
  }
}

function writeCachedGpuTier(value: CachedGpuTier): void {
  try {
    window.sessionStorage.setItem(GPU_TIER_CACHE_KEY, JSON.stringify(value));
  } catch {
    // sessionStorage 비활성 환경에서는 캐시만 건너뛴다.
  }
}

export async function detectDeviceQuality(options: {
  isMobile: boolean;
  userPref?: "3d" | "2d" | null;
}): Promise<DetectedQualityResult> {
  if (options.userPref === "2d") {
    return { quality: "2d", tier: null, reason: "user-2d" };
  }

  const webgl = hasWebGLSupport();
  if (!webgl) {
    return { quality: "2d", tier: null, reason: "webgl-unsupported" };
  }

  // 자동 진입은 판별 실패를 2D로 보낸다. 사용자가 3D를 명시적으로 골랐으면(버튼·저장된 선택)
  // WebGL이 되는 한 medium으로 열고, 느리면 fps 모니터가 단계적으로 내린다. 어느 쪽도 캐시하지 않는다.
  const detectFailed = (): DetectedQualityResult =>
    options.userPref === "3d"
      ? { quality: EXPLICIT_3D_FALLBACK_QUALITY, tier: null, reason: "detect-failed" }
      : { quality: "2d", tier: null, reason: "detect-failed" };

  const withTierReason = (result: DetectedQualityResult): DetectedQualityResult =>
    result.quality === "2d" ? { ...result, reason: "low-tier" } : result;

  const cached = readCachedGpuTier();
  if (cached) {
    return withTierReason({
      quality: pickQuality({
        tier: cached.tier,
        isMobile: options.isMobile || cached.isMobile,
        webgl: true,
        userPref: options.userPref,
      }),
      tier: cached.tier,
      gpu: cached.gpu,
    });
  }

  let benchmarkLoadFailed = false;
  let timedOut = false;
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  let timerId: ReturnType<typeof setTimeout> | null = null;

  const loadBenchmarks = async (file: string): Promise<ModelEntry[]> => {
    try {
      const res = await fetch(`${DETECT_GPU_BENCHMARKS_URL}/${file}`, {
        signal: controller?.signal,
      });
      if (!res.ok) {
        throw new Error(`Benchmark HTTP ${res.status}`);
      }
      const contentType = res.headers.get("content-type") ?? "";
      if (!contentType.toLowerCase().includes("application/json")) {
        throw new Error(`Unexpected benchmark content-type: ${contentType}`);
      }
      const parsed: unknown = await res.json();
      if (!Array.isArray(parsed) || typeof parsed[0] !== "string") {
        throw new Error("Invalid benchmark payload format");
      }
      const versionHeader = parsed.shift() as string;
      const majorVersion = Number.parseInt(versionHeader.split(".")[0] ?? "", 10);
      if (!Number.isFinite(majorVersion) || majorVersion < 4) {
        throw new Error(`Unsupported benchmark version: ${versionHeader}`);
      }
      return parsed as ModelEntry[];
    } catch (err) {
      benchmarkLoadFailed = true;
      throw err;
    }
  };

  try {
    const tierPromise = getGPUTier({
      benchmarksURL: DETECT_GPU_BENCHMARKS_URL,
      override: { loadBenchmarks },
    });
    const timeoutPromise = new Promise<null>((resolve) => {
      timerId = setTimeout(() => {
        timedOut = true;
        controller?.abort();
        resolve(null);
      }, DETECT_GPU_TIMEOUT_MS);
    });

    const result: TierResult | null = await Promise.race([tierPromise, timeoutPromise]);
    // 시간 초과 뒤 늦게 끝난 판별 결과는 무시하고 캐시하지 않는다.
    if (result !== null && !timedOut && result.type === "WEBGL_UNSUPPORTED") {
      return { quality: "2d", tier: null, reason: "webgl-unsupported" };
    }
    if (timedOut || result === null || benchmarkLoadFailed || result.type === "SSR") {
      return detectFailed();
    }
    const tier = result.type === "FALLBACK" ? unlistedGpuTier(result.gpu) : result.tier;
    if (tier === null) return detectFailed();

    const entry: CachedGpuTier = {
      tier,
      isMobile: Boolean(result.isMobile),
      gpu: result.gpu,
    };
    writeCachedGpuTier(entry);

    return withTierReason({
      quality: pickQuality({
        tier,
        isMobile: options.isMobile || Boolean(result.isMobile),
        webgl: true,
        userPref: options.userPref,
      }),
      tier,
      gpu: result.gpu,
    });
  } catch {
    return detectFailed();
  } finally {
    if (timerId !== null) {
      clearTimeout(timerId);
    }
  }
}

export interface FpsMonitorOptions {
  isMobile: boolean;
  initialQuality: ActiveQualityTier;
  onDowngrade: (nextQuality: ActiveQualityTier) => void;
  onSuggest2D: () => void;
}

export interface FpsMonitor {
  recordFrame(nowMs: number): void;
  reset(): void;
  getState(): { quality: ActiveQualityTier; downgrades: number; suggested2D: boolean };
}

/**
 * 5초 평균 fps가 목표(데스크톱 50 / 모바일 25 / low 25) 미만이면 단계적으로 품질을 낮춘다.
 * - 장면 시작 후 첫 1초(셰이더 컴파일 구간)는 판정에서 제외한다.
 * - 직전 프레임과 간격이 500ms를 넘거나 탭이 숨겨지면 현재 창을 버리고 새로 시작한다.
 *   단, 500ms 넘는 간격이 3회 이상 연속되면 실제로 느린 기기로 보고 판정에 넣는다.
 * - 최대 2회 하향하며, "낮음"에서도 25fps 미만일 때만 자동 전환 없이 2D 제안을 1회 호출한다.
 */
export function createFpsMonitor(options: FpsMonitorOptions): FpsMonitor {
  let quality: ActiveQualityTier = options.initialQuality;
  let downgrades = 0;
  let suggested2D = false;
  let firstFrameMs: number | null = null;
  let warmedUp = false;
  let windowStartMs: number | null = null;
  let lastFrameMs: number | null = null;
  let frames = 0;
  let longGapStreak = 0;

  function currentTargetFps(): number {
    if (quality === "low") return FPS_TARGET_LOW;
    return options.isMobile ? FPS_TARGET_MOBILE : FPS_TARGET_DESKTOP;
  }

  function resetWindow(): void {
    windowStartMs = null;
    lastFrameMs = null;
    frames = 0;
    longGapStreak = 0;
  }

  return {
    recordFrame(nowMs: number): void {
      if (firstFrameMs === null) {
        firstFrameMs = nowMs;
        lastFrameMs = nowMs;
        return;
      }

      // 장면 시작 뒤 첫 1초(셰이더 컴파일) 구간은 판정에서 제외한다.
      if (!warmedUp) {
        if (nowMs - firstFrameMs < FPS_WARMUP_MS) {
          lastFrameMs = nowMs;
          return;
        }
        warmedUp = true;
        windowStartMs = nowMs;
        lastFrameMs = nowMs;
        frames = 0;
        return;
      }

      // 단발로 프레임 간격이 500ms를 넘으면(탭 전환·일시 정지) 현재 창을 버리고 새 창을 시작한다.
      // 같은 간격이 3회 이상 연속되면 실제로 느린 기기(2fps 미만)이므로 버리지 않고 판정에 넣는다.
      if (lastFrameMs !== null && nowMs - lastFrameMs > FPS_MAX_FRAME_GAP_MS) {
        longGapStreak += 1;
        if (longGapStreak < FPS_SLOW_GAP_STREAK) {
          windowStartMs = nowMs;
          lastFrameMs = nowMs;
          frames = 0;
          return;
        }
      } else {
        longGapStreak = 0;
      }

      if (windowStartMs === null) {
        windowStartMs = nowMs;
        lastFrameMs = nowMs;
        frames = 0;
        return;
      }

      lastFrameMs = nowMs;
      frames += 1;
      const elapsed = nowMs - windowStartMs;
      if (elapsed < FPS_WINDOW_MS) return;

      const avgFps = (frames * 1000) / elapsed;
      windowStartMs = nowMs;
      frames = 0;

      if (avgFps < currentTargetFps()) {
        const next = downgrades < MAX_FPS_DOWNGRADES ? stepDownQuality(quality) : null;
        if (next !== null) {
          downgrades += 1;
          quality = next;
          options.onDowngrade(next);
        } else if (!suggested2D) {
          suggested2D = true;
          options.onSuggest2D();
        }
      }
    },
    reset(): void {
      resetWindow();
    },
    getState() {
      return { quality, downgrades, suggested2D };
    },
  };
}
