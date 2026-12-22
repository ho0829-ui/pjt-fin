/**
 * 스트리밍 중인 조교 답을 그리기 전에, 아직 다 오지 않은 마크다운 표기를 정리한다.
 * 화면에 그릴 문자열만 만들고 저장되는 `message.content`는 건드리지 않는다.
 *
 * - 마지막 블록(문단·목록 항목·표의 행)에서 닫히지 않은 `**`와 인라인 코드를 닫는다.
 * - 뜻이 아직 정해지지 않은 끝 기호를 숨긴다(내용 없는 `**`, `**용어*`의 마지막 `*`,
 *   줄 첫머리의 `-`·`1.`·`#` 등). 특히 문단 아래의 `-` 하나는 윗줄을 제목으로 바꿔 화면이 크게 튄다.
 */

/** 기호만 있고 내용이 아직 없는 마지막 줄 */
const UNDECIDED_LAST_LINE = /(^|\n)[ \t]*(?:[-=+*`]+|\d+[.)]?|#{1,6}|>)[ \t]*$/;
/** 마지막 블록이 시작하는 자리: 빈 줄, 또는 목록·제목·인용·표 줄의 첫머리 */
const BLOCK_START = /\n[ \t]*(?=\n)|\n(?=[ \t]*(?:[-*+]|\d+[.)]|#{1,6}|>|\|)(?:[ \t]|$))/g;
const FENCE_LINE = /^ {0,3}(?:[-*+>] +|\d+[.)] +)?\s*(`{3,}|~{3,})(.*)$/;
/** 이스케이프 | 연속한 백틱 | 연속한 별표 */
const TOKEN = /\\[\s\S]|`+|\*+/g;

/** 끝이 코드 블록 안인지, 그리고 마지막으로 닫힌 코드 블록의 다음 줄이 시작하는 위치 */
function scanFences(source: string): { inside: boolean; closedEnd: number } {
  let fence: string | null = null;
  let closedEnd = 0;
  let offset = 0;
  for (const line of source.split("\n")) {
    offset += line.length + 1;
    const [, marker, rest] = FENCE_LINE.exec(line) ?? [];
    if (!marker) continue;
    if (fence === null) {
      fence = marker;
    } else if (marker[0] === fence[0] && marker.length >= fence.length && !rest?.trim()) {
      fence = null;
      closedEnd = Math.min(offset, source.length);
    }
  }
  return { inside: fence !== null, closedEnd };
}

/** `from` 뒤에서 마지막 블록이 시작하는 위치 */
function lastBlockStart(source: string, from: number): number {
  let start = from;
  for (const match of source.matchAll(BLOCK_START)) {
    start = Math.max(start, match.index + match[0].length);
  }
  return start;
}

/** 블록 끝에서 아직 열려 있는 코드·굵은 글씨. 없으면 null. */
function scanOpenMarks(block: string): { code: Mark | null; strong: Mark | null } {
  let code: Mark | null = null;
  let strong: Mark | null = null;
  for (const match of block.matchAll(TOKEN)) {
    const text = match[0];
    const end = match.index + text.length;
    if (code) {
      if (text === code.text) code = null;
      continue;
    }
    if (text.startsWith("`")) {
      code = { text, end };
    } else if (text.startsWith("**")) {
      const before = block[match.index - 1];
      const after = block[end];
      if (strong && before && !/\s/.test(before)) strong = null;
      else if (!strong && (after === undefined || !/\s/.test(after))) strong = { text, end };
    }
  }
  return { code, strong };
}

interface Mark {
  text: string;
  /** 여는 기호가 끝나는 위치 */
  end: number;
}

export function settleStreamingMarkdown(source: string): string {
  const settled = source.replace(UNDECIDED_LAST_LINE, "$1");
  const { inside, closedEnd } = scanFences(settled);
  if (inside) return settled;

  // 닫힌 코드 블록 안의 빈 줄·`#`·`-`를 블록의 시작으로 보지 않게, 그 뒤부터만 본다.
  const start = lastBlockStart(settled, closedEnd);
  const head = settled.slice(0, start);
  let block = settled.slice(start).trimEnd();

  // `**용어*`, `단어 *`처럼 홀로 온 끝 별표는 다음 글자가 와야 뜻이 정해진다.
  if (!scanOpenMarks(block).code) block = block.replace(/(^|[^*\\])\*$/, "$1").trimEnd();

  const { code, strong } = scanOpenMarks(block);
  if (code) {
    if (code.end === block.length) block = block.slice(0, -code.text.length).trimEnd();
    else block += code.text;
  }
  if (strong) {
    if (strong.end >= block.length) block = block.slice(0, strong.end - strong.text.length);
    else block += strong.text;
  }
  return (head + block).trimEnd();
}
