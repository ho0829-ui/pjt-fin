# 작업 지시서 — F-REC: 팔로우 신호 연결 (추천 v2 마무리)

- 담당: B 최기영 · 기능 ID: **F-REC** · 요구사항: **F1301**(4신호 중 팔로우 0.15)
- 브랜치: `feat/F-REC-follow-signal`
  - **선행 조건**: F-REC 백엔드(`feat/F-REC-api`)와 F-CONF 백엔드(`feat/F-CONF-api` — `Follow`·`SubmissionLike`)가 `main`에 머지된 뒤 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `backend/CLAUDE.md`, `docs/spec/01-scope.md` 실험 추천(팔로우 활동 신호), `docs/planning/work-orders/F-REC-api.md` §5

## 1. 목표
지금 0으로 고정된 `follow` 신호를 실제로 계산한다: "내가 팔로우한 연구원이 최근 완료·좋아요한 실험".

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `backend/apps/recommendations/engine/` | `follow` 신호·이유 문구 |
| `backend/apps/recommendations/tests/` | 테스트 |
- 범위 밖: 🔒 마이그레이션(모델 변경 없음 — 생기면 멈춤), `backend/config/`, `apps/common/`, `conference`·`quizzes`(읽기만), `docs/`.

## 3. 규칙
- 팔로잉 집합 F = 내가 팔로우한 활성 사용자.
- 실험 E의 팔로우 활동 수 = 최근 30일 안에 F 중 **E를 completed한 사람 수**(`ExperimentProgress.status=completed`, `last_visited_at` 기준) + **E 타입의 채택 제출물에 좋아요한 사람 수**는 넣지 않는다(제출물은 실험이 아님 — 명세의 "좋아요한 실험"은 v2 범위에서 completed만으로 해석, **D 후보**).
- 신호 `follow = min(1, 활동 수 / 3)`(3명 이상이면 1).
- 이유 문구: "팔로우한 연구원 {n}명이 한 실험이에요"(가중 기여가 가장 클 때).
- 팔로우가 0명이면 0(기존 동작과 같음). 콜드 스타트 규칙은 그대로.
- 쿼리 수: 팔로잉·활동을 1~2개 쿼리로 묶어 기존 상한에 +2 이내.

## 4. 테스트
1. 팔로우 0명 → 0, 기존 테스트 전부 통과.
2. 1·3·5명 → 1/3·1·1, 30일 경계, 비활성 팔로잉 제외.
3. 이유 문구 n 값, 다른 신호가 더 크면 그 문구.
4. 쿼리 수 상한.

## 5. 검증 · 커밋 · 완료 보고
```bash
cd backend
uv run ruff check . && uv run ruff format --check .
uv run python manage.py makemigrations --check --dry-run
uv run python manage.py spectacular --file /dev/null --validate --fail-on-warn
uv run pytest apps/recommendations && uv run pytest
```
- 메인 DB 초기화·삭제 금지. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(F-REC): 팔로우 활동 신호·이유 문구`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(좋아요 미포함 해석, 3명 포화, 30일), 변경 요청((A) "좋아요한 실험" 해석 확인).
