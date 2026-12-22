from __future__ import annotations

import json
import re
from typing import Any

import pytest
from django.conf import settings

from apps.advisor import agent
from apps.advisor.reasons import (
    LIST_SETTING_LABELS,
    SETTING_LABELS,
    SETTING_VALUE_LABELS,
    build_lab_guidance,
    build_misconception_reason,
)


def test_panel_steps_guidance_names_steps_not_misconception() -> None:
    reason = build_misconception_reason(
        "힙 영역",
        {
            "steps": [
                {"title": "스택을 공유하면 생기는 일", "body": "본문"},
                {"title": "독립 영역과 공유 영역 구분", "body": "본문"},
            ]
        },
    )
    assert reason == (
        "퀴즈에서 '힙 영역' 선택지를 골랐어요. 과제 실험에서 「스택을 공유하면 생기는 일」 → "
        "「독립 영역과 공유 영역 구분」 단계를 차례로 읽으며, 처음 고른 답과 어디가 다른지 "
        "확인해 봐요."
    )
    assert "본문" not in reason


def test_more_than_three_steps_are_cut_with_etc() -> None:
    steps = [{"title": f"단계 {i}"} for i in range(1, 6)]
    guidance = build_lab_guidance({"steps": steps})
    assert "「단계 3」 등 단계를" in guidance
    assert "단계 4" not in guidance


def test_scalar_settings_guidance_formats_booleans_and_skips_nested() -> None:
    guidance = build_lab_guidance(
        {"dns_cached": True, "keep_alive": False, "jobs": [{"id": "P1"}], "tls_version": "1.2"}
    )
    assert guidance.startswith(
        "과제 실험은 DNS 캐시 켬, Keep-Alive 끔, TLS 버전 1.2 등의 설정으로 열려요."
    )
    assert "jobs" not in guidance


def test_no_override_and_no_answer_use_generic_guidance() -> None:
    reason = build_misconception_reason(None, {})
    assert reason == (
        "퀴즈에서 이 문제를 틀렸어요. 과제 실험에서 시뮬레이터를 직접 돌려 보고, "
        "결과가 처음 예상한 것과 같은지 확인해 봐요."
    )
    assert build_misconception_reason(False, None).startswith("퀴즈에서 'X' 선택지를 골랐어요.")


def test_long_answer_label_is_truncated() -> None:
    reason = build_misconception_reason("가" * 80, None)
    assert f"'{'가' * 50}…'" in reason


def test_llm_empty_reason_falls_back_to_guidance_without_misconception() -> None:
    assert agent._finalize_reason(None) == build_lab_guidance(None)
    assert agent._finalize_reason("직접 돌려 봐요.") == "직접 돌려 봐요."


URL_JOURNEY_BASE = {
    "url": "https://campus.example/lab",
    "dns_cached": False,
    "https": True,
    "tls_version": "1.3",
    "rtt_ms": 50,
    "packet_loss": 0,
    "keep_alive": False,
    "seed": 1,
}
CPU_BASE = {
    "algorithm": "FCFS",
    "quantum": 2,
    "context_switch": 0,
    "processes": [{"id": "P1", "arrival": 0, "burst": 14}],
}
DB_INDEX_BASE = {
    "rows": 100_000,
    "index": "none",
    "query": "point",
    "selectivity": 0.01,
    "fanout": 100,
    "rows_per_page": 100,
}
HASH_TABLE_BASE = {
    "capacity": 8,
    "hash": "mod",
    "collision": "chaining",
    "max_load_factor": 0.75,
    "keys": [12, 7, 33, 21, 5],
}
CHECK_TAIL = " 시뮬레이터를 돌려 결과 수치가 처음 예상한 것과 같은지 확인해 봐요."


