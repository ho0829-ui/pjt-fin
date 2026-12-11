import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";

import { routes } from "./routes";
import { SCREENS } from "./screens/registry";

const repoRoot = resolve(import.meta.dirname, "../../..");
const read = (path: string) => readFileSync(resolve(repoRoot, path), "utf-8");

/** "S01~S06" → S01..S06 */
function expandRange(token: string): string[] {
  const m = /^([A-Z])(\d+)~[A-Z]?(\d+)$/.exec(token);
  if (!m) return [token];
  const [, prefix, from, to] = m as unknown as [string, string, string, string];
  const width = from.length;
  return Array.from(
    { length: Number(to) - Number(from) + 1 },
    (_, i) => `${prefix}${String(Number(from) + i).padStart(width, "0")}`,
  );
}

describe("화면 라우트 등록", () => {
  it("05-screens.md의 모든 화면 ID를 빠짐없이, 중복 없이 등록한다", () => {
    // v1 React 앱은 v1 명세 보관본(docs/v1/)과 비교한다. v2 Vue 전환 때 apps/web과 함께 삭제.
    const spec = read("docs/v1/spec/05-screens.md");
    const fromTable = [...spec.matchAll(/^\| ([SGTA]\d{1,2}) \|/gm)].map((m) => m[1]);
    const fromCommon = [...spec.matchAll(/\b(E0\d)\b/g)].map((m) => m[1]);
    const specIds = [...new Set([...fromTable, ...fromCommon])].sort();

    const registered = SCREENS.map((s) => s.id);
    expect(new Set(registered).size).toBe(registered.length);
    expect([...registered].sort()).toEqual(specIds);
  });

  it("경로가 05-screens.md 표의 경로 열과 같다", () => {
    const spec = read("docs/v1/spec/05-screens.md");
    const specPaths = new Map(
      [...spec.matchAll(/^\| ([SGTAE]\d{1,2}) \| [^|]*\| `([^`]+)` \|/gm)].map((m) => [m[1], m[2]]),
    );
    for (const s of SCREENS) {
      expect({ id: s.id, path: specPaths.get(s.id) }).toEqual({ id: s.id, path: s.path });
    }
  });

  it("라우트로 등록되는 화면끼리는 경로가 겹치지 않는다 (phaseOf 화면은 부모 경로를 같이 쓴다)", () => {
    const routed = SCREENS.filter((s) => !("phaseOf" in s));
    const paths = routed.map((s) => s.path);
    expect(new Set(paths).size).toBe(paths.length);
    for (const s of SCREENS.filter((s) => "phaseOf" in s)) {
      const parent = SCREENS.find((p) => p.id === (s as { phaseOf: string }).phaseOf);
      expect(parent?.path).toBe(s.path);
    }
  });

  it("담당자가 docs/ownership.md의 프론트 표와 같다", () => {
    const ownership = read("docs/v1/ownership.md");
    const owners = new Map<string, string>();
    for (const m of ownership.matchAll(/^\| `src\/screens\/` (.+?) \| ([AB]) \|$/gm)) {
      for (const token of m[1]!.split(",").map((t: string) => t.trim())) {
        for (const id of expandRange(token)) owners.set(id, m[2]!);
      }
    }
    for (const s of SCREENS) {
      expect({ id: s.id, owner: owners.get(s.id) }).toEqual({ id: s.id, owner: s.owner });
    }
  });
});

describe("화면 접근 권한", () => {
  it("관리자 화면은 A1~A4와 호스트 스크린(G7)뿐이다", () => {
    const admin = SCREENS.filter((s) => s.access === "admin").map((s) => s.id);
    expect(admin.sort()).toEqual(["A1", "A2", "A3", "A4", "G7"]);
  });

  it("인증·에러·골든벨 참가 화면은 로그인 없이 들어온다", () => {
    const publicIds = ["S01", "S02", "S03", "S04", "S05", "S06", "E01", "E02", "E03", "G1", "G6"];
    for (const id of publicIds) {
      expect({ id, access: SCREENS.find((s) => s.id === id)?.access }).toEqual({
        id,
        access: "public",
      });
    }
  });
});

describe("라우터 동작", () => {
  const renderAt = (path: string) =>
    render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />);

  it("등록된 경로는 해당 화면을 보여준다", async () => {
    renderAt("/experiments/cpu-scheduling");
    expect(await screen.findByRole("heading", { name: "실험" })).toBeInTheDocument();
    expect(screen.getByText("S13")).toBeInTheDocument();
  });

  it("화면 에러 경계는 레이아웃 안쪽(경로 없는 자식)에 있다", () => {
    const [layout] = routes;
    const boundary = layout?.children?.[0];
    expect(boundary?.path).toBeUndefined();
    expect(boundary?.errorElement).toBeDefined();
    expect(boundary?.children).toHaveLength(SCREENS.filter((s) => !("phaseOf" in s)).length);
  });

  it("/errors/ai-budget은 E02 예산 초과 화면(제목 h1)을 보여준다", async () => {
    renderAt("/errors/ai-budget");
    expect(
      await screen.findByRole("heading", { level: 1, name: "오늘 AI 사용 한도에 도달했어요" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "캠퍼스 지도로" })).toHaveAttribute("href", "/campus");
  });

  it("없는 경로는 E01 404 화면을 보여준다", async () => {
    renderAt("/no-such-building");
    expect(
      await screen.findByRole("heading", { name: "찾을 수 없는 곳이에요" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "캠퍼스 지도로" })).toHaveAttribute("href", "/campus");
  });
});
