import { afterEach, describe, expect, it } from "vitest";

import type { BuildingExperimentItem } from "@/api/buildings";
import type { MyProgressItem } from "@/api/experiments";
import type { RecommendationItem } from "@/api/recommendations";

import { type LabExperiments, pickGuide, summarizeLab } from "./campusGuide";
import { campusTimeAt, initialCampusTime, saveCampusTime } from "./campusTime";

const exp = (slug: string) => ({ slug, title: `${slug} 실험` }) as BuildingExperimentItem;
const progress = (slug: string, status: string, visited: string | null = null) =>
  ({ experiment_slug: slug, status, last_visited_at: visited }) as MyProgressItem;

const LABS: LabExperiments[] = [
  { slug: "os", name: "운영체제 연구동", experiments: [exp("cpu"), exp("memory")] },
  { slug: "network", name: "네트워크 연구동", experiments: [exp("url")] },
];

describe("campusGuide", () => {
  it("로그인 전이나 기록이 없으면 첫 실험을 권한다", () => {
    for (const items of [null, []]) {
      const guide = pickGuide(LABS, items);
      expect(guide).toMatchObject({ kind: "first", total: 3, completed: 0 });
      expect(guide?.experiment).toMatchObject({ slug: "cpu", labSlug: "os" });
    }
  });

  it("하던 실험이 여럿이면 가장 최근 것을 권한다", () => {
    const guide = pickGuide(LABS, [
      progress("cpu", "in_progress", "2026-12-01T00:00:00Z"),
      progress("url", "in_progress", "2026-12-20T00:00:00Z"),
    ]);
    expect(guide?.kind).toBe("continue");
    expect(guide?.experiment?.slug).toBe("url");
  });

  it("하던 것이 없으면 끝내지 않은 다음 실험, 다 끝냈으면 done을 준다", () => {
    const next = pickGuide(LABS, [progress("cpu", "completed")]);
    expect(next).toMatchObject({ kind: "next", completed: 1 });
    expect(next?.experiment?.slug).toBe("memory");

    const done = pickGuide(
      LABS,
      ["cpu", "memory", "url"].map((slug) => progress(slug, "completed")),
    );
    expect(done).toMatchObject({ kind: "done", experiment: null, completed: 3 });
  });

  it("하던 것이 없으면 추천 API가 고른 실험을 권하고, 하던 실험이 있으면 그것이 먼저다", () => {
    const rec = (slug: string) => ({ log_id: 7, experiment: { slug } }) as RecommendationItem;
    const picked = pickGuide(LABS, [], rec("url"));
    expect(picked).toMatchObject({ kind: "first", recommendationLogId: 7 });
    expect(picked?.experiment).toMatchObject({ slug: "url", labSlug: "network" });

    const running = pickGuide(LABS, [progress("memory", "in_progress")], rec("url"));
    expect(running).toMatchObject({ kind: "continue", recommendationLogId: null });
    expect(running?.experiment?.slug).toBe("memory");

    // 지도에 없거나 이미 끝낸 실험이면 기존 규칙으로 고른다
    for (const slug of ["none", "cpu"]) {
      const fallback = pickGuide(LABS, [progress("cpu", "completed")], rec(slug));
      expect(fallback?.experiment?.slug).toBe("memory");
      expect(fallback?.recommendationLogId).toBeNull();
    }
  });

  it("실험이 하나도 없으면 권하지 않는다", () => {
    expect(pickGuide([], null)).toBeNull();
  });

  it("진행도를 모르면 완료 수를 0이 아니라 null로 둔다", () => {
    expect(summarizeLab(LABS[0]!, null)).toEqual({ total: 2, completed: null });
    expect(
      summarizeLab(LABS[0]!, [progress("cpu", "completed"), progress("url", "completed")]),
    ).toEqual({ total: 2, completed: 1 });
  });
});

describe("campusTime", () => {
  afterEach(() => window.sessionStorage.clear());

  it("한국 시각 6시부터 18시 전까지 낮이다", () => {
    expect(campusTimeAt(Date.parse("2026-12-20T20:59:00Z"))).toBe("night"); // 05:59
    expect(campusTimeAt(Date.parse("2026-12-20T21:00:00Z"))).toBe("day"); // 06:00
    expect(campusTimeAt(Date.parse("2026-12-20T08:59:00Z"))).toBe("day"); // 17:59
    expect(campusTimeAt(Date.parse("2026-12-20T09:00:00Z"))).toBe("night"); // 18:00
  });

  it("직접 고른 값이 시각보다 우선한다", () => {
    const noon = Date.parse("2026-12-20T03:00:00Z");
    expect(initialCampusTime(noon)).toBe("day");
    saveCampusTime("night");
    expect(initialCampusTime(noon)).toBe("night");
  });
});
