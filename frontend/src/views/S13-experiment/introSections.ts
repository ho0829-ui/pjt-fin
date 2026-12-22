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

/** 목록·표·인용·코드가 있는 글은 문장으로 나누지 않고 그대로 보여 준다. */
const BLOCK_SYNTAX = /^\s*(?:[-*+>|]|\d+\.\s|```|~~~|#{1,6}\s)/m;

/**
 * 문단을 문장으로 나눈다. 괄호·따옴표·코드·굵은 글씨 안의 마침표에서는 자르지 않는다.
 * 소수점처럼 뒤에 공백이 없는 마침표도 문장의 끝이 아니다.
 */
export function splitSentences(text: string): string[] {
  const source = text.replace(/\s+/g, " ").trim();
  const sentences: string[] = [];
  let start = 0;
  let depth = 0;
  let inCode = false;
  let inBold = false;
  let inQuote = false;

  for (let i = 0; i < source.length; i += 1) {
    const char = source[i]!;
    if (char === "`") inCode = !inCode;
    if (inCode) continue;
    if (char === "(") depth += 1;
    else if (char === ")") depth = Math.max(0, depth - 1);
    else if (char === '"') inQuote = !inQuote;
    else if (char === "*" && source[i + 1] === "*") {
      inBold = !inBold;
      i += 1;
    } else if (/[.?!]/.test(char) && source[i + 1] === " " && depth === 0 && !inBold && !inQuote) {
      sentences.push(source.slice(start, i + 1).trim());
      start = i + 1;
    }
  }
  const rest = source.slice(start).trim();
  if (rest) sentences.push(rest);
  return sentences;
}

export interface IntroMyth {
  claim: string;
  /** 바로잡는 핵심 한 문장 */
  fact: string;
  /** 이유와 예 */
  detail: string;
}

/** `- **"오해"** → 사실` 목록을 카드로 나눈다. 다른 모양의 줄이 있으면 null. */
export function parseMyths(body: string): IntroMyth[] | null {
  const myths: IntroMyth[] = [];
  for (const line of body.split("\n")) {
    if (!line.trim()) continue;
    const match = /^-\s+\*\*"?(.+?)"?\*\*\s*→\s*(.+)$/.exec(line.trim());
    if (!match) return null;
    const [fact = "", ...rest] = splitSentences(match[2]!);
    myths.push({ claim: match[1]!, fact, detail: rest.join(" ") });
  }
  return myths.length > 0 ? myths : null;
}

export type IntroLayout =
  | { kind: "myths"; myths: IntroMyth[] }
  /** 첫 문장을 크게, 나머지는 한 문장씩. ordered면 순서대로 따라 할 일이다. */
  | { kind: "points"; ordered: boolean; lead: string; points: string[] }
  | { kind: "markdown"; source: string };

export function layoutSection(section: IntroSection): IntroLayout {
  const myths = parseMyths(section.body);
  if (myths) return { kind: "myths", myths };
  if (BLOCK_SYNTAX.test(section.body)) return { kind: "markdown", source: section.body };
  const [lead = "", ...points] = splitSentences(section.body);
  return { kind: "points", ordered: section.title === "실험 방법", lead, points };
}

const PARTICLE = /(?:으로|에서|와|과|의|을|를|은|는|이|가|로)$/;

/** 개념 이름에서 글에 나올 만한 낱말을 뽑는다. "힙 (자료 구조)" → 힙, "TCP 흐름 제어와 …" → TCP, 흐름, 제어, … */
function conceptWords(name: string): string[] {
  const base = name.replace(/\((?:자료 ?구조|데이터베이스|SQL)\)/g, " ").replace(/[()·,]/g, " ");
  return base
    .split(/\s+/)
    .map((word) => (word.length > 2 ? word.replace(PARTICLE, "") : word))
    .filter(Boolean);
}

/** 글에서 줄임말로만 부르는 개념 */
const ABBREVIATIONS: Record<string, string> = {
  "너비 우선 탐색": "BFS",
  "깊이 우선 탐색": "DFS",
  "보이스-코드 정규화": "BCNF",
};

export interface IntroTarget {
  section: number;
  /** 문장 번호. 0은 크게 보이는 첫 문장이고, 오해 카드에서는 카드 번호다. */
  item: number;
}

/**
 * 개념을 가장 잘 설명하는 문장을 찾는다. 이름이 그대로 나온 첫 문장이 먼저이고,
 * 점수가 같으면 오해 카드보다 설명 문장을 고른다. 낱말이 절반도 안 나오면 null.
 */
export function findConcept(sections: readonly IntroSection[], name: string): IntroTarget | null {
  const words = conceptWords(name);
  const phrase = words.join(" ");
  const short = ABBREVIATIONS[name];
  let best: IntroTarget | null = null;
  let bestScore = 0;
  sections.forEach((section, sectionIndex) => {
    const layout = layoutSection(section);
    const items =
      layout.kind === "myths"
        ? layout.myths.map(({ claim, fact, detail }) => `${claim} ${fact} ${detail}`)
        : layout.kind === "points"
          ? [layout.lead, ...layout.points]
          : [layout.source];
    items.forEach((text, itemIndex) => {
      // 소제목은 첫 문장에 딸린 것으로 본다.
      const item = itemIndex === 0 && layout.kind !== "myths" ? `${section.title} ${text}` : text;
      const matched = words.filter((word) => item.includes(word)).length / words.length;
      const named = item.includes(phrase) || (short !== undefined && item.includes(short));
      if (!named && matched < 0.5) return;
      const score = (named ? 2 : matched) * (layout.kind === "myths" ? 0.8 : 1);
      if (score > bestScore) {
        bestScore = score;
        best = { section: sectionIndex, item: itemIndex };
      }
    });
  });
  return best;
}

const NOT_A_TERM = /(?:는|은|을|를|이|가|의|에|로|와|과|한|된|할|고|며|면|서|도|인|여러|각|이런)$/;

/**
 * 중요한 용어를 굵게 표시한다: 이 실험의 개념 이름과, `준비 큐(ready queue)`처럼 영어를 함께 적은 말.
 * 이미 굵거나 코드인 부분은 건드리지 않는다. 개념 이름은 한 장에서 처음 나올 때만 표시한다.
 */
export function emphasizeTerms(
  sentences: readonly string[],
  conceptNames: readonly string[],
): string[] {
  const names = new Set(
    conceptNames.map((name) => conceptWords(name).join(" ")).filter((name) => name.length > 1),
  );
  return sentences.map((sentence) => emphasizeSentence(sentence, names));
}

function emphasizeSentence(sentence: string, names: Set<string>): string {
  return sentence
    .split(/(`[^`]*`|\*\*.+?\*\*)/)
    .map((part, index) => {
      if (index % 2 === 1) return part;
      let text = part.replace(
        /((?:[가-힣A-Za-z-]+ )?)([가-힣A-Za-z-]+)(\([A-Za-z][A-Za-z -]*\))/g,
        (_, before: string, word: string, english: string) =>
          before && !NOT_A_TERM.test(before.trim())
            ? `**${before}${word}**${english}`
            : `${before}**${word}**${english}`,
      );
      for (const name of names) {
        const at = text.indexOf(name);
        const inBold = (text.slice(0, at).match(/\*\*/g)?.length ?? 0) % 2 === 1;
        if (at < 0) continue;
        names.delete(name);
        if (!inBold) {
          text = `${text.slice(0, at)}**${name}**${text.slice(at + name.length)}`;
        }
      }
      return text;
    })
    .join("");
}
