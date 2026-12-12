# 작업 지시서 — A2 학회 검수 (관리자)

- 담당: B 최기영 · 화면 ID: **A2** (`/admin/conference`) · 기능 ID: F-CONF, F-ADMIN · 요구사항: F1318 · 🖥 데스크톱
- 브랜치: `feat/A2-admin-conference`
  - **선행 조건**: F-CONF 백엔드(`/admin/submissions*`)와 S28(설정 실행 패턴)이 `main`에 머지된 뒤 분기한다.
- push: 이 브랜치에 일반 push만 허용. PR 생성·병합은 조정자가 한다.
- 먼저 읽기: 루트 `AGENTS.md`, `docs/spec/05-screens.md` A2 행, `docs/planning/work-orders/F-CONF-api.md` §4·§5

## 1. 목표
관리자가 검토 중인 제출물을 열어 설정을 실행해 보고 채택/반려한다.

## 2. [범위]
| 경로 | 내용 |
|---|---|
| `frontend/src/views/A2-admin-conference/` | 화면 |
| `frontend/src/api/conference.ts` | 관리자 함수 추가만 |
| `frontend/src/router/routes.ts` | **A2 항목의 `component`만** 교체 (관리자 라우트 가드가 F-SHELL·A에 없으면 화면 안에서 처리) |
| 테스트 `*.test.ts` | |
- 범위 밖: A 소유 관리자 화면(A1·A3·A4)·공용 관리자 레이아웃, F-SHELL 공용 파일, `backend/`, `docs/`.

## 3. 화면
- 권한: 비로그인 → 로그인 안내, `me.role ≠ admin` → "권한이 없어요"(API 403도 같은 화면). 실제 권한 판정은 서버.
- 왼쪽 목록: 상태 탭(검토 중·채택·반려, `?status=`), 커서 더 보기, 항목(제목·타입·작성자·제출일). 검토 중은 오래된 순.
- 오른쪽 상세: 제목·초록(`MarkdownView`)·작성자·`config` JSON·**실행**(`SimulatorHost`, 기록 없음).
- 검토 중일 때: "채택" / "반려"(반려 사유 입력 필수, 1자 이상) → `PATCH /admin/submissions/{id}`. 성공 → 목록에서 제거·다음 항목 선택·토스트. 409 → "이미 처리된 제출물이에요" + 목록 새로고침. 400 → 사유 메시지.
- 채택 결과에 `post_id`가 있으면 "토론 글 보기" 링크.
- 처리 중 버튼 비활성.

## 4. 테스트
1. 비로그인·일반 사용자·403 처리. 2. 탭·커서. 3. 채택·반려 요청 본문, 반려 사유 필수, 409 새로고침, 다음 항목 선택. 4. 실행 영역 전달값. 5. 중복 클릭 1회.

## 5. 검증 · 커밋 · 완료 보고
```bash
cd frontend && pnpm install && pnpm lint && pnpm typecheck && pnpm format:check && pnpm test && pnpm build
```
- 실제 확인은 **테스트용 관리자 계정**으로만(역할 변경은 `User.objects.set_role` — 메인 DB 초기화·삭제 금지). 실패한 검사는 그대로 보고한다.
- 커밋: `feat(A2): 학회 검수 — 목록·설정 실행·채택·반려`. `git add -A` 금지, AI 도구 서명 금지.
- 완료 보고(AGENTS.md §8): 변경 요청((A) 관리자 화면 공용 레이아웃·라우트 가드 위치).
