import type { GbEvent } from "@/api/goldenBell";

export const GOLDEN_BELL_UPCOMING_WINDOW_MS = 24 * 60 * 60 * 1000;
export const GOLDEN_BELL_POLL_INTERVAL_MS = 60_000;

export type GoldenBellBannerModel =
  | {
      kind: "live";
      event: GbEvent;
      to: string;
    }
  | {
      kind: "scheduled";
      event: GbEvent;
      kstTime: string;
    };

const KST_TIME_FORMATTER = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

export function formatKstTime(iso: string): string {
  const ts = Date.parse(iso);
  if (Number.isNaN(ts)) return "";
  return KST_TIME_FORMATTER.format(new Date(ts));
}

export function pickGoldenBellBanner(
  events: readonly GbEvent[],
  nowMs: number = Date.now(),
): GoldenBellBannerModel | null {
  const live = events
    .filter((ev) => ev.status === "live")
    .sort((a, b) => Date.parse(a.scheduled_at) - Date.parse(b.scheduled_at) || a.id - b.id);

  if (live[0]) {
    return {
      kind: "live",
      event: live[0],
      to: `/golden-bell/${live[0].id}`,
    };
  }

  const horizonMs = nowMs + GOLDEN_BELL_UPCOMING_WINDOW_MS;
  const upcoming = events
    .filter((ev) => {
      if (ev.status !== "scheduled") return false;
      const ts = Date.parse(ev.scheduled_at);
      return !Number.isNaN(ts) && ts >= nowMs && ts <= horizonMs;
    })
    .sort((a, b) => Date.parse(a.scheduled_at) - Date.parse(b.scheduled_at) || a.id - b.id);

  if (upcoming[0]) {
    return {
      kind: "scheduled",
      event: upcoming[0],
      kstTime: formatKstTime(upcoming[0].scheduled_at),
    };
  }

  return null;
}
