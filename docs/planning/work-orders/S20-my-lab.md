# 작업 지시서 — S20 내 연구실

- 담당: B 최기영 · 화면 ID: **S20** (`/my-lab`) · 기능 ID: F-MYLAB · 요구사항: F1315
- 브랜치: `feat/S20-my-lab`
  - **선행 조건**: F-MYLAB 백엔드(`feat/F-MYLAB-api`)와 F-CONF 백엔드(`feat/F-CONF-api` — `/me/submissions`·`/me/following`·`/me/followers`)가 `main`에 머지된 뒤 최신 `main`에서 분기한다. F-CONF만 늦으면 §3의 해당 탭을 "준비 중"으로 두고 시작해도 된다(완료 보고에 적기).
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` S20 행, `docs/spec/04-api.md` "내 정보·내 연구실"·`GET /posts?author=me`, `docs/planning/work-orders/F-MYLAB-api.md` §3(응답 형식)

## 1. 목표
내 진행도, 풀이 기록, 내 게시글·학회 제출물, 팔로우 목록을 한곳에서 본다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S20-my-lab/` | 화면과 탭 컴포넌트 |
| `frontend/src/api/myLab.ts` | `/me/lab`, `/me/attempts`(S13·S14 함수 재사용 가능), `/me/submissions`, `/me/following`, `/me/followers`, `/posts?author=me` 호출 |
| `frontend/src/router/routes.ts` | **S20 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: 다른 뷰 파일, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면
- 비로그인: 로그인 안내 + 로그인 버튼(`/login?next=/my-lab`). API 호출 없음.
- **요약 패널**(`/me/lab`): 전체 진척도 원형 그래프(숫자 함께), 연구동별 막대(연구동 색 토큰), 오늘의 복습 수 → T1, 게시글·팔로잉·팔로워 수.
- **탭**(URL 쿼리 `?tab=`로 유지, 기본 `progress`):
  | 탭 | 데이터 | 내용 |
  |---|---|---|
  | 진행도 | `/me/lab` | 최근 실험 5(→ S13 이어하기), 약점 개념 5(→ T4 노선도에서 그 개념 강조: `/campus/terminal/metro?focus={slug}`) |
  | 풀이 기록 | `/me/attempts` 커서 | 시간·실험·문제·맞음/틀림·힌트 단계, "맞음/틀림" 필터, 더 보기(커서) |
  | 내 게시글 | `/posts?author=me` 커서 | 제목·카테고리·댓글 수 → S26. 라운지 API가 없으면(404) 탭 안에 "준비 중" |
  | 학회 제출물 | `/me/submissions` 커서 | 제목·상태 배지(검토 중/채택/반려)·반려 사유(`review_note`) → S28, 반려·검토 중은 "수정"(→ S29 수정 모드) |
  | 팔로우 | `/me/following`·`/me/followers` 커서 | 닉네임 → S30 |
- 각 탭은 로딩·비어 있음(다음 행동 버튼: "실험 하러 가기"·"글 쓰기"·"학회 제출"·"연구원 찾기"는 라운지로)·에러(재시도)를 따로 처리 — 한 탭 실패가 다른 탭을 막지 않는다.

## 4. 접근성·스타일
- 탭은 `role="tablist"`·화살표 키 이동, 그래프는 숫자 글자를 함께, `.vue`에 HEX·`rgb()` 금지, 반투명 패널.

## 5. 테스트
1. 비로그인 안내·API 미호출.
2. 요약 값 표시, 연구동 막대 수·순서.
3. 탭 전환이 URL 쿼리와 동기화, 새로고침 복원.
4. 풀이 기록 커서 더 보기·필터 쿼리.
5. 라운지 404 → 그 탭만 "준비 중".
6. 제출물 상태별 배지·수정 버튼 노출 규칙.
7. 탭별 빈 상태·에러 재시도 독립.

## 6. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 백엔드와 함께 띄워 스크린샷(데스크톱·모바일)을 첨부한다. 실패한 검사는 그대로 보고한다. 메인 DB 초기화·삭제 금지.
- 커밋: `feat(S20): 내 연구실 — 요약·진행도·풀이 기록·게시글·제출물·팔로우`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(탭 구성·URL 쿼리, 약점 개념 → 노선도 강조 링크), 변경 요청((A) `/posts?author=me` 응답 형식 확인).
