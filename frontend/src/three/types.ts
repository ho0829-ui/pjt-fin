import type * as THREE from "three";

export type LabThemeKey = "engine_room" | "harbor_post_office" | "archive_stacks" | "locker_room";

export type QualityTier = "high" | "medium" | "low" | "2d";
export type ActiveQualityTier = Exclude<QualityTier, "2d">;

export type BenchProgressStatus = "not_started" | "in_progress" | "completed";

export interface LabBenchInput {
  slug: string;
  title: string;
  type_key: string;
  is_flagship?: boolean;
  status: BenchProgressStatus;
}

export interface BenchPlacement {
  index: number;
  x: number;
  z: number;
  rotationY: number;
  scale: number;
  isFlagship: boolean;
}

export interface LabSceneStats {
  calls: number;
  geometries: number;
  textures: number;
  fps: number;
}

/** loading: 모델을 받는 중(장면을 그리지 않음), ready: 모델 표시, fallback: 실패해서 기본 도형으로 표시 */
export type LabModelState = "loading" | "ready" | "fallback";

export interface LabSceneOptions {
  theme?: string | null;
  quality: ActiveQualityTier;
  benches: LabBenchInput[];
  highlightedSlug?: string | null;
  /** 이 실험을 맡은 물체로 카메라가 다가간다. 방 모델이 없으면 무시한다. */
  focusSlug?: string | null;
  prefersReducedMotion?: boolean;
  /** Blender 방 모델을 불러오는 함수. 없으면 처음부터 기본 도형 연구실을 그린다. */
  loadModel?: (renderer: THREE.WebGLRenderer) => Promise<THREE.Group | null>;
  onModelState?: (state: LabModelState) => void;
  onSelect?: (slug: string) => void;
  onHover?: (slug: string | null) => void;
  onContextLost?: () => void;
  onFrame?: (nowMs: number, stats: LabSceneStats) => void;
}

export interface LabSceneHandle {
  setBenches(benches: LabBenchInput[]): void;
  setHighlight(slug: string | null): void;
  setQuality(quality: ActiveQualityTier): void;
  getStats(): LabSceneStats;
  dispose(): void;
}
