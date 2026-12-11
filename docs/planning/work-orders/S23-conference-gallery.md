# 작업 지시서 — S23 학회장 갤러리

- 담당: B 최기영 · 화면 ID: **S23** (`/conference`) · 기능 ID: F-CONF · 요구사항: **F1303**
- 브랜치: `feat/S23-conference-gallery`
  - **선행 조건**: F-SHELL과 F-CONF 백엔드(`GET /submissions`, 좋아요)가 `main`에 머지된 뒤 분기한다. 머지 전이면 멈춘다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` S23 행, `docs/planning/work-orders/F-CONF-api.md` §4, `docs/spec/07-design-guide.md`(학회장 색 `--color-building-conference`)

## 1. 목표
채택된 실험 설정을 갤러리로 보여 주고 좋아요 순/최신 순으로 정렬한다. 제출 버튼으로 S29에 간다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S23-conference/` | 화면, 제출물 카드 |
| `frontend/src/api/conference.ts` | 갤러리·좋아요 함수 (없으면 새로 만듦) |
| `frontend/src/router/routes.ts` | **S23 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: 다른 뷰, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면
- 상단: "학회장" 제목, 정렬 토글(최신 순 / 좋아요 순), 실험 타입 필터 칩(전체·CPU 스케줄링·URL 여행·인덱스·해시 테이블), "실험 설정 제출하기"(→ `/conference/submit`, 비로그인이면 로그인 안내).
- 카드 그리드(데스크톱 3·태블릿 2·모바일 1열): 제목, 타입 배지(해당 연구동 색 토큰), 초록 앞부분, 작성자(→ `/researchers/:nickname`), 좋아요 버튼(수 + 상태), 카드 클릭 → `/conference/:id`.
- 좋아요: 로그인 시 낙관적 갱신(실패하면 되돌리고 토스트), 비로그인은 로그인 안내. 중복 클릭은 요청 진행 중 무시.
- 무한 스크롤 대신 "더 보기"(커서). 정렬·필터는 URL 쿼리(`?sort=&type=`)로 유지.
- 빈 상태: "아직 채택된 실험이 없어요" + 제출 버튼. 로딩 스켈레톤, 에러 재시도.

## 4. 테스트
1. 정렬·필터 → 요청 쿼리와 URL 동기화, 새로고침 복원.
2. 더 보기 커서.
3. 좋아요 낙관적 갱신·실패 되돌림·비로그인 안내·진행 중 중복 무시.
4. 빈 상태·에러 재시도.
5. 카드·작성자 링크 경로.

## 5. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 실패한 검사는 그대로 보고한다. 커밋: `feat(S23): 학회장 갤러리 — 정렬·필터·좋아요`. `git add -A` 금지, AI 도구 서명 금지, `.vue`에 HEX·`rgb()` 금지.
- 완료 보고(AGENTS.md §8): D 후보(필터 칩, 더 보기 방식).
