export const BUILDING_SLUGS = [
  "os",
  "network",
  "db",
  "ds",
  "control-room",
  "hall",
  "my-lab",
  "library",
  "lounge",
  "conference",
  "interview-hall",
  "arch",
] as const;

export type BuildingSlug = (typeof BUILDING_SLUGS)[number];

export function buildingColorVar(slug: BuildingSlug): string {
  return `var(--color-building-${slug})`;
}
