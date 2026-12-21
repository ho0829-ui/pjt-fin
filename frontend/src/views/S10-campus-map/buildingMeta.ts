import { BUILDING_SLUGS, buildingColorVar, type BuildingSlug } from "@/styles/tokens";

const VALID_SLUG_SET = new Set<string>(BUILDING_SLUGS);

export function resolveBuildingColorToken(slug: string): string {
  if (VALID_SLUG_SET.has(slug)) {
    return buildingColorVar(slug as BuildingSlug);
  }
  return "var(--color-line)";
}

export function buildingStatusLabel(status: string): string {
  if (status === "open") return "운영 중";
  if (status === "construction") return "공사 중";
  if (status === "planned") return "예정";
  return status;
}

export function buildingStatusBadge(status: string): string | null {
  if (status === "construction") return "공사 중";
  if (status === "planned") return "예정";
  return null;
}
