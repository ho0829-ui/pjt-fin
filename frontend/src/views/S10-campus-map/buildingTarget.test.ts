import { describe, expect, it } from "vitest";

import type { CampusMapBuilding } from "@/api/campus";
import type { GbEvent } from "@/api/goldenBell";

import { buildingTarget, STARTING_NOTICE } from "./buildingTarget";
import { GOLDEN_BELL_STARTING_GRACE_MS } from "./goldenBellBanner";

function makeBuilding(overrides: Partial<CampusMapBuilding>): CampusMapBuilding {
  return {
    id: 1,
    slug: "os",
    kind: "lab",
    name: "운영체제 연구동",
    status: "open",
    map_slot: "lab-1",
    theme: "engine_room",
    module_key: null,
    color: "#F28C38",
    sort_order: 1,
    ...overrides,
  };
}

function makeEvent(overrides: Partial<GbEvent>): GbEvent {
  return {
    id: 42,
    title: "OS 골든벨",
    scheduled_at: "2026-12-20T11:00:00Z",
    status: "scheduled",
    question_count: 10,
    time_limit_sec: 15,
    participant_count: 12,
    join_url: "https://external.example.com/should-not-use",
    ...overrides,
  };
}

describe("buildingTarget", () => {
  it("routes open lab buildings directly to /labs/:slug", () => {
    expect(buildingTarget(makeBuilding({ slug: "os", kind: "lab", status: "open" }))).toEqual({
      type: "link",
      to: "/labs/os",
    });
    expect(buildingTarget(makeBuilding({ slug: "network", kind: "lab", status: "open" }))).toEqual({
      type: "link",
      to: "/labs/network",
    });
  });

  it("routes construction and planned buildings to /campus/sites/:slug", () => {
    expect(
      buildingTarget(
        makeBuilding({
          slug: "interview-hall",
          kind: "facility",
          status: "construction",
          module_key: "interview_hall",
        }),
      ),
    ).toEqual({ type: "link", to: "/campus/sites/interview-hall" });

    expect(
      buildingTarget(
        makeBuilding({
          slug: "arch",
          kind: "lab",
          status: "planned",
        }),
      ),
    ).toEqual({ type: "link", to: "/campus/sites/arch" });
  });

  it.each([
    ["control_room", "/control-room"],
    ["my_lab", "/my-lab"],
    ["library", "/library"],
    ["lounge", "/lounge"],
    ["conference", "/conference"],
  ])("routes open facility %s to %s", (moduleKey, expectedPath) => {
    const building = makeBuilding({
      slug: moduleKey.replace("_", "-"),
      kind: "facility",
      status: "open",
      module_key: moduleKey,
    });
    expect(buildingTarget(building)).toEqual({ type: "link", to: expectedPath });
  });

  it("routes golden_bell to internal /golden-bell/:id when a live event exists", () => {
    const hall = makeBuilding({
      slug: "hall",
      kind: "facility",
      name: "대강당",
      status: "open",
      module_key: "golden_bell",
    });
    const events = [
      makeEvent({ id: 7, status: "scheduled" }),
      makeEvent({ id: 99, status: "live", join_url: "https://evil.example.com/gb/99" }),
    ];

    expect(buildingTarget(hall, events)).toEqual({
      type: "link",
      to: "/golden-bell/99",
    });
  });

  it("returns notice for golden_bell when no live event exists (with and without next scheduled)", () => {
    const hall = makeBuilding({
      slug: "hall",
      kind: "facility",
      name: "대강당",
      status: "open",
      module_key: "golden_bell",
    });
    const nowMs = Date.parse("2026-12-20T09:00:00Z");

    const noEvents = buildingTarget(hall, [], nowMs);
    expect(noEvents.type).toBe("notice");
    if (noEvents.type === "notice") {
      expect(noEvents.message).toContain("지금 열린 골든벨이 없어요");
    }

    const withScheduled = buildingTarget(
      hall,
      [makeEvent({ id: 10, status: "scheduled", scheduled_at: "2026-12-20T11:30:00Z" })],
      nowMs,
    );
    expect(withScheduled.type).toBe("notice");
    if (withScheduled.type === "notice") {
      expect(withScheduled.message).toContain("지금 열린 골든벨이 없어요");
      expect(withScheduled.message).toContain("20:30");
    }
  });

  describe("golden_bell with a scheduled event whose start time has passed (Minor 3)", () => {
    const hall = makeBuilding({
      slug: "hall",
      kind: "facility",
      name: "대강당",
      status: "open",
      module_key: "golden_bell",
    });
    const nowMs = Date.parse("2026-12-20T09:00:00Z");
    const iso = (ms: number) => new Date(ms).toISOString();

    it("shows 곧 시작 notice for an overdue scheduled event (now - 1ms and exactly now - 2h)", () => {
      expect(STARTING_NOTICE).toBe("골든벨이 곧 시작해요.");
      for (const ts of [nowMs - 1, nowMs - GOLDEN_BELL_STARTING_GRACE_MS]) {
        expect(buildingTarget(hall, [makeEvent({ id: 50, scheduled_at: iso(ts) })], nowMs)).toEqual(
          { type: "notice", message: "골든벨이 곧 시작해요." },
        );
      }
    });

    it("treats scheduled_at == now as the next scheduled event (with KST time)", () => {
      expect(
        buildingTarget(hall, [makeEvent({ id: 51, scheduled_at: iso(nowMs) })], nowMs),
      ).toEqual({
        type: "notice",
        message: "지금 열린 골든벨이 없어요. 다음 예정: 12. 20. 18:00 (KST)",
      });
    });

    it("ignores scheduled events that started more than 2 hours ago (now - 2h - 1ms)", () => {
      expect(
        buildingTarget(
          hall,
          [makeEvent({ id: 52, scheduled_at: iso(nowMs - GOLDEN_BELL_STARTING_GRACE_MS - 1) })],
          nowMs,
        ),
      ).toEqual({ type: "notice", message: "지금 열린 골든벨이 없어요." });
    });

    it("still routes to /golden-bell/:id once a live event exists", () => {
      expect(
        buildingTarget(
          hall,
          [
            makeEvent({ id: 53, scheduled_at: iso(nowMs - 60_000) }),
            makeEvent({ id: 54, status: "live", scheduled_at: iso(nowMs - 30_000) }),
          ],
          nowMs,
        ),
      ).toEqual({ type: "link", to: "/golden-bell/54" });
    });
  });

  it("returns preparing notice for unsupported or missing module_key", () => {
    const unknown = makeBuilding({
      slug: "future",
      kind: "facility",
      status: "open",
      module_key: "unknown_module",
    });
    expect(buildingTarget(unknown)).toEqual({
      type: "notice",
      message: "준비 중인 시설이에요.",
    });

    const missing = makeBuilding({
      slug: "future2",
      kind: "facility",
      status: "open",
      module_key: null,
    });
    expect(buildingTarget(missing)).toEqual({
      type: "notice",
      message: "준비 중인 시설이에요.",
    });
  });
});
