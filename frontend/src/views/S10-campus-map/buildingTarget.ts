import type { CampusMapBuilding } from "@/api/campus";
import type { GbEvent } from "@/api/goldenBell";
import type { PlaceholderCheck } from "@/router/readiness";

import { GOLDEN_BELL_SCREEN_NOT_READY, pickGoldenBellState } from "./goldenBellBanner";
import { KST_DATETIME_FORMATTER } from "./kstTime";

export type BuildingTarget = { type: "link"; to: string } | { type: "notice"; message: string };

const FACILITY_ROUTES: Readonly<Record<string, string>> = {
  control_room: "/control-room",
  my_lab: "/my-lab",
  library: "/library",
  lounge: "/lounge",
  conference: "/conference",
};

export const STARTING_NOTICE = "골든벨이 곧 시작해요.";
/** 이동 대상 화면이 아직 자리표시일 때의 안내 */
export const SITE_NOT_READY_NOTICE = "공사 중인 연구동이에요. 곧 문을 열어요.";
/** 공사·예정 부지가 시설(`kind: facility`)일 때 */
export const FACILITY_SITE_NOT_READY_NOTICE = "공사 중인 시설이에요. 곧 문을 열어요.";
export const FACILITY_NOT_READY_NOTICE = "준비 중인 시설이에요.";
export const LAB_NOT_READY_NOTICE = "준비 중인 연구동이에요.";
export const GOLDEN_BELL_NOT_READY_NOTICE = GOLDEN_BELL_SCREEN_NOT_READY;

const ALL_READY: PlaceholderCheck = () => false;

export function formatKstDateTime(iso: string): string | null {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return null;
  return KST_DATETIME_FORMATTER.format(new Date(ts));
}

function findNextScheduledGoldenBell(events: readonly GbEvent[], nowMs: number): GbEvent | null {
  const scheduled = events
    .filter((ev) => {
      if (ev.status !== "scheduled") return false;
      const ts = Date.parse(ev.scheduled_at);
      return !Number.isNaN(ts) && ts >= nowMs;
    })
    .sort((a, b) => Date.parse(a.scheduled_at) - Date.parse(b.scheduled_at) || a.id - b.id);
  return scheduled[0] ?? null;
}

/**
 * 건물 핀·목록 항목을 눌렀을 때의 이동 규칙.
 * - 공사·예정 부지(`status !== "open"`) → S25 (`/campus/sites/:slug`)
 * - 운영 중인 연구동(`kind === "lab"`) → S12 (`/labs/:slug`)
 *   (S11 진입 전환 화면 구현 후 `/campus/enter/${building.slug}` 한 줄만 교체)
 * - 대강당(`module_key === "golden_bell"`) → 진행 중 회차가 있으면 `/golden-bell/:id`,
 *   시작 시각이 지난 `scheduled` 회차(2시간 이내)가 있으면 "곧 시작" 안내, 없으면 다음 예정 안내
 * - 기타 지원 시설 → 각 시설 화면, 미지원 `module_key` → 준비 중 안내
 * - 위 규칙의 결과가 링크인데 그 화면이 아직 자리표시면(`isPlaceholder`) 이동하지 않고 안내로 바꾼다.
 *   `isPlaceholder` 기본값은 "모두 준비됨"이라 순수 함수로 그대로 쓸 수 있다.
 */
export function buildingTarget(
  building: CampusMapBuilding,
  events: readonly GbEvent[] = [],
  nowMs: number = Date.now(),
  isPlaceholder: PlaceholderCheck = ALL_READY,
): BuildingTarget {
  const linkOr = (to: string, notReadyMessage: string): BuildingTarget =>
    isPlaceholder(to) ? { type: "notice", message: notReadyMessage } : { type: "link", to };

  if (building.status !== "open") {
    return linkOr(
      `/campus/sites/${building.slug}`,
      building.kind === "facility" ? FACILITY_SITE_NOT_READY_NOTICE : SITE_NOT_READY_NOTICE,
    );
  }
  if (building.kind === "lab") {
    // S11 진입 전환 화면이 준비되면 `/campus/enter/${building.slug}`로 한 줄만 변경한다.
    return linkOr(`/labs/${building.slug}`, LAB_NOT_READY_NOTICE);
  }
  if (building.module_key === "golden_bell") {
    const state = pickGoldenBellState(events, nowMs);
    if (state?.kind === "live") {
      return linkOr(`/golden-bell/${state.event.id}`, GOLDEN_BELL_NOT_READY_NOTICE);
    }
    if (state?.kind === "starting") {
      return { type: "notice", message: STARTING_NOTICE };
    }
    const nextEvent = findNextScheduledGoldenBell(events, nowMs);
    const nextTime = nextEvent ? formatKstDateTime(nextEvent.scheduled_at) : null;
    return {
      type: "notice",
      message: nextTime
        ? `지금 열린 골든벨이 없어요. 다음 예정: ${nextTime} (KST)`
        : "지금 열린 골든벨이 없어요.",
    };
  }
  const route =
    building.module_key && Object.hasOwn(FACILITY_ROUTES, building.module_key)
      ? FACILITY_ROUTES[building.module_key]
      : undefined;
  return route
    ? linkOr(route, FACILITY_NOT_READY_NOTICE)
    : { type: "notice", message: FACILITY_NOT_READY_NOTICE };
}
