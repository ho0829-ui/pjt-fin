import { describe, expect, it } from "vitest";

import {
  foundIndex,
  GRAPH_MAPS,
  neighborsOf,
  pathLength,
  pathTo,
  runBfs,
  runDfs,
  runSearch,
  runWalk,
} from "./engine";

const mapOf = (key: string) => GRAPH_MAPS.find((map) => map.key === key)!;
const rooms = mapOf("rooms");

/** 보물에 처음 닿았을 때의 길과 그때까지 방문한 방 수 */
function result(key: string, finder: "BFS" | "DFS") {
  const map = mapOf(key);
  const steps = runSearch(map, finder);
  const step = steps[foundIndex(map, steps)]!;
  const path = pathTo(step.parent, map.goal);
  return { path: path.join("-"), length: pathLength(path), rooms: step.order.length };
}

describe("그래프 탐색 엔진", () => {
  it("연구실 6곳의 이웃 목록은 콘텐츠 문서와 같다", () => {
    expect(neighborsOf(rooms)).toEqual({
      A: ["B", "C"],
      B: ["A", "D", "E"],
      C: ["A", "F"],
      D: ["B"],
      E: ["B", "F"],
      F: ["C", "E"],
    });
  });

  it("BFS는 A, B, C, D, E, F 순서로 방문하고 큐는 문서의 순서대로 바뀐다", () => {
    const steps = runBfs(rooms);
    expect(steps.at(-1)!.order).toEqual(["A", "B", "C", "D", "E", "F"]);
    expect(steps.map((step) => step.waiting.join(""))).toEqual([
      "A",
      "BC",
      "CDE",
      "DEF",
      "EF",
      "F",
      "",
    ]);
  });

  it("BFS는 큐에 넣을 때 방문 표시를 해서 F가 두 번 들어가지 않는다", () => {
    const steps = runBfs(rooms);
    // C를 방문하며 F를 넣었고, 뒤에 E를 방문해도 F를 다시 넣거나 앞 방을 덮어쓰지 않는다.
    expect(steps[3]).toMatchObject({ at: "C", added: ["F"] });
    expect(steps[5]).toMatchObject({ at: "E", added: [] });
    expect(steps[5]!.parent.F).toBe("C");
  });

  it("DFS는 A, B, D, E, F, C 순서로 방문하고 D에서 B로 돌아오는 걸음이 있다", () => {
    const steps = runDfs(rooms);
    expect(steps.at(-1)!.order).toEqual(["A", "B", "D", "E", "F", "C"]);
    expect(steps.map(({ kind, at, waiting }) => `${kind} ${at} ${waiting.join("")}`)).toEqual([
      "ready A ",
      "visit A A",
      "visit B AB",
      "visit D ABD",
      "back B AB",
      "visit E ABE",
      "visit F ABEF",
      "visit C ABEFC",
    ]);
  });

  it("F까지 BFS는 A-C-F 2칸, DFS는 A-B-E-F 3칸이다", () => {
    expect(result("rooms", "BFS")).toEqual({ path: "A-C-F", length: 2, rooms: 6 });
    expect(result("rooms", "DFS")).toEqual({ path: "A-B-E-F", length: 3, rooms: 5 });
  });

  it("나무에서는 길이 같고 방문한 방 수가, 고리에서는 길이가 크게 다르다", () => {
    expect(result("tree", "BFS")).toEqual({ path: "A-B-E-F", length: 3, rooms: 8 });
    expect(result("tree", "DFS")).toEqual({ path: "A-B-E-F", length: 3, rooms: 4 });
    expect(result("ring", "BFS")).toEqual({ path: "A-G-F", length: 2, rooms: 5 });
    expect(result("ring", "DFS")).toEqual({ path: "A-B-C-D-E-F", length: 5, rooms: 6 });
  });

  it.each(GRAPH_MAPS.map((map) => [map.label, map] as const))(
    "%s: 6~9곳이고, 두 방법 모두 모든 방을 한 번씩만 방문한다",
    (_, map) => {
      const names = map.rooms.map(({ name }) => name);
      expect(names.length).toBeGreaterThanOrEqual(6);
      expect(names.length).toBeLessThanOrEqual(9);
      for (const finder of ["BFS", "DFS"] as const) {
        expect([...runSearch(map, finder).at(-1)!.order].sort()).toEqual(names);
      }
    },
  );

  it("직접 갈 때는 지금까지 본 방과 이어진 방만 갈 수 있다", () => {
    const start = runWalk(rooms, []);
    expect(start.at(-1)).toMatchObject({ order: ["A"], waiting: ["B", "C"] });
    // F는 아직 이어지지 않아 건너뛴다.
    const steps = runWalk(rooms, ["F", "B", "C", "E", "F"]);
    expect(steps.at(-1)!.order).toEqual(["A", "B", "C", "E", "F"]);
    expect(steps.at(-1)!.waiting).toEqual(["D"]);
    // E로 갈 때는 지금 있는 C가 아니라 이어진 B에서 온 길이 된다.
    expect(pathTo(steps.at(-1)!.parent, "F")).toEqual(["A", "B", "E", "F"]);
    expect(pathTo(steps[1]!.parent, "F")).toEqual([]);
  });
});
