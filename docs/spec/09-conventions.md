# 09. 코드·협업 규칙

## Python (services/*, packages/common)
- 3.12, FastAPI, SQLAlchemy 2.0 async, Pydantic v2, uv, ruff(lint+format), pytest
- 계층: `router → service → repository`. 라우터에는 검증·호출만, 로직은 service
- 파일은 도메인 단위 (`docs/ownership.md`의 도메인 표). 관리자 엔드포인트도 해당 도메인 파일에 둔다
- 설정: `pydantic-settings`로 환경 변수 로드. 기본값에 비밀값 금지
- 에러: `packages/common`의 공통 예외 → 공통 에러 응답으로 변환
- 로그: JSON, `trace_id` 필수. 비밀값·토큰·비밀번호 로그 금지
- 마이그레이션: `packages/common/migrations`에서만 (최재호)

## 시간 (D34)
- 저장·API: UTC (`timestamptz`, ISO 8601)
- 날짜 경계("오늘", 일일 한도, 작업 일지 파일명): **서비스 날짜 = KST**. 백엔드는 `packages/common`의 `service_date()`만 쓴다
- 화면 표시: KST

## 프론트 (apps/web)
- TypeScript strict, React, Vite, R3F + drei, TanStack Query(서버 상태), Zustand(UI 상태), Tailwind
- API 타입은 `docs/openapi`에서 생성 (`pnpm gen:api`). 손으로 타입 작성 금지
- 개발 중엔 Prism 목업 서버(`API_MODE=mock`) → 실제 API로 교체(`API_MODE=real`)
- 폴더: `src/screens/<화면ID>-<이름>/`, 공용 컴포넌트 `src/components/`, 3D `src/three/`
- 화면 라우트는 `src/routes.tsx`(B)에 모든 화면 ID를 미리 등록해 둔다 → 이후 각자 자기 화면 폴더만 채운다

## API 계약 우선
1. API를 추가·변경하려면 `docs/openapi` 변경 PR을 먼저 (최재호 승인)
2. 머지 후 백엔드 구현 + 프론트 타입 재생성
3. 응답 형식·에러 코드는 `04-api.md` 공통 규칙

## Git
| 항목 | 규칙 |
|---|---|
| 브랜치 | `feat/S13-experiment-panel`, `fix/G3-timer-drift`, `infra/terraform-ecs`, `docs/...` |
| 커밋 | Conventional Commits |
| PR | 작게. 템플릿: 무엇을 / 왜 / 관련 화면·API ID / 테스트 방법 / 스크린샷 |
| 머지 | main ruleset: PR 필수, 승인 1명, CI 필수, force push·삭제 금지, Squash. 우회 권한 = 저장소 관리자(최재호) |
| 리뷰 | AI 1차 리뷰(Claude 또는 Antigravity) → **최재호 최종 승인** (D22). 최기영 PR은 최재호가 승인 후 머지, 최재호 본인 PR은 AI 리뷰 + CI 통과 후 본인이 머지. 변경 파일 목록을 `docs/ownership.md`와 대조하고 테스트 삭제·skip 여부를 먼저 확인 |
| 동기화 | 매일 저녁 머지, 아침에 각 worktree rebase |
| 작업 일지 | 각자 `docs/worklog/<이름>/YYYY-MM-DD.md` (D24). 에이전트 세션은 끝날 때 요약을 추가 |

## 완료 기준 (DoD)
1. 명세(화면 ID, API)대로 동작
2. 로딩 / 비어 있음 / 에러 (+AI 예산 초과) 처리
3. 테스트 1개 이상
4. 린트·타입 체크·CI 통과
5. 명세와 달라졌다면 변경 요청 남김

## 에이전트 작업 지시 템플릿
```
[작업] S13 실험 화면 — ③ 조작 단계 (CPU 스케줄링)
[명세] docs/spec/05-screens.md#S13, docs/spec/07-design-guide.md#3, openapi: GET /experiments/{slug}
[범위] apps/web/src/screens/S13-experiment/ 만 수정 (docs/ownership.md의 내 담당 경로 안에서)
[완료 기준] FCFS/SJF/SRTF/RR 전환, 퀀텀 조절, 실행/한 단계/초기화, 간트 차트, 로딩·에러 상태, 테스트 1개
[금지] 공용 컴포넌트·API 타입 직접 수정
[기록] 끝나면 docs/worklog/giyoung/오늘날짜.md에 요약 추가
먼저 계획을 보여주고, 확인 후 구현해.
```
