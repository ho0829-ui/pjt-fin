from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable

SIMILARITY_TOP_K = 20
SIMILARITY_MIN_COMMON_USERS = 2


def compute_similarities(
    pairs: Iterable[tuple[int, int]],
    *,
    top_k: int = SIMILARITY_TOP_K,
    min_common_users: int = SIMILARITY_MIN_COMMON_USERS,
) -> dict[int, list[tuple[int, float]]]:
    """사용자×실험 이진 행렬로 실험 간 코사인 유사도 상위 top_k를 계산한다."""
    if top_k <= 0:
        return {}

    users_by_exp: dict[int, set[int]] = defaultdict(set)
    for user_id, exp_id in pairs:
        users_by_exp[exp_id].add(user_id)

    exp_ids = sorted(users_by_exp.keys())
    raw: dict[int, list[tuple[int, float]]] = defaultdict(list)

    for idx_a, exp_a in enumerate(exp_ids):
        users_a = users_by_exp[exp_a]
        len_a = len(users_a)
        if len_a < min_common_users:
            continue
        for exp_b in exp_ids[idx_a + 1 :]:
            users_b = users_by_exp[exp_b]
            len_b = len(users_b)
            if len_b < min_common_users:
                continue
            common = len(users_a & users_b)
            if common < min_common_users:
                continue
            score = min(1.0, max(0.0, common / math.sqrt(len_a * len_b)))
            rounded = round(score, 6)
            raw[exp_a].append((exp_b, rounded))
            raw[exp_b].append((exp_a, rounded))

    result: dict[int, list[tuple[int, float]]] = {}
    for source_id, neighbors in raw.items():
        neighbors.sort(key=lambda item: (-item[1], item[0]))
        result[source_id] = neighbors[:top_k]

    return result
