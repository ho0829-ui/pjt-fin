import { describe, expect, it } from "vitest";

import {
  emphasizeTerms,
  findConcept,
  layoutSection,
  splitIntroSections,
  splitSentences,
} from "./introSections";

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

describe("splitSentences", () => {
  it("소수점·괄호·코드·따옴표 안의 마침표에서는 자르지 않는다", () => {
    expect(
      splitSentences(
        '평균은 4.0이다. 규칙(예. 하나)을 본다. `a. b`를 쓴다. "끝. 아니다"라고 했다.',
      ),
    ).toEqual([
      "평균은 4.0이다.",
      "규칙(예. 하나)을 본다.",
      "`a. b`를 쓴다.",
      '"끝. 아니다"라고 했다.',
    ]);
  });
});

describe("layoutSection", () => {
  it("첫 문장과 나머지를 나누고, 실험 방법은 순서가 있는 할 일로 본다", () => {
    expect(layoutSection({ title: "실험 방법", body: "개요다. 먼저 한다. 다음에 한다." })).toEqual({
      kind: "points",
      ordered: true,
      lead: "개요다.",
      points: ["먼저 한다.", "다음에 한다."],
    });
    expect(layoutSection({ title: "개념 소개", body: "한 문장이다." })).toMatchObject({
      ordered: false,
      points: [],
    });
  });

  it("오해 목록은 오해·사실·이유로 나누고, 표나 다른 목록은 그대로 둔다", () => {
    expect(
      layoutSection({
        title: "자주 하는 오해",
        body: '- **"항상 빠르다"** → 아니다. 이유가 있다. 예도 있다.\n- **"같다"** → 다르다.',
      }),
    ).toEqual({
      kind: "myths",
      myths: [
        { claim: "항상 빠르다", fact: "아니다.", detail: "이유가 있다. 예도 있다." },
        { claim: "같다", fact: "다르다.", detail: "" },
      ],
    });
    for (const body of ["| a | b |\n|---|---|", "1. 하나\n2. 둘", "- 하나\n- 둘"]) {
      expect(layoutSection({ title: "표", body })).toEqual({ kind: "markdown", source: body });
    }
  });
});

describe("findConcept", () => {
  const sections = [
    { title: "개념 소개", body: "힙은 트리다. 충돌이 해시에서 생긴다." },
    { title: "두 탐색", body: "비교한다. BFS는 큐를 쓴다." },
    { title: "자주 하는 오해", body: '- **"힙 정렬은 느리다"** → 아니다.' },
  ];
  it("이름·낱말·줄임말로 설명하는 문장을 찾고, 없으면 null이다", () => {
    expect(findConcept(sections, "힙 (자료 구조)")).toEqual({ section: 0, item: 0 });
    expect(findConcept(sections, "해시 충돌")).toEqual({ section: 0, item: 1 });
    expect(findConcept(sections, "너비 우선 탐색")).toEqual({ section: 1, item: 1 });
    expect(findConcept(sections, "라우팅 테이블")).toBeNull();
  });
});

describe("emphasizeTerms", () => {
  it("개념 이름은 처음 한 번만, 영어를 함께 적은 말은 굵게 하고 코드는 건드리지 않는다", () => {
    expect(
      emphasizeTerms(
        [
          "프로세스는 준비 큐(ready queue)에서 기다린다.",
          "`프로세스`와 프로세스를 빼앗는 선점(preemptive)",
        ],
        ["프로세스"],
      ),
    ).toEqual([
      "**프로세스**는 **준비 큐**(ready queue)에서 기다린다.",
      "`프로세스`와 프로세스를 빼앗는 **선점**(preemptive)",
    ]);
  });
});
