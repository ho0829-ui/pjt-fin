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

export interface LabSceneOptions {
  theme?: string | null;
  quality: ActiveQualityTier;
  benches: LabBenchInput[];
  highlightedSlug?: string | null;
  prefersReducedMotion?: boolean;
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
