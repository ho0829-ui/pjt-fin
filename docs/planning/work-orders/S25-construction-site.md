# 작업 지시서 — S25 공사 부지

- 담당: B 최기영 · 화면 ID: **S25** (`/campus/sites/:slug`) · 기능 ID: F-MAP · 요구사항: F1319(확장 슬롯)
- 브랜치: `feat/S25-construction-site`
  - **선행 조건**: S10(`feat/S10-campus-map` — `GET /campus/map`)이 `main`에 머지된 뒤 최신 `main`에서 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` S25 행, `docs/spec/01-scope.md`(공사 부지·확장 슬롯·모의 면접장·컴퓨터구조), `docs/spec/07-design-guide.md` §1(공사·예정 부지 색·점선)

## 1. 목표
지도의 공사·예정 부지 핀을 누르면 "앞으로 생길 건물"을 소개한다: 모의 면접장(공사 중), 컴퓨터구조 연구동(예정).

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S25-construction-site/` | 화면, 소개 문구 상수 |
| `frontend/src/router/routes.ts` | **S25 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: S10 파일(`api/campus.ts`는 기존 함수 사용만), F-SHELL 공용 파일, `backend/`, `docs/`, `content/`.

## 3. 동작
- `GET /campus/map`에서 `slug`가 같은 건물을 찾는다(API가 캐시되므로 별도 상세 API 불필요).
  - 없음 → "없는 부지" 안내 + 지도로. `status=open` → 연구동이면 `/campus/enter/:slug`, 시설이면 `/campus`로 `replace`.
- 화면: 점선 테두리 패널(건물 색 토큰, 저채도), 이름, 상태 배지("공사 중" / "확장 예정"), 소개 문단, "준비되면 이런 걸 할 수 있어요" 항목 3개, "캠퍼스 지도로" 버튼.
- 소개 문구는 `01-scope.md`의 범위 설명을 바탕으로 상수(`siteIntro.ts`)에 `slug`별로 둔다(`interview-hall`, `arch`). 표에 없는 slug면 일반 문구("준비 중인 부지예요").
- 문구에 일정(날짜)을 약속하지 않는다.

## 4. 테스트
1. 공사 중·예정 표시, 소개 문구, 지도 버튼.
2. 없는 slug, `open` 연구동·시설 → 각 이동.
3. 표에 없는 공사 부지 → 일반 문구.
4. 로딩·에러(재시도).
5. 상수 slug가 `content/_buildings.yaml`의 `status`가 `construction`·`planned`인 slug와 같은지(파일을 정규식으로 검사).

## 5. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 스크린샷 2장(모의 면접장·컴퓨터구조). 실패한 검사는 그대로 보고한다.
- 커밋: `feat(S25): 공사 부지 소개 화면`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(소개 문구 위치·내용), 변경 요청((A) 문구 검토).
