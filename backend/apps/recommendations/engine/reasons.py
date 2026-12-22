from __future__ import annotations

from collections.abc import Set

from apps.recommendations.engine.scoring import ScoredCandidate

_DIGIT_BATCHIM = frozenset({"0", "1", "3", "6", "7", "8"})
_ACRONYM_BATCHIM = frozenset({"l", "m", "n", "r"})
_ENGLISH_CONSONANT_BATCHIM = frozenset({"b", "g", "k", "l", "m", "n", "p", "r", "t"})
_ENGLISH_VOWELS = frozenset({"a", "e", "i", "o", "u"})
_SIGNAL_PRIORITY = ("post", "misconception", "prereq", "cf", "follow")


def _extract_last_word_char(text: str) -> tuple[str, str]:
    """끝부분 문장부호·괄호·공백을 무시하고 마지막 문자와 바로 앞 문자를 반환한다."""
    stripped = text.strip()
    idx = len(stripped) - 1
    while idx >= 0 and not stripped[idx].isalnum():
        idx -= 1
    if idx < 0:
        return "", ""
    prev = stripped[idx - 1] if idx > 0 else ""
    return stripped[idx], prev


def has_batchim(word: str) -> bool:
    """한국어 단어(한글·숫자·영문 약어/단어)의 끝소리 받침 유무를 판별한다."""
    ch, prev = _extract_last_word_char(word)
    if not ch:
        return False

    code = ord(ch)
    # 한글 완성형 음절 (가~힣)
    if 0xAC00 <= code <= 0xD7A3:
        return (code - 0xAC00) % 28 != 0

    if ch.isdigit():
        return ch in _DIGIT_BATCHIM

    if ch.isascii() and ch.isalpha():
        lower = ch.lower()
        if ch.islower() and prev.isascii() and prev.isalpha():
            # 영문 소문자 단어가 -ng/-ck로 끝나면 받침 있음 (예: Lock, Stack, Paging, Hashing)
            if (prev + ch).lower() in {"ng", "ck"}:
                return True
            # 소문자 끝 + 앞 글자가 모음이면 영문 단어 자음 받침 처리 (예: Heap, Map, Set)
            if prev.lower() in _ENGLISH_VOWELS:
                return lower in _ENGLISH_CONSONANT_BATCHIM
        # 대문자 약어(CPU, SQL, HTTP, RAM 등)는 알파벳 이름의 한국어 발음 기준
        return lower in _ACRONYM_BATCHIM

    return False


def with_josa(word: str, batchim_josa: str, no_batchim_josa: str) -> str:
    """받침 유무에 맞는 조사를 붙여 반환한다. (예: with_josa('프로세스', '을', '를'))"""
    return f"{word}{batchim_josa if has_batchim(word) else no_batchim_josa}"


def build_reason(
    scored: ScoredCandidate,
    *,
    mastered_concept_ids: Set[int],
    weak_concept_ids: Set[int],
    post_concept_ids: Set[int] | None = None,
) -> str:
    """가장 크게 기여한 신호를 기준으로 추천 이유 문구를 만든다."""
    exp = scored.candidate
    contribs = scored.contributions

    if scored.is_cold_start:
        if scored.is_post_mode and post_concept_ids:
            post_c = contribs.get("post", 0.0)
            intro_c = contribs.get("intro", 0.0)
            pop_c = contribs.get("popular", 0.0)
            if post_c > 0 and post_c >= intro_c and post_c >= pop_c:
                matched = next((c for c in exp.concepts if c.id in post_concept_ids), None)
                if matched is not None:
                    return f"이 글에서 다룬 {with_josa(matched.name, '을', '를')} 직접 실험해 봐요"
            if pop_c > 0 and pop_c > intro_c:
                return "많은 연구원이 해 본 실험이에요"
            return "처음 시작하기 좋은 입문 실험이에요"

        if contribs.get("interest", 0.0) > 0:
            return f"관심 있는 {exp.building_name}의 실험이에요"
        if contribs.get("popular", 0.0) > 0 and contribs["popular"] > contribs.get("intro", 0.0):
            return "많은 연구원이 해 본 실험이에요"
        return "처음 시작하기 좋은 입문 실험이에요"

    # 개인화: 가중 기여가 가장 큰 신호 선택 (동점이면 _SIGNAL_PRIORITY 순)
    best_signal = max(
        contribs.keys(),
        key=lambda name: (
            round(contribs[name], 12),
            -(_SIGNAL_PRIORITY.index(name) if name in _SIGNAL_PRIORITY else len(_SIGNAL_PRIORITY)),
        ),
    )
    best_val = contribs.get(best_signal, 0.0)

    if best_val <= 0:
        if not exp.prerequisites or exp.difficulty == 1:
            return "기초를 다지기 좋은 입문 실험이에요"
        return "다음 단계로 도전해 보기 좋은 실험이에요"

    if best_signal == "post" and post_concept_ids:
        matched = next((c for c in exp.concepts if c.id in post_concept_ids), None)
        if matched is not None:
            return f"이 글에서 다룬 {with_josa(matched.name, '을', '를')} 직접 실험해 봐요"

    if best_signal == "misconception":
        matched = next((c for c in exp.concepts if c.id in weak_concept_ids), None)
        if matched is not None:
            return f"지난 퀴즈에서 틀린 {with_josa(matched.name, '을', '를')} 다시 다뤄요"

    if best_signal == "cf":
        return "비슷한 연구원들이 다음에 한 실험이에요"

    if best_signal == "prereq":
        if not exp.prerequisites:
            return "기초를 다지기 좋은 입문 실험이에요"
        matched_prereq = next((p for p in exp.prerequisites if p.id in mastered_concept_ids), None)
        if matched_prereq is not None:
            # 실험이 선수 개념을 다시 다루기도 하므로 아직 끝내지 않은 개념을 "다음"으로 쓴다
            next_concept = next((c for c in exp.concepts if c.id not in mastered_concept_ids), None)
            if next_concept is None and exp.concepts:
                return f"{with_josa(exp.concepts[0].name, '을', '를')} 더 깊게 살펴봐요"
            next_name = next_concept.name if next_concept is not None else exp.title
            return f"{with_josa(matched_prereq.name, '을', '를')} 끝냈으니 다음은 {next_name}"
        return "다음 단계로 도전해 보기 좋은 실험이에요"

    if best_signal == "follow":
        # best_val > 0이므로 follow_signal > 0이며, 따라서 follow_count >= 1이 항상 보장된다.
        assert scored.follow_count > 0
        return f"팔로우한 연구원 {scored.follow_count}명이 한 실험이에요"

    return "다음 단계로 도전해 보기 좋은 실험이에요"
