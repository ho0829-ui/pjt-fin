from __future__ import annotations

from apps.advisor import agent
from apps.advisor.reasons import build_lab_guidance, build_misconception_reason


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
        "퀴즈에서 '힙 영역'을(를) 골랐어요. 과제 실험에서 「스택을 공유하면 생기는 일」 → "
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
    assert guidance.startswith("과제 실험은 dns_cached 켬, keep_alive 끔, tls_version 1.2(으)로")
    assert "jobs" not in guidance


def test_no_override_and_no_answer_use_generic_guidance() -> None:
    reason = build_misconception_reason(None, {})
    assert reason == (
        "퀴즈에서 이 문제를 틀렸어요. 과제 실험에서 시뮬레이터를 직접 돌려 보고, "
        "결과가 처음 예상한 것과 같은지 확인해 봐요."
    )
    assert build_misconception_reason(False, None).startswith("퀴즈에서 'X'을(를) 골랐어요.")


def test_long_answer_label_is_truncated() -> None:
    reason = build_misconception_reason("가" * 80, None)
    assert f"'{'가' * 50}…'" in reason


def test_llm_empty_reason_falls_back_to_guidance_without_misconception() -> None:
    assert agent._finalize_reason(None) == build_lab_guidance(None)
    assert agent._finalize_reason("직접 돌려 봐요.") == "직접 돌려 봐요."