@pytest.mark.parametrize(
    ("base", "override", "expected"),
    [
        (URL_JOURNEY_BASE, {"tls_version": "1.2", "keep_alive": False}, "TLS 버전 1.2 설정으로"),
        (URL_JOURNEY_BASE, {"dns_cached": True}, "DNS 캐시 켬 설정으로"),
        (URL_JOURNEY_BASE, {"packet_loss": 0.2, "seed": 1}, "패킷 손실률 20% 설정으로"),
        (CPU_BASE, {"algorithm": "SJF"}, "알고리즘 SJF 설정으로"),
        (
            CPU_BASE,
            {"algorithm": "RR", "quantum": 1, "context_switch": 1},
            "알고리즘 RR, 타임 퀀텀 1, 문맥 교환 비용 1 설정으로",
        ),
        (
            DB_INDEX_BASE,
            {"rows": 1_000_000, "selectivity": 0.05, "fanout": 4},
            "행 수 1,000,000, 선택도 0.05, 노드당 키 수 4 설정으로",
        ),
        (
            URL_JOURNEY_BASE,
            {"rtt_ms": 100, "https": False},
            "HTTPS 끔, 왕복 지연 RTT 100ms 설정으로",
        ),
        (
            DB_INDEX_BASE,
            {"index": "btree", "query": "range", "rows": 1_000_000},
            "인덱스 B+트리, 조회 방식 범위 조회, 행 수 1,000,000 설정으로",
        ),
        (
            HASH_TABLE_BASE,
            {"hash": "multiplicative", "collision": "linear_probing"},
            "해시 함수 곱셈 (multiplicative), 충돌 처리 선형 탐사 설정으로",
        ),
        (HASH_TABLE_BASE, {"hash": "bad"}, "해시 함수 항상 0번 (bad) 설정으로"),
        (DB_INDEX_BASE, {"rows_per_page": 10}, "페이지당 행 수 10 설정으로"),
        (
            HASH_TABLE_BASE,
            {"capacity": 16, "max_load_factor": 1.0},
            "사물함 수 16, 최대 적재율 1 설정으로",
        ),
    ],
)
def test_full_synced_config_describes_only_changed_settings(
    base: dict[str, Any], override: dict[str, Any], expected: str
) -> None:
    # Content sync stores {**base, **override}, so the guidance has to diff it.
    guidance = build_lab_guidance({**base, **override}, base)
    assert guidance == f"과제 실험은 {expected} 열려요.{CHECK_TAIL}"


def test_changed_list_setting_is_mentioned_briefly() -> None:
    processes = [{"id": "P1", "arrival": 0, "burst": 4}]
    guidance = build_lab_guidance(
        {**CPU_BASE, "algorithm": "RR", "quantum": 1, "processes": processes}, CPU_BASE
    )
    assert guidance == (
        "과제 실험은 알고리즘 RR, 타임 퀀텀 1 설정으로 열리고, 프로세스 구성도 바뀌어요."
        + CHECK_TAIL
    )
    only_list = build_lab_guidance({**CPU_BASE, "processes": processes}, CPU_BASE)
    assert only_list == f"과제 실험은 프로세스 구성을 바꿔서 열려요.{CHECK_TAIL}"


def test_changed_hash_table_keys_use_screen_name_and_matching_particle() -> None:
    only_keys = build_lab_guidance({**HASH_TABLE_BASE, "keys": [1, 9]}, HASH_TABLE_BASE)
    assert only_keys == f"과제 실험은 넣을 키를 바꿔서 열려요.{CHECK_TAIL}"
    with_capacity = build_lab_guidance(
        {**HASH_TABLE_BASE, "capacity": 4, "keys": [1, 9]}, HASH_TABLE_BASE
    )
    assert with_capacity == (
        f"과제 실험은 사물함 수 4 설정으로 열리고, 넣을 키도 바뀌어요.{CHECK_TAIL}"
    )


