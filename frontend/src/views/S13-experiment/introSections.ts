export interface IntroSection {
  title: string;
  body: string;
}

/**
 * 실험 설명을 `## 소제목`마다 한 장씩 나눈다. 코드 블록 안의 `##`는 소제목으로 보지 않는다.
 * 첫 소제목 앞의 글은 "소개" 한 장이 되고, 소제목이 없으면 전체가 한 장이다.
 */
export function splitIntroSections(source: string): IntroSection[] {
  const sections: IntroSection[] = [];
  let title = "소개";
  let lines: string[] = [];
  let inFence = false;

  const push = () => {
    const body = lines.join("\n").trim();
    if (body) sections.push({ title, body });
  };

  for (const line of source.split(/\r?\n/)) {
    if (/^\s*(```|~~~)/.test(line)) inFence = !inFence;
    const heading = inFence ? null : /^##\s+(.+?)\s*#*$/.exec(line);
    if (heading) {
      push();
      title = heading[1]!;
      lines = [];
    } else {
      lines.push(line);
    }
  }
  push();
  return sections;
}
