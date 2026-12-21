import { describe, expect, it } from "vitest";
import { createMemoryHistory, createRouter, type RouteRecordRaw } from "vue-router";

import { createCampusRouter } from "@/router";

import { firstReadyTarget, isPlaceholderTarget, placeholderCheckFor } from "./readiness";
import { placeholderView, routes } from "./routes";

const realView = { template: "<div>ready</div>" };

function fakeRouter(readyPaths: readonly string[]) {
  const make = (path: string, name: string): RouteRecordRaw => ({
    path,
    name,
    component: readyPaths.includes(path) ? realView : placeholderView,
  });
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      make("/campus", "S10"),
      make("/library", "S21"),
      make("/golden-bell/:eventId", "G1-G6"),
      {
        path: "/campus/terminal",
        name: "terminal",
        component: realView,
        redirect: "/campus/terminal/home",
        children: [make("home", "T1"), make("ta", "T2"), make("assignments", "T3")],
      },
      { path: "/:pathMatch(.*)*", name: "E01", component: realView },
    ],
  });
}

describe("isPlaceholderTarget — 가짜 라우트", () => {
  it("마지막 일치 레코드의 컴포넌트가 placeholderView인지로 판정한다", () => {
    const router = fakeRouter(["/campus", "assignments"]);
    expect(isPlaceholderTarget(router, "/campus")).toBe(false);
    expect(isPlaceholderTarget(router, "/library")).toBe(true);
    expect(isPlaceholderTarget(router, "/campus/terminal/home")).toBe(true);
    expect(isPlaceholderTarget(router, "/campus/terminal/assignments")).toBe(false);
    expect(isPlaceholderTarget(router, "/golden-bell/3")).toBe(true);
    expect(isPlaceholderTarget(router, { name: "S10" })).toBe(false);
  });

  it("같은 경로라도 컴포넌트가 실제 화면으로 바뀌면 준비됨으로 바뀐다", () => {
    expect(isPlaceholderTarget(fakeRouter([]), "/library")).toBe(true);
    expect(isPlaceholderTarget(fakeRouter(["/library"]), "/library")).toBe(false);
  });

  it("E01로 떨어지거나 해석할 수 없으면 자리표시로 본다", () => {
    const router = fakeRouter(["/campus"]);
    expect(isPlaceholderTarget(router, "/no-such-page")).toBe(true);
    expect(isPlaceholderTarget(router, { name: "no-such-name" })).toBe(true);
  });

  it("firstReadyTarget은 첫 준비된 후보, 없으면 fallback", () => {
    const candidates = [
      "/campus/terminal/home",
      "/campus/terminal/ta",
      "/campus/terminal/assignments",
    ] as const;
    expect(firstReadyTarget(fakeRouter([]), candidates, "/campus/terminal/home")).toBe(
      "/campus/terminal/home",
    );
    expect(firstReadyTarget(fakeRouter(["assignments"]), candidates, "/campus/terminal/home")).toBe(
      "/campus/terminal/assignments",
    );
    expect(
      firstReadyTarget(fakeRouter(["ta", "assignments"]), candidates, "/campus/terminal/home"),
    ).toBe("/campus/terminal/ta");
    expect(firstReadyTarget(fakeRouter(["home", "ta"]), candidates, "/campus/terminal/home")).toBe(
      "/campus/terminal/home",
    );
  });

  it("placeholderCheckFor는 라우터가 없으면 모두 준비됨으로 본다", () => {
    expect(placeholderCheckFor(undefined)("/library")).toBe(false);
    expect(placeholderCheckFor(fakeRouter([]))("/library")).toBe(true);
  });
});

describe("isPlaceholderTarget — 실제 라우트 표", () => {
  it("실제 routes의 각 항목 판정이 그 항목 component와 일치한다", () => {
    const router = createCampusRouter(createMemoryHistory());
    const samples: Record<string, string> = {
      S10: "/campus",
      S12: "/labs/os",
      S13: "/experiments/cpu-scheduling",
      S21: "/library",
      S24: "/control-room",
      S20: "/my-lab",
      S25: "/campus/sites/arch",
      "G1-G6": "/golden-bell/1",
      T1: "/campus/terminal/home",
      T3: "/campus/terminal/assignments",
    };
    const flat = (records: RouteRecordRaw[]): RouteRecordRaw[] =>
      records.flatMap((r) => [r, ...flat(r.children ?? [])]);
    const byName = new Map(flat(routes).map((r) => [r.name, r]));

    for (const [name, path] of Object.entries(samples)) {
      const record = byName.get(name);
      expect(record, name).toBeDefined();
      const expected = (record as { component?: unknown }).component === placeholderView;
      expect(isPlaceholderTarget(router, path), `${name} ${path}`).toBe(expected);
    }

    // 실제 화면이 이미 있는 항목(로그인·캠퍼스 지도)은 준비됨
    expect(isPlaceholderTarget(router, "/login")).toBe(false);
    expect(isPlaceholderTarget(router, "/campus")).toBe(false);
    expect(isPlaceholderTarget(router, "/does-not-exist")).toBe(true);
  });
});