def test_db_index_and_hash_table_names_match_simulator_screens() -> None:
    names = {
        "index": "인덱스",
        "query": "조회 방식",
        "rows": "행 수",
        "selectivity": "선택도",
        "fanout": "노드당 키 수",
        "rows_per_page": "페이지당 행 수",
        "hash": "해시 함수",
        "collision": "충돌 처리",
        "capacity": "사물함 수",
        "max_load_factor": "최대 적재율",
    }
    assert {key: SETTING_LABELS[key] for key in names} == names
    assert LIST_SETTING_LABELS["keys"] == "넣을 키"


def test_value_label_that_repeats_setting_name_is_not_doubled() -> None:
    base = {**DB_INDEX_BASE, "index": "btree", "query": "range"}
    guidance = build_lab_guidance({**base, "index": "none", "query": "point"}, base)
    assert guidance == (
        f"과제 실험은 인덱스 없음, 조회 방식 한 건 조회 설정으로 열려요.{CHECK_TAIL}"
    )


def test_value_without_label_is_shown_as_is() -> None:
    guidance = build_lab_guidance({**HASH_TABLE_BASE, "hash": "sha1"}, HASH_TABLE_BASE)
    assert guidance.startswith("과제 실험은 해시 함수 sha1 설정으로")
    # The same text under another setting is not translated.
    assert "주소 none" in build_lab_guidance({"url": "none"})


def test_every_schema_choice_has_a_screen_label() -> None:
    shown_as_is = {"algorithm", "tls_version"}
    schema_dir = settings.BASE_DIR.parent / "docs/openapi/schemas/experiment-types"
    checked = set()
    for type_key in ("cpu_scheduler", "url_journey", "db_index", "hash_table"):
        schema = json.loads((schema_dir / f"{type_key}.json").read_text(encoding="utf-8"))
        for key, prop in schema["properties"].items():
            if "enum" in prop and key not in shown_as_is:
                assert set(prop["enum"]) == set(SETTING_VALUE_LABELS[key]), f"{type_key}.{key}"
                checked.add(key)
    assert checked == set(SETTING_VALUE_LABELS)


def test_unknown_setting_key_is_never_shown_raw() -> None:
    guidance = build_lab_guidance({**CPU_BASE, "new_option": 3}, CPU_BASE)
    assert "new_option" not in guidance
    assert guidance == f"과제 실험은 기본 설정을 바꿔서 열려요.{CHECK_TAIL}"


def test_config_equal_to_base_uses_generic_guidance() -> None:
    assert build_lab_guidance(dict(CPU_BASE), CPU_BASE) == build_lab_guidance(None)


def test_step_title_ending_with_step_word_is_not_doubled() -> None:
    guidance = build_lab_guidance(
        {"steps": [{"title": "지수 증가"}, {"title": "선형 증가는 혼잡 회피 단계"}]}
    )
    assert "「선형 증가는 혼잡 회피 단계」를 차례로" in guidance
    many = build_lab_guidance({"steps": [{"title": f"{i} 단계"} for i in range(4)]})
    assert "「2 단계」 등을 차례로" in many


def test_every_schema_setting_has_a_screen_label() -> None:
    schema_dir = settings.BASE_DIR.parent / "docs/openapi/schemas/experiment-types"
    for type_key in ("cpu_scheduler", "url_journey", "db_index", "hash_table"):
        schema = json.loads((schema_dir / f"{type_key}.json").read_text(encoding="utf-8"))
        for key, prop in schema["properties"].items():
            labels = LIST_SETTING_LABELS if prop["type"] == "array" else SETTING_LABELS
            assert key in labels, f"{type_key}.{key}"


@pytest.mark.parametrize("answer", ["SJF", False, None])
@pytest.mark.parametrize("config", [None, {"algorithm": "SJF"}, {"steps": [{"title": "단계"}]}])
def test_rule_path_reason_never_starts_with_question_key(answer: Any, config: Any) -> None:
    reason = build_misconception_reason(answer, config, CPU_BASE)
    assert reason.startswith("퀴즈에서 ")
    assert not re.search(r"[qQ]\d", reason)
