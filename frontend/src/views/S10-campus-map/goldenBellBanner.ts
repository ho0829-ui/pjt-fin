import type { GbEvent } from "@/api/goldenBell";

import { KST_TIME_FORMATTER } from "./kstTime";

export const GOLDEN_BELL_UPCOMING_WINDOW_MS = 24 * 60 * 60 * 1000;
/** 시작 시각이 지났는데 아직 `scheduled`인 회차를 "곧 시작"으로 보는 시간 */
export const GOLDEN_BELL_STARTING_GRACE_MS = 2 * 60 * 60 * 1000;
export const GOLDEN_BELL_POLL_INTERVAL_MS = 60_000;
/** 진행 중 회차의 입장 화면(G1)이 아직 준비되지 않았을 때 배너에 보일 안내 */
export const GOLDEN_BELL_SCREEN_NOT_READY = "골든벨 화면은 준비 중이에요.";

const KST_OFFSET_MS = 9 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

export type GoldenBellBannerModel =
  | {
      kind: "live";
      event: GbEvent;
      to: string;
    }
  | {
      /** 시작 시각이 지났지만 아직 `scheduled`인 회차 */
      kind: "starting";
      event: GbEvent;
    }
  | {
      kind: "scheduled";
      event: GbEvent;
      /** "20:30" 또는 KST 날짜가 다르면 "내일 00:05" */
      kstTime: string;
    };

export type GoldenBellState =
  | { kind: "live"; event: GbEvent }
  | { kind: "starting"; event: GbEvent }
  | { kind: "scheduled"; event: GbEvent }
  | null;

export function formatKstTime(iso: string): string {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "";
  return KST_TIME_FORMATTER.format(new Date(ts));
}

/** KST 기준 날짜 번호(1970-01-01 KST = 0). KST에는 일광 절약 시간이 없다. */
function kstDayNumber(ms: number): number {
  return Math.floor((ms + KST_OFFSET_MS) / DAY_MS);
}

/** 예정 회차 시각: 오늘(KST)이면 "HH:mm", 내일이면 "내일 HH:mm" */
export function formatKstScheduleLabel(iso: string, nowMs: number): string {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "";
  const time = KST_TIME_FORMATTER.format(new Date(ts));
  const dayDiff = kstDayNumber(ts) - kstDayNumber(nowMs);
  return dayDiff === 1 ? `내일 ${time}` : time;
}

function byScheduledAtThenId(a: GbEvent, b: GbEvent): number {
  return Date.parse(a.scheduled_at) - Date.parse(b.scheduled_at) || a.id - b.id;
}

/**
 * 캠퍼스 지도(배너·대강당 핀)가 보여 줄 골든벨 회차를 고른다.
 * 1. 진행 중(`live`) — 가장 이른 회차
 * 2. 시작 시각이 지났지만 아직 `scheduled`인 회차(`now - 2h <= scheduled_at < now`) — 가장 최근 회차
 * 3. 24시간 이내 `scheduled` 회차(`now <= scheduled_at <= now + 24h`) — 가장 이른 회차
 */
export function pickGoldenBellState(
  events: readonly GbEvent[],
  nowMs: number = Date.now(),
): GoldenBellState {
  const live = events.filter((ev) => ev.status === "live").sort(byScheduledAtThenId);
  if (live[0]) {
    return { kind: "live", event: live[0] };
  }

  const scheduled = events.filter(
    (ev) => ev.status === "scheduled" && !Number.isNaN(Date.parse(ev.scheduled_at)),
  );

  const startingFromMs = nowMs - GOLDEN_BELL_STARTING_GRACE_MS;
  const starting = scheduled
    .filter((ev) => {
      const ts = Date.parse(ev.scheduled_at);
      return ts >= startingFromMs && ts < nowMs;
    })
    .sort((a, b) => byScheduledAtThenId(b, a));
  if (starting[0]) {
    return { kind: "starting", event: starting[0] };
  }

  const horizonMs = nowMs + GOLDEN_BELL_UPCOMING_WINDOW_MS;
  const upcoming = scheduled
    .filter((ev) => {
      const ts = Date.parse(ev.scheduled_at);
      return ts >= nowMs && ts <= horizonMs;
    })
    .sort(byScheduledAtThenId);
  if (upcoming[0]) {
    return { kind: "scheduled", event: upcoming[0] };
  }

  return null;
}

export function pickGoldenBellBanner(
  events: readonly GbEvent[],
  nowMs: number = Date.now(),
): GoldenBellBannerModel | null {
  const state = pickGoldenBellState(events, nowMs);
  if (!state) return null;
  if (state.kind === "live") {
    return { kind: "live", event: state.event, to: `/golden-bell/${state.event.id}` };
  }
  if (state.kind === "starting") {
    return { kind: "starting", event: state.event };
  }
  return {
    kind: "scheduled",
    event: state.event,
    kstTime: formatKstScheduleLabel(state.event.scheduled_at, nowMs),
  };
}

/** 배너 닫기 상태 키. 종류나 회차가 바뀌면 다시 보인다. */
export function goldenBellBannerKey(banner: GoldenBellBannerModel): string {
  return `${banner.kind}:${banner.event.id}`;
}
