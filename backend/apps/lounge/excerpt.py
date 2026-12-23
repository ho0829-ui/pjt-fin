"""라운지 글의 마크다운 본문을 목록 미리보기용 일반 글자로 바꾼다.

화면 렌더러를 흉내 내는 파서가 아니라 눈에 띄는 기호만 정리하는 함수다. `a * b`, `snake_case`,
`C#`, `List<int>`처럼 기호가 뜻을 가진 글은 그대로 둔다. 결과는 HTML이 아니라 글자이므로
화면에서도 글자로만 그려야 한다.

본문은 누구나 쓸 수 있으므로 모든 단계가 본문 길이에 비례하는 시간에 끝나야 한다. 정규식은
되추적하지 않는 소유 수량자(`*+`)를 쓰고, 짝 찾기는 정규식 대신 한 번 훑어서 한다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator

_FENCE = re.compile(r"\s*+(`{3,}+|~{3,}+)([^`]*+)$")
_QUOTE = re.compile(r"\s*+>(?!=)")
_BULLET = re.compile(r"\s*+[-*+](?:\s++(?:\[[ xX]\]\s++)?|$)")
_HEADING = re.compile(r"\s*+#{1,6}+(?:\s++|$)")

_ESCAPE_OR_TICKS = re.compile(r"\\[!-/:-@\[-`{-~]|`++")
_TICKS = re.compile(r"`++")
_DUNDER = re.compile(r"(?<!\w)__[A-Za-z0-9]++(?:_[A-Za-z0-9]++)*+__(?!\w)")

_LINK_TARGET = r"""\((?:[^()\s]|\([^()\s]*+\))*+(?:\s++(?:"[^"]*+"|'[^']*+'))?+\s*+\)"""
_IMAGE = re.compile(r"!\[[^\[\]]*+\]" + _LINK_TARGET)
_LINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*+\])*+)\]" + _LINK_TARGET)
_AUTOLINK = re.compile(r"<(https?://[^\s<>]++)>")

# `List<int>`, `<stdio.h>`, `Map<K, V>`를 지우지 않도록 실제 HTML 태그 이름만 지운다
_BLOCK_TAGS = (
    "blockquote|br|dd|details|div|dl|dt|h[1-6]|hr|li|ol|p|pre|summary|table|tbody|td|th|thead|tr|ul"
)
_INLINE_TAGS = (
    "a|abbr|b|button|code|del|em|embed|font|form|i|iframe|img|input|ins|kbd|link|mark|meta|object"
    "|s|script|small|span|strike|strong|style|sub|sup|svg|u|video"
)
# 속성 모양까지 봐야 `a<b && b>c`의 `<b && b>`를 태그로 잘못 지우지 않는다
_ATTRIBUTE_VALUE = r"""(?:"[^"<>]*+"|'[^'<>]*+'|[^\s"'<>=]++)"""
_TAG_REST = rf"(?:\s++[A-Za-z_:@][\w:.-]*+(?:\s*+=\s*+{_ATTRIBUTE_VALUE})?+)*+\s*+/?+>"
_BLOCK_TAG = re.compile(rf"</?+(?:{_BLOCK_TAGS}){_TAG_REST}")
_INLINE_TAG = re.compile(rf"</?+(?:{_INLINE_TAGS}){_TAG_REST}")

_EMPHASIS_RUN = re.compile(r"\*++|_++|~~")
_HELD = re.compile("\ue000([0-9]++)\ue001")


def make_excerpt(body: str, length: int) -> str:
    """본문 앞부분을 기호 없는 한 줄 글자로 바꿔 `length`자까지 자른다."""
    parts: list[str] = []
    size = 0
    for text, is_code in _blocks(body.replace("\ue000", "").replace("\ue001", "")):
        plain = " ".join((text if is_code else _inline(text)).split())
        if not plain:
            continue
        parts.append(plain)
        size += len(plain) + 1
        if size > length:
            break
    return " ".join(parts)[:length].rstrip()


def _blocks(body: str) -> Iterator[tuple[str, bool]]:
    """(글, 코드 블록 안인지)를 차례로 낸다. 이어진 문단 줄은 하나로 합친다."""
    paragraph: list[str] = []
    fence = ""
    fence_quoted = False
    for line in body.splitlines():
        if fence:
            quote = _QUOTE.match(line) if fence_quoted else None
            code = line[quote.end() :] if quote is not None else line
            mark = code.strip()
            if len(mark) >= len(fence) and mark == fence[0] * len(mark):
                fence = ""
            else:
                yield code, True
            continue

        if not line.strip():
            if paragraph:
                yield " ".join(paragraph), False
                paragraph = []
            continue

        text, is_heading, has_marker = _strip_markers(line)
        opening = _FENCE.match(text)
        starts_block = opening is not None or has_marker or not text.strip() or _is_rule(text)
        if starts_block and paragraph:
            yield " ".join(paragraph), False
            paragraph = []
        if opening is not None:
            fence = opening[1]
            fence_quoted = _QUOTE.match(line) is not None
        elif is_heading:
            yield text, False
        elif not _is_rule(text):
            paragraph.append(text)
    if paragraph:
        yield " ".join(paragraph), False


