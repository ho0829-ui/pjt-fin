# 작업 지시서 — S30 연구원 프로필·팔로우

- 담당: B 최기영 · 화면 ID: **S30** (`/researchers/:nickname`) · 기능 ID: F-CONF · 요구사항: **F1303**
- 브랜치: `feat/S30-researcher-profile`
  - **선행 조건**: F-SHELL과 F-CONF 백엔드(`/researchers/*`)가 `main`에 머지된 뒤 분기한다. 라운지 글 목록(`GET /posts?author=`, A)은 없어도 된다(그 영역만 "준비 중").
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` S30 행, `docs/planning/work-orders/F-CONF-api.md` §4(프로필 응답)

## 1. 목표
연구원의 진행도 요약, 작성 글, 채택 제출물을 보고 팔로우/언팔로우한다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/S30-researcher/` | 화면 |
| `frontend/src/api/conference.ts` | 프로필·팔로우 함수 추가만 |
| `frontend/src/router/routes.ts` | **S30 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: 다른 뷰, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면
- `GET /researchers/{nickname}` — 404 → "없는 연구원" + 라운지로. 닉네임은 URL 인코딩해서 요청.
- 머리: 닉네임, 가입일, 팔로워·팔로잉 수, 진행 요약(완료 n / 전체 m 막대).
- 팔로우 버튼: `is_me`면 숨기고 "내 연구실로"(→ `/my-lab`). 비로그인 → 로그인 안내. 로그인 → 낙관적 토글(`POST`/`DELETE .../follow`), 실패 시 되돌림, 진행 중 중복 무시, 팔로워 수 함께 갱신.
- 채택 제출물(최대 6, → S28), 없으면 "아직 채택된 실험이 없어요".
- 작성 글: `GET /posts?author={nickname}` 최근 5(→ S26). 404·501이면 "준비 중".

## 4. 테스트
1. 404·에러. 2. `is_me`·비로그인·로그인 버튼 분기. 3. 팔로우 낙관적 토글·실패 되돌림·수 갱신·중복 무시. 4. 제출물·글 목록·빈 상태·라운지 미구현 처리. 5. 한글·특수 닉네임 URL 인코딩.

## 5. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 실패한 검사는 그대로 보고한다. 커밋: `feat(S30): 연구원 프로필·팔로우`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8).
