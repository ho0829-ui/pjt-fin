from __future__ import annotations

import time
from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.lounge.excerpt import make_excerpt
from apps.lounge.models import POST_BODY_MAX_LENGTH, Post
from apps.lounge.tests.conftest import auth


def _plain(body: str) -> str:
    return make_excerpt(body, 1000)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("# 제목\n본문", "제목 본문"),
        ("### 닫는 제목 ###\n본문", "닫는 제목 본문"),
        ("제목\n===\n본문\n\n---\n\n끝", "제목 본문 끝"),
        ("- 하나\n* 둘\n+ 셋\n  - [x] 넷", "하나 둘 셋 넷"),
        ("> 인용\n> > 겹친 인용\n\n답", "인용 겹친 인용 답"),
        ("**굵게** 그리고 *기울임*, ***둘 다***, ~~취소~~", "굵게 그리고 기울임, 둘 다, 취소"),
        ("__굵게__ 와 _기울임_", "굵게 와 기울임"),
        ("이것은**중요**해요. **핵심(요약)**입니다", "이것은중요해요. 핵심(요약)입니다"),
        ("**줄을\n넘는 굵은 글씨**", "줄을 넘는 굵은 글씨"),
        ("**굵고 *기울임***", "굵고 기울임"),
        ("`ls -al`과 ``a ` b``", "ls -al과 a ` b"),
        ("**`run()`** 호출", "run() 호출"),
        ("앞\n```python\nx = a * b  # 곱\n```\n뒤", "앞 x = a * b # 곱 뒤"),
        ("~~~\n코드\n~~~\n뒤", "코드 뒤"),
        ("> ```\n> print(1)\n> ```\n뒤", "print(1) 뒤"),
        ("```\n안 닫힌 **코드**", "안 닫힌 **코드**"),
        ("[문서](https://example.com/a_(b)) 참고", "문서 참고"),
        ('[문서](https://example.com "제목") 참고', "문서 참고"),
        ("앞 ![그림](/a.png) 뒤", "앞 뒤"),
        ("[![배지](/b.svg)](https://example.com) 뒤", "뒤"),
        ("<https://example.com/x> 참고", "https://example.com/x 참고"),
        ("첫 줄<br>둘째 <b>굵게</b>는 <a href='/x'>링크</a>", "첫 줄 둘째 굵게는 링크"),
        ('<img src="/x.png" alt="그림" /><input disabled>뒤', "뒤"),
        ("<p>문단</p><p>다음</p><!-- 메모 -->", "문단 다음"),
        (r"\*별표\* 그대로", "*별표* 그대로"),
        ("여러   칸\t그리고\r\n\r\n\r\n줄", "여러 칸 그리고 줄"),
        ("---\n![그림](/a.png)", ""),
    ],
)
def test_removes_markdown_symbols(body: str, expected: str) -> None:
    assert _plain(body) == expected


@pytest.mark.parametrize(
    "text",
    [
        "a * b * c",
        "2*3*4 = 24",
        "x**2 + y**2",
        "2**10은 1024, 2**20은 1048576",
        "n*(n-1)*2",
        "int *p, *q; char **argv",
        "(*p)+(*q)",
        "def f(*args, **kwargs)와 g(**opts)",
        "SELECT *, COUNT(*) FROM t",
        "src/**/*.js와 test/**/*.js",
        "*.py, *.txt 파일",
        "snake_case와 my_long_name",
        "__init__과 __my_dunder__ 메서드",
        "C#과 F# 비교",
        "#태그 #1 문제",
        "C++ / a - b / 5 > 3 > 1",
        ">= 5이면 느려요",
        "-5도와 +3점",
        "1. 설치 2. 실행",
        "vector<int> v; Map<K, V> m; #include <stdio.h>",
        "a < b 이고 c > d",
        "if (a<b && b>c) return",
        "arr[i] = arr[j]",
        "별점 ***** 다섯 개",
        "안녕~ 반가워요~~",
        "백틱(`) 하나",
        "2026. 12. 24 발표",
        "C:\\temp\\new",
    ],
)
def test_keeps_meaningful_symbols(text: str) -> None:
    assert _plain(text) == text


def test_cuts_after_cleaning() -> None:
    # 자른 뒤 정리하면 기호·주소가 길이를 차지해 글이 거의 남지 않는다
    body = "![그림](https://example.com/" + "a" * 200 + ".png)\n\n**" + "가" * 300 + "**"
    assert make_excerpt(body, 120) == "가" * 120


@pytest.mark.parametrize(
    "unit",
    [
        "`",
        "` ",
        "`a``b",
        "*a",
        "* a",
        "**a ",
        "a** **",
        "_a ",
        "~~a",
        "[",
        "[a",
        "[[a]",
        "[a](",
        "[a](x",
        '[a](x "',
        "![",
        "![a](",
        "(",
        "<",
        "<a ",
        '<a b="',
        "<a b c",
        "<b",
        "<!--",
        "<https://",
        ">",
        "> ",
        "- ",
        "#",
        "\\",
        "\\*",
        "__a",
        "\ue0000\ue001",
        " ",
        "\n",
        "```\n",
        "a\n",
    ],
)
def test_long_strange_input_is_fast(unit: str) -> None:
    body = (unit * POST_BODY_MAX_LENGTH)[: POST_BODY_MAX_LENGTH * 10]
    started = time.perf_counter()
    make_excerpt(body, 120)
    make_excerpt("가" + body, 120)
    # 선형이면 수십 ms다. 제곱으로 늘면 10만 자에서 수십 초가 걸린다
    assert time.perf_counter() - started < 2


@pytest.mark.django_db
def test_list_excerpt_is_plain_and_body_is_unchanged(api_client: APIClient, make_user: Any) -> None:
    body = "## 질문\n\n**RR**에서 `quantum`이 <script>alert(1)</script> [글](https://example.com)"
    res = api_client.post(
        "/api/v1/posts",
        {"category": "question", "title": "미리보기", "body": body},
        format="json",
        **auth(make_user("writer")),
    )
    assert res.status_code == 201
    post_id = res.json()["data"]["id"]

    item = api_client.get("/api/v1/posts").json()["data"]["posts"][0]
    assert item["excerpt"] == "질문 RR에서 quantum이 alert(1) 글"
    assert api_client.get(f"/api/v1/posts/{post_id}").json()["data"]["body"] == body
    assert Post.objects.get(pk=post_id).body == body
