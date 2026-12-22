import { describe, expect, it } from "vitest";

import { splitIntroSections } from "./introSections";

describe("splitIntroSections", () => {
  it("소제목마다 한 장으로 나누고 더 작은 제목은 본문에 남긴다", () => {
    expect(
      splitIntroSections("## 개념 소개\n본문\n### 작은 제목\n더\n\n## 실험 방법\n방법"),
    ).toEqual([
      { title: "개념 소개", body: "본문\n### 작은 제목\n더" },
      { title: "실험 방법", body: "방법" },
    ]);
  });

  it("소제목 앞의 글과 소제목 없는 글도 버리지 않는다", () => {
    expect(splitIntroSections("머리말\n\n## 개념\n본문").map((s) => s.title)).toEqual([
      "소개",
      "개념",
    ]);
    expect(splitIntroSections("한 문단")).toEqual([{ title: "소개", body: "한 문단" }]);
    expect(splitIntroSections("")).toEqual([]);
  });

  it("코드 블록 안의 ##는 나누지 않는다", () => {
    expect(splitIntroSections("## 코드\n```sh\n## 주석\n```\n끝")).toHaveLength(1);
  });
});
