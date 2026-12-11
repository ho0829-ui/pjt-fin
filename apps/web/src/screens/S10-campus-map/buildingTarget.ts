import type { Schemas } from "@/lib/api";

type Building = Schemas["Building"];

export type BuildingTarget = { type: "link"; to: string } | { type: "notice"; message: string };

/** 시설 module_key → 화면 경로 (src/screens/registry.ts) */
const FACILITY_ROUTES: Record<string, string> = {
  control_room: "/control-room",
  my_lab: "/my-lab",
  library: "/library",
  lounge: "/lounge",
  conference: "/conference",
};

/**
 * 핀을 눌렀을 때 갈 곳.
 * - 공사·예정 부지 → S25
 * - 운영 중인 연구동 → S11 진입 전환 (→ S12)
 * - 시설 → module_key의 화면. 대강당은 골든벨 회차 API가 생길 때까지 안내만
 */
export function buildingTarget(building: Building): BuildingTarget {
  if (building.status !== "open") {
    return { type: "link", to: `/campus/sites/${building.slug}` };
  }
  if (building.kind === "lab") {
    return { type: "link", to: `/campus/enter/${building.slug}` };
  }
  if (building.module_key === "golden_bell") {
    return { type: "notice", message: "골든벨 준비 중이에요. 회차가 열리면 여기서 입장해요." };
  }
  const route = building.module_key ? FACILITY_ROUTES[building.module_key] : undefined;
  return route ? { type: "link", to: route } : { type: "notice", message: "준비 중인 시설이에요." };
}
