# Orca 첫 세션용 프롬프트

새 세션은 이전 대화를 모른다. 아래 프롬프트로 시작한다.

## 1. 공용 뼈대 세션 (A, worktree: `wt-base`, Claude)
```
이 저장소는 README.md의 문서 지도에 있는 명세로 정의된 프로젝트야.
README.md → CLAUDE.md → docs/handoff-checklist.md → docs/spec/02-architecture.md → 03-database.md → 04-api.md 순서로 읽어.

오늘 작업은 F-BASE(공용 뼈대)야:
1. 02-architecture.md의 모노레포 구조 생성
2. packages/common: 설정(pydantic-settings), DB 세션, 03-database.md의 SQLAlchemy 모델, Alembic 초기 마이그레이션, 공통 에러 형식, 인증 의존성 골격
3. docker-compose.yml (postgres+pgvector, redis, 각 서비스), PORT_OFFSET 반영
4. docs/openapi/core.yaml, ai.yaml 초안 (04-api.md 기준)
5. CI(lint → test → build), pre-commit(ruff, gitleaks)

읽은 뒤 바로 구현하지 말고, 작업 계획과 명세에서 모호한 점을 먼저 정리해서 보여줘.
```

## 2. 프론트 뼈대 세션 (B, worktree: `wt-web`, Claude)
```
README.md → CLAUDE.md → apps/web/CLAUDE.md → docs/spec/05-screens.md → 07-design-guide.md 순서로 읽어.
디자인 시안 링크는 07-design-guide.md에 있어.

오늘 작업:
1. apps/web 초기화 (Vite + React + TS + R3F + TanStack Query + Zustand + Tailwind), 디자인 가이드 색·글꼴을 Tailwind 테마로
2. docs/openapi 기반 타입 생성 스크립트(pnpm gen:api) + 목업 서버
3. S10 캠퍼스 지도 셸: 임시 배경 이미지 + 핀 오버레이 + 연구원 단말기 프레임(T1 홈)

먼저 계획을 보여주고 확인받은 뒤 구현해.
```

## 3. 콘텐츠 세션 (A, worktree: `wt-content`, Antigravity)
```
README.md → AGENTS.md → CLAUDE.md → content/CLAUDE.md → content/_template.md → docs/spec/01-scope.md를 읽어.
연구동 os의 실험 6개(대표 cpu-scheduling + 일반 5개) 초안을 _template.md 형식으로 작성해. status는 draft.
출처는 직접 작성 또는 위키백과만, 블로그·교재 문장 복사 금지.
```

## 4. 에셋 세션 (A, Antigravity + Nano Banana)
```
docs/spec/07-design-guide.md의 기준 프롬프트로 캠퍼스 조감도 후보 3장을 만들어.
글자 없이, 16:9. 사용한 프롬프트는 docs/design/prompts.md에 기록해.
```
