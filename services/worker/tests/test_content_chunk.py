"""Chunk rules (F-TA-2): `##` split, preamble, code fences, long sections, hashes."""

import hashlib

from app.content.chunk import (
    CHUNK_MAX_CHARS,
    HEADING_MAX_CHARS,
    chunk_experiment,
    split_long,
    split_sections,
)

TITLE = "CPU 스케줄링 실험실"


def test_split_at_h2_only() -> None:
    body = (
        "## 개념 소개\n준비 큐에서 고른다.\n\n### 세부\n하위 절은 같은 청크.\n\n"
        "## 실험 방법 ##\n알고리즘을 바꾼다.\n"
    )
    chunks = chunk_experiment(TITLE, body)
    assert [(c.heading, c.content) for c in chunks] == [
        ("개념 소개", "준비 큐에서 고른다.\n\n### 세부\n하위 절은 같은 청크."),
        ("실험 방법", "알고리즘을 바꾼다."),
    ]
    assert chunks[0].embed_text == f"{TITLE} — 개념 소개\n\n{chunks[0].content}"
    assert chunks[0].content_hash == hashlib.sha256(chunks[0].embed_text.encode()).hexdigest()


def test_preamble_uses_title_and_empty_sections_are_dropped() -> None:
    body = "\r\n머리 설명 문단.\r\n\r\n## 빈 절\r\n\r\n## 관찰 포인트\r\n그래프를 본다.\r\n"
    chunks = chunk_experiment(TITLE, body)
    assert [(c.heading, c.content) for c in chunks] == [
        (TITLE, "머리 설명 문단."),
        ("관찰 포인트", "그래프를 본다."),
    ]
    assert chunks[0].embed_text == f"{TITLE}\n\n머리 설명 문단."
    assert chunk_experiment(TITLE, "") == []
    assert chunk_experiment(TITLE, "  \n## 제목만\n") == []


def test_h2_inside_code_fence_is_not_a_heading() -> None:
    body = (
        "## 예시\n```markdown\n## 이건 코드\n```\n뒤 문장.\n\n"
        "~~~~\n## 물결 코드\n~~~\n## 여전히 코드\n~~~~\n\n## 다음\n끝."
    )
    sections = split_sections(body)
    assert [h for h, _ in sections] == [None, "예시", "다음"]
    assert "## 여전히 코드" in sections[1][1]


def test_not_headings() -> None:
    body = "#해시태그\n###### 깊은 제목\n    ## 들여쓰기 4칸은 코드\n##붙여쓰기\n본문"
    assert [h for h, _ in split_sections(body)] == [None]


def test_long_section_split_by_paragraphs_without_overlap() -> None:
    paragraphs = [f"{i}번 문단 " + "가" * 500 for i in range(5)]  # ~506 chars each
    body = "## 긴 절\n" + "\n\n".join(paragraphs)
    chunks = chunk_experiment(TITLE, body)
    assert len(chunks) == 3
    assert all(c.heading == "긴 절" for c in chunks)
    assert all(len(c.content) <= CHUNK_MAX_CHARS for c in chunks)
    assert chunks[0].content == f"{paragraphs[0]}\n\n{paragraphs[1]}"
    assert "\n\n".join(c.content for c in chunks) == "\n\n".join(paragraphs)


def test_long_paragraph_falls_back_to_lines_sentences_and_hard_cuts() -> None:
    sentences = " ".join(f"문장 {i}은 이렇게 끝난다." for i in range(200))
    pieces = split_long(sentences, 300)
    assert len(pieces) > 1 and all(len(p) <= 300 for p in pieces)
    assert all(p.endswith("끝난다.") for p in pieces)

    blob = "x" * 2_500  # no boundary at all
    assert split_long(blob, 1_000) == ["x" * 1_000, "x" * 1_000, "x" * 500]


def test_code_fence_kept_whole_when_it_fits() -> None:
    code = "```\n" + "\n\n".join(f"line {i}" for i in range(50)) + "\n```"
    body = "## 코드\n" + "가" * 900 + "\n\n" + code
    chunks = chunk_experiment(TITLE, body)
    assert len(chunks) == 2
    assert chunks[1].content == code


def test_editing_one_section_changes_only_its_hash() -> None:
    body = "## A\n첫 절.\n\n## B\n둘째 절."
    before = chunk_experiment(TITLE, body)
    after = chunk_experiment(TITLE, body.replace("둘째 절.", "둘째 절 수정."))
    assert before[0].content_hash == after[0].content_hash
    assert before[1].content_hash != after[1].content_hash
    retitled = chunk_experiment("새 제목", body)
    assert {c.content_hash for c in retitled}.isdisjoint({c.content_hash for c in before})


def test_duplicate_chunks_collapse_and_heading_is_capped() -> None:
    body = "## 같음\n내용\n\n## 같음\n내용\n\n## " + "긴" * 300 + "\n본문"
    chunks = chunk_experiment(TITLE, body)
    assert len(chunks) == 2
    assert len(chunks[1].heading) == HEADING_MAX_CHARS
