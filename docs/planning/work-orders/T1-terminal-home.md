# 작업 지시서 — T1 단말기 홈

- 담당: B 최기영 · 화면 ID: **T1** (`/campus/terminal/home`) · 기능 ID: F-TERM, F-REC · 요구사항: **F1301**(오늘의 추천), F1312(지도교수), F1314(단말기)
- 브랜치: `feat/T1-terminal-home`
  - **선행 조건**: S14(`feat/S14-experiment-result` — 추천 위젯 `RecommendationList`)와 F-REC 백엔드가 `main`에 머지된 뒤 최신 `main`에서 분기한다. 지도교수 API(A, F-ADV)는 없어도 된다(§3 해당 카드가 에러 상태로 처리).
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` T1 행, `docs/spec/04-api.md` "지도교수"(`/advisor/reviews/today`, `/advisor/assignments`)·`/golden-bell/events`·`/recommendations`, `docs/design/mockups/key/CampusMap.dc.html`(단말기 T1 부분)

## 1. 목표
단말기를 열면 오늘 할 일이 한눈에: **오늘의 추천(F1301)**, 오늘의 복습, 지도교수 과제, 골든벨.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/T1-terminal-home/` | 화면과 카드 컴포넌트 |
| `frontend/src/api/advisor.ts` | 목록·복습 조회 함수 추가만 (S13 함수 수정 금지) |
| `frontend/src/router/routes.ts` | **T1 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: `RecommendationList`(S14 — 사용만), `TerminalFrame`(F-SHELL), A 소유 T2·T3 뷰, `backend/`, `docs/`.

## 3. 카드 (위에서 아래, 단말기 폭에 맞춘 한 열)
| 카드 | 데이터 | 내용 |
|---|---|---|
| 인사 | 인증 스토어 | "{닉네임} 연구원, 좋은 하루예요" / 비로그인 "둘러보는 중이에요" + 로그인 버튼 |
| 오늘의 추천 | `RecommendationList context="home" :limit="3"` | 비로그인도 표시(콜드 스타트). 로그인했는데 추천 이유가 모두 입문·인기 문구이면 아래에 "관심사 설정하기"(→ T7) 링크 |
| 오늘의 복습 | `GET /advisor/reviews/today` (로그인) | `total`개 + 개념 이름 최대 3개, 개념별 관련 실험 버튼(→ S13). 0개면 "오늘 복습할 개념이 없어요" |
| 지도교수 과제 | `GET /advisor/assignments?status=assigned&limit=3` (로그인) | 과제 제목·실험 → S13(`?assignment={id}`), "과제함 전체 보기"(→ T3) |
| 골든벨 | `GET /golden-bell/events` (공개) | 진행 중이면 "입장하기"(→ `/golden-bell/:id`), 24시간 이내 예정이면 시각, 없으면 카드 숨김 |
| 바로가기 | — | 노선도(T4)·내 연구실(T5)·설정(T6)·조교(T2) |
- 로그인 필요한 카드(복습·과제)는 비로그인에서 숨긴다. 이메일 미인증이면 복습·과제 카드 자리에 F-SHELL `AiAccessNotice`(`EMAIL_NOT_VERIFIED`).
- 각 카드는 따로 로딩·에러(재시도)를 처리한다. 지도교수 API가 아직 없으면(404·501) 그 카드만 "준비 중".

## 4. 접근성·스타일
- 카드 제목은 `h2`, 단말기 안 터치 44px 이상, `.vue`에 HEX·`rgb()` 금지, 단말기 토큰(`--color-device`, `--color-card`).

## 5. 테스트
1. 비로그인: 인사·추천·골든벨만, 복습·과제 미호출.
2. 로그인·인증: 카드 4개 호출과 표시, 미인증 → AiAccessNotice.
3. 추천 위젯 props(`context=home`, `limit=3`), 콜드 스타트 문구만 오면 T7 링크.
4. 복습 0개·과제 0개 빈 상태 문구, 과제 링크 `?assignment=`.
5. 골든벨 live/24시간 이내/없음.
6. 한 카드 에러가 다른 카드에 영향 없음, 404 → 준비 중.

## 6. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 가능하면 지도 위 단말기(데스크톱)·전체 화면(모바일) 스크린샷 첨부. 실패한 검사는 그대로 보고한다.
- 커밋: `feat(T1): 단말기 홈 — 오늘의 추천·복습·과제·골든벨`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): D 후보(T7 링크 조건, 카드 순서·개수), 변경 요청((A) 지도교수 응답 필드 이름 확인).
