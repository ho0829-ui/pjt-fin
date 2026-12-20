import { describe, expect, it } from "vitest";

import type { GbEvent } from "@/api/goldenBell";

import {
  formatKstScheduleLabel,
  formatKstTime,
  GOLDEN_BELL_STARTING_GRACE_MS,
  GOLDEN_BELL_UPCOMING_WINDOW_MS,
  goldenBellBannerKey,
  pickGoldenBellBanner,
} from "./goldenBellBanner";

function makeEvent(overrides: Partial<GbEvent>): GbEvent {
  return {
    id: 1,
    title: "CS 골든벨",
    scheduled_at: "2026-12-20T12:00:00Z",
    status: "scheduled",
    question_count: 10,
    time_limit_sec: 15,
    participant_count: 24,
    join_url: "https://external.example.com/gb/1",
    ...overrides,
  };
}

const iso = (ms: number) => new Date(ms).toISOString();

describe("pickGoldenBellBanner", () => {
  const nowMs = Date.parse("2026-12-20T09:00:00Z"); // 18:00 KST

  it("uses named constants: 24h upcoming window and 2h starting grace", () => {
    expect(GOLDEN_BELL_UPCOMING_WINDOW_MS).toBe(24 * 60 * 60 * 1000);
    expect(GOLDEN_BELL_STARTING_GRACE_MS).toBe(2 * 60 * 60 * 1000);
  });

  it("prioritizes live event over scheduled events and uses internal route", () => {
    const events = [
      makeEvent({
        id: 2,
        title: "예정 회차",
        status: "scheduled",
        scheduled_at: "2026-12-20T10:00:00Z",
      }),
      makeEvent({
        id: 4,
        title: "지난 예정 회차",
        status: "scheduled",
        scheduled_at: "2026-12-20T08:30:00Z",
      }),
      makeEvent({ id: 5, title: "진행 회차", status: "live", participant_count: 37 }),
    ];

    const banner = pickGoldenBellBanner(events, nowMs);
    expect(banner).toEqual({
      kind: "live",
      event: events[2],
      to: "/golden-bell/5",
    });
  });

  it("returns earliest scheduled event within 24 hours formatted in KST", () => {
    const events = [
      makeEvent({
        id: 3,
        title: "20시간 뒤",
        status: "scheduled",
        scheduled_at: "2026-12-21T05:00:00Z",
      }),
      makeEvent({
        id: 2,
        title: "2시간 뒤",
        status: "scheduled",
        scheduled_at: "2026-12-20T11:00:00Z",
      }),
    ];

    const banner = pickGoldenBellBanner(events, nowMs);
    expect(banner).toEqual({
      kind: "scheduled",
      event: events[1],
      kstTime: "20:00",
    });
  });

  it("ignores scheduled events more than 24 hours away, ended, or started more than 2 hours ago", () => {
    const events = [
      makeEvent({
        id: 1,
        title: "25시간 뒤",
        status: "scheduled",
        scheduled_at: "2026-12-21T10:00:00Z",
      }),
      makeEvent({
        id: 2,
        title: "종료 회차",
        status: "ended",
        scheduled_at: "2026-12-20T09:30:00Z",
      }),
      makeEvent({
        id: 3,
        title: "2시간 넘게 지난 예정",
        status: "scheduled",
        scheduled_at: iso(nowMs - GOLDEN_BELL_STARTING_GRACE_MS - 1),
      }),
    ];

    expect(pickGoldenBellBanner(events, nowMs)).toBeNull();
  });

  it("shows a scheduled event exactly at now + 24h (inclusive upper bound) and hides +24h+1ms", () => {
    const atHorizon = makeEvent({
      id: 8,
      title: "24시간 정각",
      scheduled_at: iso(nowMs + GOLDEN_BELL_UPCOMING_WINDOW_MS),
    });
    expect(pickGoldenBellBanner([atHorizon], nowMs)).toEqual({
      kind: "scheduled",
      event: atHorizon,
      kstTime: "내일 18:00",
    });

    const past = makeEvent({
      id: 9,
      scheduled_at: iso(nowMs + GOLDEN_BELL_UPCOMING_WINDOW_MS + 1),
    });
    expect(pickGoldenBellBanner([past], nowMs)).toBeNull();
  });

  describe("scheduled event whose start time has passed (Minor 3)", () => {
    it("treats scheduled_at == now as upcoming (scheduled), not starting", () => {
      const ev = makeEvent({ id: 21, title: "정각", scheduled_at: iso(nowMs) });
      expect(pickGoldenBellBanner([ev], nowMs)).toEqual({
        kind: "scheduled",
        event: ev,
        kstTime: "18:00",
      });
    });

    it("treats now - 1ms as starting", () => {
      const ev = makeEvent({ id: 22, title: "방금 지남", scheduled_at: iso(nowMs - 1) });
      expect(pickGoldenBellBanner([ev], nowMs)).toEqual({ kind: "starting", event: ev });
    });

    it("treats exactly now - 2h as starting (inclusive lower bound)", () => {
      const ev = makeEvent({
        id: 23,
        title: "2시간 정각",
        scheduled_at: iso(nowMs - GOLDEN_BELL_STARTING_GRACE_MS),
      });
      expect(pickGoldenBellBanner([ev], nowMs)).toEqual({ kind: "starting", event: ev });
    });

    it("hides now - 2h - 1ms", () => {
      const ev = makeEvent({
        id: 24,
        scheduled_at: iso(nowMs - GOLDEN_BELL_STARTING_GRACE_MS - 1),
      });
      expect(pickGoldenBellBanner([ev], nowMs)).toBeNull();
    });

    it("prefers the most recent overdue scheduled event over upcoming ones", () => {
      const older = makeEvent({ id: 31, title: "90분 전", scheduled_at: iso(nowMs - 90 * 60_000) });
      const recent = makeEvent({
        id: 32,
        title: "10분 전",
        scheduled_at: iso(nowMs - 10 * 60_000),
      });
      const upcoming = makeEvent({
        id: 33,
        title: "10분 뒤",
        scheduled_at: iso(nowMs + 10 * 60_000),
      });
      expect(pickGoldenBellBanner([older, upcoming, recent], nowMs)).toEqual({
        kind: "starting",
        event: recent,
      });
    });
  });
});