def _strip_markers(line: str) -> tuple[str, bool, bool]:
    """줄 앞의 인용·목록·제목 기호를 뗀다. 번호 목록의 번호는 순서라는 뜻이 있어 남긴다."""
    if _is_rule(line):  # `* * *`를 목록 기호로 떼지 않는다
        return line, False, False
    pos = 0
    while (found := _QUOTE.match(line, pos) or _BULLET.match(line, pos)) is not None:
        pos = found.end()
    heading = _HEADING.match(line, pos)
    if heading is None:
        return line[pos:], False, pos > 0
    text = line[heading.end() :].rstrip()
    without_closing = text.rstrip("#")
    if without_closing != text and (not without_closing or without_closing[-1].isspace()):
        text = without_closing
    return text, True, True


def _is_rule(line: str) -> bool:
    """가로줄(`---`, `* * *`)과 제목 밑줄(`===`)."""
    mark = "".join(line.split())
    return len(mark) >= 3 and mark[0] in "-*_=" and mark == mark[0] * len(mark)


def _inline(text: str) -> str:
    held: list[str] = []

    def hold(value: str) -> str:
        held.append(value)
        return f"\ue000{len(held) - 1}\ue001"

    text = _hold_code_and_escapes(text, hold)
    text = _DUNDER.sub(lambda m: hold(m[0]), text)
    text = _drop_comments(text)
    text = _IMAGE.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = _AUTOLINK.sub(r"\1", text)
    text = _BLOCK_TAG.sub(" ", text)
    text = _INLINE_TAG.sub("", text)
    text = _strip_emphasis(text)
    return _HELD.sub(lambda m: held[int(m[1])], text)


def _hold_code_and_escapes(text: str, hold: Callable[[str], str]) -> str:
    """`코드`와 `\\*`는 뒤 단계가 건드리지 않게 따로 둔다. 짝 없는 백틱은 글자로 남긴다."""
    runs = [(m.start(), m.end()) for m in _TICKS.finditer(text)]
    next_same: dict[int, tuple[int, int]] = {}
    seen: dict[int, tuple[int, int]] = {}
    for start, end in reversed(runs):
        if end - start in seen:
            next_same[start] = seen[end - start]
        seen[end - start] = (start, end)

    out: list[str] = []
    pos = 0
    while (found := _ESCAPE_OR_TICKS.search(text, pos)) is not None:
        out.append(text[pos : found.start()])
        pos = found.end()
        if found[0][0] == "\\":
            out.append(hold(found[0][1]))
        elif (closing := next_same.get(found.start())) is not None:
            out.append(hold(text[pos : closing[0]]))
            pos = closing[1]
        else:
            out.append(hold(found[0]))
    out.append(text[pos:])
    return "".join(out)


def _drop_comments(text: str) -> str:
    out: list[str] = []
    pos = 0
    while (start := text.find("<!--", pos)) >= 0 and (end := text.find("-->", start + 4)) >= 0:
        out.append(text[pos:start])
        pos = end + 3
    out.append(text[pos:])
    return "".join(out)


def _strip_emphasis(text: str) -> str:
    """짝이 맞는 `**`·`*`·`_`·`~~`만 지운다. 곱셈·포인터·변수 이름에 쓴 기호는 남긴다."""
    runs = list(_EMPHASIS_RUN.finditer(text))
    keep = [m.end() - m.start() for m in runs]
    openers: dict[str, list[int]] = {"*": [], "_": [], "~": []}
    for i, run in enumerate(runs):
        mark = run[0][0]
        before = text[run.start() - 1] if run.start() > 0 else " "
        after = text[run.end()] if run.end() < len(text) else " "
        can_open, can_close = _roles(mark, before, after)
        stack = openers[mark]
        while can_close and keep[i] and stack:
            used = min(keep[i], keep[stack[-1]], 2)
            keep[i] -= used
            keep[stack[-1]] -= used
            if not keep[stack[-1]]:
                stack.pop()
        if can_open and keep[i]:
            stack.append(i)

    out: list[str] = []
    pos = 0
    for run, left in zip(runs, keep, strict=True):
        out.append(text[pos : run.start()])
        out.append(run[0][:left])
        pos = run.end()
    out.append(text[pos:])
    return "".join(out)


def _roles(mark: str, before: str, after: str) -> tuple[bool, bool]:
    """이 기호가 강조를 열 수 있는지, 닫을 수 있는지."""
    if mark == "_":
        inside_word = _is_word(before) and _is_word(after)
    else:
        # `2**10`은 연산자다. 한글은 `이것은**중요**해요`처럼 붙여 쓰므로 영문·숫자만 본다
        inside_word = _is_ascii_word(before) and _is_ascii_word(after)
    if inside_word:
        return False, False
    outer_word = _is_word if mark == "_" else _is_ascii_word
    can_open = (
        not after.isspace()
        and after not in ",.;:)]}!?/"
        and not (_is_punctuation(after) and outer_word(before))
    )
    can_close = (
        not before.isspace()
        and before not in "([{"
        and not (_is_punctuation(before) and outer_word(after))
    )
    if mark == "_":
        can_open = can_open and not _is_word(before)
        can_close = can_close and not _is_word(after)
    return can_open, can_close


def _is_word(char: str) -> bool:
    return char.isalnum() or char == "_"


def _is_ascii_word(char: str) -> bool:
    return char.isascii() and _is_word(char)


def _is_punctuation(char: str) -> bool:
    return char.isascii() and not char.isalnum() and not char.isspace()
