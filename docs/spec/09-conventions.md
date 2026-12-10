# 09. 코드·협업 규칙

## Python (services/*, packages/common)
- 3.12, FastAPI, SQLAlchemy 2.0 async, Pydantic v2, uv, ruff(lint+format), pytest
- 계층: `router → service → repository`. 라우터에는 검증·호출만, 로직은 service
- 설정: `pydantic-settings`로 환경 변수 로드. 기본값에 비밀값 금지
- 에러: `packages/common`의 공통 예외 → 공통 에러 응답으로 변환
- 로그: JSON, `trace_id` 필수. 비밀값·토큰·비밀번호 로그 금지
- 마이그레이션: `packages/common/migrations`에서만 (공용 담당자)

## 프론트 (apps/web)
- TypeScript strict, React, Vite, R3F + drei, TanStack Query(서버 상태), Zustand(UI 상태), Tailwind
- API 타입은 `docs/openapi`에서 생성 (`pnpm gen:api`). 손으로 타입 작성 금지
- 개발 중엔 목업 서버(Prism/MSW) → 실제 API로 교체
- 폴더: `src/screens/<화면ID>-<이름>/`, 공용 컴포넌트 `src/components/`, 3D `src/three/`

## API 계약 우선
1. API를 추가·변경하려면 `docs/openapi` 변경 PR을 먼저 (공용 담당자 승인)
2. 머지 후 백엔드 구현 + 프론트 타입 재생성
3. 응답 형식·에러 코드는 `04-api.md` 공통 규칙

## Git
| 항목 | 규칙 |
|---|---|
| 브랜치 | `feat/S13-experiment-panel`, `fix/G3-timer-drift`, `infra/terraform-ecs` |
| 커밋 | Conventional Commits |
| PR | 작게. 템플릿: 무엇을 / 왜 / 관련 화면·API ID / 테스트 방법 / 스크린샷 |
| 머지 | main 보호, Squash, CI 필수 |
| 리뷰 | Antigravity 1차 → 사람 최종 승인. 변경 파일 목록·테스트 삭제 여부 먼저 확인 |
| 동기화 | 매일 저녁 머지, 아침에 각 worktree rebase |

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
[범위] apps/web/src/screens/S13-experiment/ 만 수정
[완료 기준] FCFS/SJF/RR 전환, 퀀텀 조절, 실행/한 단계/초기화, 간트 차트, 로딩·에러 상태, 테스트 1개
[금지] 공용 컴포넌트·API 타입 직접 수정
먼저 계획을 보여주고, 확인 후 구현해.
```
