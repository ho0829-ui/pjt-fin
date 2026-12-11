# 작업 지시서 — T5 단말기 내 연구실 요약

- 담당: B 최기영 · 화면 ID: **T5** (`/campus/terminal/my-lab`) · 기능 ID: F-TERM, F-MYLAB · 요구사항: F1315
- 브랜치: `feat/T5-my-lab-summary`
  - **선행 조건**: F-MYLAB 백엔드(`/me/lab`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. S20이 먼저 머지됐으면 S20의 `api/myLab.ts`를 재사용한다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` T5 행, `docs/planning/work-orders/F-MYLAB-api.md` §3

## 1. 목표
단말기 안에서 진행도와 최근 실험을 짧게 보여 주고 S20(내 연구실 전체)으로 보낸다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/T5-my-lab-summary/` | 화면 |
| `frontend/src/api/myLab.ts` | 없으면 `getMyLab()`만 새로 만듦(있으면 사용만) |
| `frontend/src/router/routes.ts` | **T5 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: S20 뷰 파일, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면 (`GET /me/lab`)
- 비로그인: 로그인 안내(`/login?next=/campus/terminal/my-lab`).
- 전체 진척도(숫자 + 막대), 연구동 4개 작은 막대(연구동 색 토큰), 최근 실험 3개(→ S13 이어하기), 오늘의 복습 수(→ T1), "내 연구실 전체 보기"(→ `/my-lab`).
- 진행 기록이 없으면 빈 상태 "첫 실험을 시작해 보세요" + 지도(`/campus`) 버튼.
- 로딩·에러(재시도).

## 4. 테스트
1. 비로그인 안내·미호출. 2. 값 표시·최근 3개 제한. 3. 빈 상태. 4. 에러 재시도. 5. 링크 경로.

## 5. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 실패한 검사는 그대로 보고한다. 커밋: `feat(T5): 단말기 내 연구실 요약`. `git add -A` 금지, AI 도구 서명 금지. `.vue`에 HEX·`rgb()` 금지.
- 완료 보고(AGENTS.md §8).
