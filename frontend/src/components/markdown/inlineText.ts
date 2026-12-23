export interface InlineGroup {
  bold: boolean;
  parts: { text: string; code: boolean }[];
}

/**
 * 퀴즈 문구에 쓰는 `코드`와 **굵게** 두 가지만 나눈다. 짝이 맞지 않는 기호는 글자 그대로 둔다.
 * 선택지에 나오는 `*`, `_`, `<` 같은 기호를 건드리지 않으려고 마크다운 전체를 해석하지 않는다.
 */
export function parseInlineText(source: string): InlineGroup[] {
  // 홀수 번째 조각이 코드다. 닫히지 않은 백틱은 정규식에 걸리지 않아 글자로 남는다.
  const chunks = source.split(/`([^`\n]+)`/);
  const marks = chunks
    .filter((_, i) => i % 2 === 0)
    .reduce((sum, chunk) => sum + chunk.split("**").length - 1, 0);

  let group: InlineGroup = { bold: false, parts: [] };
  const groups = [group];
  chunks.forEach((chunk, i) => {
    if (i % 2 === 1) {
      group.parts.push({ text: chunk, code: true });
      return;
    }
    const pieces = marks % 2 === 0 ? chunk.split("**") : [chunk];
    pieces.forEach((text, j) => {
      if (j > 0) {
        group = { bold: !group.bold, parts: [] };
        groups.push(group);
      }
      if (text) group.parts.push({ text, code: false });
    });
  });
  return groups.filter(({ parts }) => parts.length > 0);
}