describe("formatKstScheduleLabel (Nit 2)", () => {
  // 2026-12-20 23:50 KST == 14:50Z
  const lateEveningKst = Date.parse("2026-12-20T14:50:00Z");

  it("shows HH:mm for an event later today (KST)", () => {
    // 23:59 KST same day
    expect(formatKstScheduleLabel("2026-12-20T14:59:00Z", lateEveningKst)).toBe("23:59");
  });

  it("prefixes 내일 for an event after KST midnight", () => {
    // 00:00 KST next day (exact midnight) and 00:05 KST
    expect(formatKstScheduleLabel("2026-12-20T15:00:00Z", lateEveningKst)).toBe("내일 00:00");
    expect(formatKstScheduleLabel("2026-12-20T15:05:00Z", lateEveningKst)).toBe("내일 00:05");
  });

  it("uses KST day boundary, not UTC (09:00 KST == 00:00Z is the same KST day as 08:59 KST)", () => {
    const morningKst = Date.parse("2026-12-19T23:59:00Z"); // 08:59 KST 12-20
    // 2026-12-20T00:00Z == 09:00 KST 12-20 (different UTC day, same KST day)
    expect(formatKstScheduleLabel("2026-12-20T00:00:00Z", morningKst)).toBe("09:00");
    // 2026-12-20T14:59:59Z == 23:59 KST 12-20, still today
    expect(formatKstScheduleLabel("2026-12-20T14:59:59Z", morningKst)).toBe("23:59");
  });

  it("pickGoldenBellBanner uses 내일 label across KST midnight", () => {
    const ev = makeEvent({ id: 40, title: "자정 넘어", scheduled_at: "2026-12-20T15:05:00Z" });
    expect(pickGoldenBellBanner([ev], lateEveningKst)).toEqual({
      kind: "scheduled",
      event: ev,
      kstTime: "내일 00:05",
    });
  });
});

describe("goldenBellBannerKey (Nit 1)", () => {
  it("keys by kind and event id", () => {
    const ev = makeEvent({ id: 7, status: "live" });
    expect(goldenBellBannerKey({ kind: "live", event: ev, to: "/golden-bell/7" })).toBe("live:7");
    expect(goldenBellBannerKey({ kind: "scheduled", event: ev, kstTime: "20:00" })).toBe(
      "scheduled:7",
    );
    expect(goldenBellBannerKey({ kind: "starting", event: ev })).toBe("starting:7");
  });
});

describe("formatKstTime", () => {
  it("formats KST midnight as 00:00 without 24:00", () => {
    // 15:00 UTC == 00:00 KST next day
    expect(formatKstTime("2026-12-20T15:00:00Z")).toBe("00:00");
  });
});
