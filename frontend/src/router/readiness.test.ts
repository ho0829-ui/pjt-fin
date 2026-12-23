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

describe("isPlaceholderTarget — 한 번 방문한 뒤에도(지연 로드 후)", () => {
  it("실제 라우터로 자리표시 경로에 들어갔다 나와도 계속 자리표시로 본다", async () => {
    const router = createCampusRouter(createMemoryHistory());
    const flat = (records: RouteRecordRaw[]): RouteRecordRaw[] =>
      records.flatMap((r) => [r, ...flat(r.children ?? [])]);
    // 지금 routes에서 자리표시인 최상위·단말기 경로를 하나씩 고른다(main 상태에 기대지 않게 표에서 찾는다).
    const placeholderPaths = flat(routes)
      .filter((r) => (r as { component?: unknown }).component === placeholderView)
      // `:eventId` 같은 매개변수는 견본 값으로 채워 실제로 들어갈 수 있는 주소로 만든다.
      .map((r) => r.path.replace(/:\w+/g, "1"))
      .map((path) => (path.startsWith("/") ? path : `/campus/terminal/${path}`));
    expect(placeholderPaths.length).toBeGreaterThan(0);

    for (const path of placeholderPaths) {
      expect(isPlaceholderTarget(router, path), `before ${path}`).toBe(true);
      await router.push(path);
      await router.push("/campus");
      expect(isPlaceholderTarget(router, path), `after visiting ${path}`).toBe(true);
    }
  });

  it("가짜 라우터에서도 방문해 컴포넌트가 바뀐 뒤 판정이 유지된다", async () => {
    const router = fakeRouter(["/campus"]);
    await router.push("/library");
    await router.isReady();
    const record = router.getRoutes().find((r) => r.name === "S21")!;
    // vue-router가 지연 함수를 불러온 컴포넌트로 바꿔 넣었는지(원인 재현)
    expect(record.components?.default).not.toBe(placeholderView);
    await router.push("/campus");
    expect(isPlaceholderTarget(router, "/library")).toBe(true);
  });
});

describe("isPlaceholderTarget — redirect 레코드", () => {
  it("/campus/terminal처럼 redirect가 있으면 도착하는 화면으로 판정한다", () => {
    expect(isPlaceholderTarget(fakeRouter([]), "/campus/terminal")).toBe(true);
    expect(isPlaceholderTarget(fakeRouter(["home"]), "/campus/terminal")).toBe(false);
  });

  it("함수·이름 redirect와 순환 redirect", () => {
    const make = (homeReady: boolean) =>
      createRouter({
        history: createMemoryHistory(),
        routes: [
          { path: "/home", name: "home", component: homeReady ? realView : placeholderView },
          { path: "/fn", redirect: () => "/home" },
          { path: "/named", redirect: { name: "home" } },
          { path: "/loop-a", redirect: "/loop-b" },
          { path: "/loop-b", redirect: "/loop-a" },
          { path: "/:pathMatch(.*)*", name: "E01", component: realView },
        ],
      });
    expect(isPlaceholderTarget(make(false), "/fn")).toBe(true);
    expect(isPlaceholderTarget(make(true), "/fn")).toBe(false);
    expect(isPlaceholderTarget(make(false), "/named")).toBe(true);
    expect(isPlaceholderTarget(make(true), "/named")).toBe(false);
    expect(isPlaceholderTarget(make(true), "/loop-a")).toBe(true);
  });

  it("실제 라우트 표의 /campus/terminal은 그 redirect 대상과 같은 판정이다", () => {
    const router = createCampusRouter(createMemoryHistory());
    expect(isPlaceholderTarget(router, "/campus/terminal")).toBe(
      isPlaceholderTarget(router, "/campus/terminal/home"),
    );
  });
});
