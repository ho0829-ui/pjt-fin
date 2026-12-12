# 작업 지시서 — T6 단말기 설정

- 담당: B 최기영 · 화면 ID: **T6** (`/campus/terminal/settings`) · 기능 ID: F-TERM · 요구사항: F1306(계정)
- 브랜치: `feat/T6-settings`
  - **선행 조건**: F-SHELL이 `main`에 머지된 뒤 분기한다. 계정 API(`/me`, `/auth/logout`)는 A의 F-AUTH로 이미 `main`에 있다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` T6 행, `docs/spec/04-api.md` "인증"(`/auth/logout` — Origin 검사·쿠키)·"내 정보"(`GET·PATCH·DELETE /me` 닉네임 규칙·소프트 삭제)

## 1. 목표
닉네임 수정, 관심사 수정(→ T7), 로그아웃, 탈퇴.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/T6-settings/` | 화면, 탈퇴 확인 대화상자 |
| `frontend/src/api/me.ts` | `getMe`·`patchMe`·`deleteMe`·`logout` (없으면 새로 만듦, F-SHELL `auth` 스토어 함수가 있으면 그것을 사용) |
| `frontend/src/router/routes.ts` | **T6 항목의 `component`만** 교체 |
| 테스트 `*.test.ts` | |
- 범위 밖: `stores/auth.ts`·`api/client.ts`(F-SHELL — 필요한 동작이 없으면 변경 요청), A 소유 로그인 화면, `backend/`, `docs/`.

## 3. 동작
- 비로그인: 로그인 안내.
- **내 정보**: 이메일(읽기 전용, 소셜이면 "Google 계정"), 이메일 인증 여부(미인증이면 F-SHELL `AiAccessNotice`의 재발송 안내 슬롯 — 재발송 API 호출은 A 화면 규칙을 따름).
- **닉네임**: 현재 값 + 수정 입력. 클라이언트 검사는 명세와 같게(NFKC 정규화·앞뒤 공백 제거 후 2~12자, 한글·영문·숫자·`_`) — 최종 판정은 서버. `PATCH /me {nickname}` → 200이면 스토어 `me` 갱신 + "바꿨어요". 409 `NICKNAME_TAKEN` → "이미 쓰는 닉네임이에요", 400 → DRF `details` 메시지 표시.
- **관심사 수정**: `/campus/terminal/onboarding?next=/campus/terminal/settings`(T7).
- **로그아웃**: `POST /auth/logout`(쿠키 — `withCredentials`) → 성공·실패와 관계없이 스토어 비우고 `/`로. 503이면 "잠시 후 다시" 안내하고 스토어는 유지(명세: 쿠키 유지·재시도 가능).
- **탈퇴**: 위험 영역 패널 → 확인 대화상자(삭제되는 것: 이메일 연결·로그인 세션, **닉네임은 예약되어 다시 쓸 수 없음**, 학습 기록 처리 안내는 명세 문구 그대로) + 닉네임을 직접 입력해야 버튼 활성 → `DELETE /me` 204 → 스토어 비우고 `/`로 + "탈퇴했어요".
- 저장 중 버튼 비활성(중복 제출 방지).

## 4. 접근성·스타일
- 대화상자는 포커스 가두기·Esc 닫기·`role="alertdialog"`, 위험 버튼은 글자로 "탈퇴하기" 명확히, `.vue`에 HEX·`rgb()` 금지.

## 5. 테스트
1. 비로그인 안내.
2. 닉네임: 클라이언트 검사(1자·13자·공백만·허용 외 문자), 200 갱신, 409·400 메시지, 중복 제출 1회.
3. 로그아웃 성공·401·503 분기.
4. 탈퇴: 닉네임 입력 전 비활성, 204 후 이동, 실패 시 대화상자 유지 + 에러.
5. 관심사 링크 경로.

## 6. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 실제 계정 탈퇴는 **테스트용으로 새로 만든 로컬 계정에서만** 확인한다(메인 DB 초기화·삭제 금지). 실패한 검사는 그대로 보고한다.
- 커밋: `feat(T6): 단말기 설정 — 닉네임·관심사·로그아웃·탈퇴`. `git add -A` 금지, AI 도구 서명 금지, 테스트에 비밀번호처럼 보이는 문자열 금지.
- 완료 보고(AGENTS.md §8): D 후보(탈퇴 확인 방식), 변경 요청((A) 탈퇴 후 학습 기록 처리 문구 확정).
