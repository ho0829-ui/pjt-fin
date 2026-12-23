import type * as THREE from "three";

import type { RoomStage } from "./roomStageData";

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

/** 누르면 무언가 일어나는 물체. 실험을 맡은 물체(benchSlug)나 방 모델의 물체(node)를 가리킨다. */
export interface LabSceneSpot {
  id: string;
  benchSlug?: string;
  node?: string;
}

/** 물체 바로 위의 화면 좌표(캔버스 왼쪽 위 기준 px). 화면 밖이면 목록에서 빠진다. */
export interface LabSceneSpotPosition {
  id: string;
  x: number;
  y: number;
}

export interface LabSceneOptions {
  theme?: string | null;
  quality: ActiveQualityTier;
  benches: LabBenchInput[];
  highlightedSlug?: string | null;
  /** 이 실험을 맡은 물체로 카메라가 다가간다. 아직 방에 없으면 가운데 콘솔로 간다. 방 모델이 없으면 무시한다. */
  focusSlug?: string | null;
  /** 정하면 이 물체들만 누를 수 있고 onSelect·onHover가 실험 slug 대신 spot id를 알린다. */
  spots?: LabSceneSpot[];
  onSpotsMove?: (positions: LabSceneSpotPosition[]) => void;
  /** 정하면 방의 물건이 이 순서대로 들어온다. stage개까지 들어와 있는 방으로 시작한다. */
  roomStages?: { stages: readonly RoomStage[]; stage: number };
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
  setSpots(spots: LabSceneSpot[]): void;
  /** 방 모델이 아직 없으면 기억해 두었다가 받은 뒤에 들여온다. */
  setRoomStage(stage: number): void;
  setQuality(quality: ActiveQualityTier): void;
  getStats(): LabSceneStats;
  dispose(): void;
}
