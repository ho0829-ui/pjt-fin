# Orca 첫 세션용 프롬프트

새 세션은 이전 대화를 모른다. 아래 프롬프트로 시작한다.

**순서** (A = 최재호, B = 최기영)
1. 최재호가 명세 PR을 main에 머지하고 최기영을 초대한다
2. 세션 1(F-BASE) 시작 → 모노레포 뼈대가 main에 들어오면
3. 세션 2(프론트 뼈대) 시작. openapi 1차가 나오기 전까지는 정적 JSON으로 진행
4. 세션 3·4는 언제든

Orca는 각자 자기 컴퓨터에서 돌아간다. 두 사람을 잇는 건 GitHub PR뿐이다.

## 1. 공용 뼈대 (A 최재호, worktree `wt-base`, Claude)
```
이 저장소는 README.md의 문서 지도에 있는 명세로 정의된 프로젝트야. 나는 최재호(A)야.
README.md → CLAUDE.md → docs/ownership.md → docs/handoff-checklist.md → docs/spec/02-architecture.md → 03-database.md → 04-api.md → 11-experiment-types.md 순서로 읽어.

오늘 작업은 F-BASE(공용 뼈대)야.
[범위] 공용 영역 전체(docs/ownership.md의 🔒) + services/*의 뼈대
1. 02-architecture.md의 모노레포 구조 + 로컬 개발 환경 (인프라만 Docker: compose `name: campus`, `container_name: campus-postgres`, 앱 서비스는 `full` 프로필)
2. docs/openapi/core.yaml 1차: 최기영이 먼저 쓸 /campus/map, /buildings/{slug}, /experiments/{slug} (예시 응답 포함) → Prism 목업 `pnpm mock`
3. packages/common: 설정, DB 세션, 03-database.md 모델, Alembic 초기 마이그레이션(vector·pg_trgm 확장. rag_chunks·ta_semcache는 별도 마이그레이션), 공통 에러, 인증 의존성 골격, service_date()
4. services/core: docs/ownership.md 도메인 표의 라우터를 빈 파일로 모두 등록 (이후 main.py 수정 불필요)
5. docs/openapi/schemas/experiment-types/*.json (11-experiment-types.md 기준), ai.yaml 초안
6. CI(lint → test → build, 경로 필터), pre-commit(ruff, ruff format, gitleaks)

읽은 뒤 바로 구현하지 말고, 작업 계획과 명세에서 모호한 점을 먼저 정리해서 보여줘.
끝나면 docs/worklog/jaeho/오늘날짜.md에 요약을 추가해.
```

## 2. 프론트 뼈대 (B 최기영, worktree `wt-web`, Claude)
```
나는 최기영(B)이야. README.md → CLAUDE.md → docs/ownership.md → apps/web/CLAUDE.md → docs/spec/05-screens.md → 07-design-guide.md 순서로 읽어.
디자인 시안 소스는 docs/design/mockups/ (핵심 장면: key/CampusMap, key/Experiment, key/GoldenBellHost).

오늘 작업은 F-SHELL + F-MAP 시작이야.
[범위] apps/web/ 중 docs/ownership.md의 B 담당 경로
1. apps/web 초기화 (Vite + React + TS + R3F + TanStack Query + Zustand + Tailwind), 디자인 가이드 색·글꼴을 Tailwind 테마로
2. src/routes.tsx에 05-screens.md의 모든 화면 ID를 빈 화면으로 등록 (A 담당 화면 포함 — 이후 각자 자기 폴더만 채움)
3. Vite 프록시 (/api → API_MODE에 따라 Prism 또는 Core, /ai → AI, /rt → Realtime ws. 포트는 .env), `pnpm gen:api`
4. S10 캠퍼스 지도 셸: 임시 배경 이미지 + 핀 오버레이 + 연구원 단말기 프레임(T1 홈). openapi 1차가 아직 없으면 정적 JSON으로 시작

먼저 계획을 보여주고 확인받은 뒤 구현해. 끝나면 docs/worklog/giyoung/오늘날짜.md에 요약을 추가해.
```

## 3. 콘텐츠 (A 최재호, worktree `wt-content`, Antigravity)
```
README.md → AGENTS.md → CLAUDE.md → content/CLAUDE.md → content/_template.md → docs/spec/01-scope.md → docs/spec/11-experiment-types.md를 읽어.
연구동 os의 실험 6개(대표 cpu-scheduling + 일반 panel 5개) 초안을 _template.md 형식으로 작성하고, 개념은 content/os/_concepts.yaml에 추가해. status는 draft.
퀴즈마다 id를 붙이고, 틀리면 드러나는 오개념(misconception)을 연결해.
cpu_scheduler 예측 퀴즈는 정답을 직접 계산해서 확인하고 verify 블록을 넣어.
출처는 직접 작성 또는 위키백과만, 블로그·교재 문장 복사 금지.
```

## 4. 에셋 (A 최재호, Antigravity + Nano Banana)
```
docs/spec/07-design-guide.md의 기준 프롬프트로 캠퍼스 조감도 후보 3장을 만들어.
글자 없이, 16:9. 사용한 프롬프트는 docs/design/prompts.md에 기록해.
```
