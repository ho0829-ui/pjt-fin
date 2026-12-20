import { describe, expect, it } from "vitest";

import type { GbEvent } from "@/api/goldenBell";

import { formatKstTime, pickGoldenBellBanner } from "./goldenBellBanner";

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

describe("pickGoldenBellBanner", () => {
  const nowMs = Date.parse("2026-12-20T09:00:00Z");

  it("prioritizes live event over scheduled events and uses internal route", () => {
    const events = [
      makeEvent({
        id: 2,
        title: "예정 회차",
        status: "scheduled",
        scheduled_at: "2026-12-20T10:00:00Z",
      }),
      makeEvent({ id: 5, title: "진행 회차", status: "live", participant_count: 37 }),
    ];

    const banner = pickGoldenBellBanner(events, nowMs);
    expect(banner).toEqual({
      kind: "live",
      event: events[1],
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

  it("ignores scheduled events more than 24 hours away or already ended", () => {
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
        title: "이미 지난 예정",
        status: "scheduled",
        scheduled_at: "2026-12-20T08:00:00Z",
      }),
    ];

    expect(pickGoldenBellBanner(events, nowMs)).toBeNull();
  });

  it("formats KST midnight as 00:00 without 24:00", () => {
    // 15:00 UTC == 00:00 KST next day
    expect(formatKstTime("2026-12-20T15:00:00Z")).toBe("00:00");
  });
});
