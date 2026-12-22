/**
 * 굵은 글씨 바로 뒤에 조사가 붙는 한국어 문장을 위한 마크다운 전처리.
 *
 * CommonMark는 `**아이노드(Index Node)**는`처럼 닫는 `**` 앞이 문장 부호이고 뒤가 글자면 강조로 보지 않아
 * `**`가 글자로 남는다. 여는 쪽(`값**(예시)**`)도 같다. 이때만 `**` 안쪽에 보이지 않는
 * 단어 결합자(U+2060)를 넣어 강조로 읽히게 한다. 코드·이스케이프·짝이 없는 `**`는 그대로 둔다.
 */
const WORD_JOINER = "\u2060";

/** 코드(스팬·펜스) | 이스케이프 | 빈 줄(문단 경계) | 연속한 `*` */
const TOKEN = /(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)|\\[\s\S]|\n[ \t]*\n|\*+/g;

const isSpace = (ch: string | undefined): boolean => ch === undefined || /\s/.test(ch);
const isPunctuation = (ch: string | undefined): boolean =>
  ch !== undefined && /[\p{P}\p{S}]/u.test(ch);
const isLetter = (ch: string | undefined): boolean => !isSpace(ch) && !isPunctuation(ch);

export function fixAdjacentEmphasis(source: string): string {
  const insertAt: number[] = [];
  let open: number | null = null;

  for (const match of source.matchAll(TOKEN)) {
    const start = match.index;
    const end = start + match[0].length;
    if (match[0].startsWith("\n")) {
      open = null;
      continue;
    }
    if (match[0] !== "**") continue;

    const before = source[start - 1];
    const after = source[end];
    if (open === null) {
      if (!isSpace(after)) open = start;
      continue;
    }
    if (isSpace(before)) continue;

    const openInner = open + 2;
    if (isLetter(source[open - 1]) && isPunctuation(source[openInner])) insertAt.push(openInner);
    if (isPunctuation(before) && isLetter(after)) insertAt.push(start);
    open = null;
  }

  let result = "";
  let last = 0;
  for (const index of insertAt) {
    result += source.slice(last, index) + WORD_JOINER;
    last = index;
  }
  return result + source.slice(last);
}
