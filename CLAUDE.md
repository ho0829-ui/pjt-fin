# 공통 규칙 (v2 — 프로젝트 안내)

> **에이전트 공용 규칙의 원천은 루트 [`AGENTS.md`](AGENTS.md)다.** 이 파일과 `AGENTS.md`가 다르면 `AGENTS.md`를, 작업 지시서와 `AGENTS.md`가 다르면 작업 지시서를 따른다.

## 프로젝트
**AI 기반 인터랙티브 CS 실험 캠퍼스** (SSAFY 13회차 관통, v2: Django 5.2 + DRF, Vue 3 SPA + Bootstrap 5.3 + Axios, 내부 전용 FastAPI `ai-proxy/`).
사용자는 "신입 연구원"이 되어 캠퍼스 지도에서 연구동(OS·네트워크·DB·자료구조)에 들어가 시뮬레이터로 실험하며 CS를 배운다.
AI 조교(RAG)·지도교수(에이전트)·실험 추천(F1301)·연구원 커뮤니티(F1303)가 학습을 돕고, 대강당에서 실시간 CS 골든벨이 열린다.

## 팀 및 에이전트 역할
| 역할 | 이름 | 담당 |
|---|---|---|
| A | 최재호 (조장) | 공용 영역 소유, Django 뼈대·설정·CI, 배포, 인증, 조교·지도교수(`ai-proxy/` 포함), Channels, 골든벨, 관제실, 도서관, 라운지. **모든 PR 최종 승인·GitLab 동기화** |
| B | 최기영 (조원) | Vue 앱 셸·디자인 시스템, 지도·3D 연구실, 실험·퀴즈, 시뮬레이터, 단말기, 내 연구실, 학회장·팔로우, **추천(F-REC)**, **학습 데이터 500개(F-DATA)** |
| 구현 에이전트 | Antigravity (Gemini 4 Neon) | 작업 지시서의 `[범위]`만 구현하고 커밋 |
| 검수 | Claude Opus 5.5 | A·B PR 리뷰 → 조정자 테스트 재검증 후 병합 |

기능별 담당은 [`docs/spec/10-roles-schedule.md`](docs/spec/10-roles-schedule.md), 경로별 담당은 [`docs/ownership.md`](docs/ownership.md).

## 작업 시작 전에 반드시
1. [`AGENTS.md`](AGENTS.md)와 [`docs/ownership.md`](docs/ownership.md)를 읽는다.
2. 관련 명세를 읽는다: [`docs/spec/`](docs/spec/) (화면 ID, 기능 ID, API 규칙). API 계약 원천은 `drf-spectacular`(`/api/schema/`), v1 `docs/openapi/`는 참고용이다.
3. v1 디렉토리(`services/`, `apps/web/`, `packages/common/`)는 새 v2 코드에서 import하지 않는다.
4. 명세가 모호하거나 서로 충돌하면 추측해서 만들지 말고 멈추고 질문한다.

## 절대 규칙 (`AGENTS.md` §3 일치)
- **수정 범위 = 작업 지시서의 `[범위]`.** 범위 밖 수정이 필요하면 고치지 말고 완료 보고에 "변경 요청"으로 남긴다.
- 🔒 **공용 영역**은 최재호(A)의 작업 지시서가 `[범위]`로 명시할 때만 수정한다:
  `docs/spec/`, `docs/ownership.md`, `docs/handoff-checklist.md`, API 계약 문서(`docs/openapi/`), DB 마이그레이션(`backend/apps/*/migrations/`), 공용 설정(`backend/config/`), 공용 앱(`backend/apps/common/`), `content/_template.md`, `content/_buildings.yaml`, `infra/`, CI(`.github/`), `docker-compose.yml`, `.env.example`, `.pre-commit-config.yaml`, `scripts/`(단 `scripts/verify-content*`는 B), `AGENTS.md`, 모든 `CLAUDE.md`, `README.md`.
- 비밀값(키·토큰·비밀번호, GMS·YouTube·OAuth 키 포함)을 코드·로그·커밋·테스트·보고서에 넣지 않는다(gitleaks 전 브랜치 검사).
- `.env`(`.env.example`만 커밋), `*.tfstate`, `*.tfvars`, `*.pem`, 대용량 바이너리(`.blend`, `.glb` 원본, 영상), `node_modules/`, 빌드 결과물은 커밋하지 않는다.
- 사람의 명시적 승인 없이 실행 금지: `git push --force`, `rm -rf`, DB 초기화·삭제, `terraform apply/destroy`, AWS 리소스 생성·삭제, `docker compose down`/`down -v`.
- 테스트를 통과시키려고 테스트를 지우거나 skip하거나 기대값을 약화하지 않는다.
- 새 의존성을 추가하면 완료 보고와 PR 설명에 이유를 적는다.

## 작업 방식
- 하나의 PR = 하나의 화면 또는 기능. 브랜치 이름에 기능·화면 ID 포함(`feat/F-REC-recommendation-api`, `feat/S26-lounge-detail`).
- 커밋: Conventional Commits(`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`). `git add -A` 금지.
- 저장소: GitHub `ho0829-ui/pjt-fin`이 주 개발 위치. 에이전트는 GitLab에 push하지 않는다(D48).
- API 공통 규칙(응답 `{data, meta}`, 에러 `{error: {code, message, details, trace_id}}`, 커서 페이지네이션)은 [`docs/spec/04-api.md`](docs/spec/04-api.md) §0을 따른다.
- 작업 일지: `docs/worklog/<jaeho|giyoung>/YYYY-MM-DD.md`(KST)는 기능 PR에 넣지 않고 **일지 전용 PR로만** 올린다(A·B 공통, D62; 일지 전용 지시서가 `[범위]`로 줄 때만 덮어쓰지 않고 **추가**, 형식은 `docs/worklog/_template.md`).
- 완료 기준(DoD):
  1. 명세(화면 ID, 기능 ID, API)대로 동작
  2. 로딩 / 비어 있음 / 에러 상태 처리 (AI 화면은 예산 초과·목업 모드 포함)
  3. 새 기능마다 테스트 1개 이상 통과 (정상 + 401/403/400/409)
  4. 린트·포맷·테스트·빌드·마이그레이션 체크 통과
  5. 명세와 달라졌다면 변경 요청을 남김

## 용어
| 용어 | 뜻 |
|---|---|
| 연구동 (lab) | 학습 분야 건물: 운영체제, 네트워크, DB, 자료구조 |
| 시설 (facility) | 기능 모듈 건물: 관제실, 대강당, 도서관, 라운지, 학회장, 내 연구실, 모의 면접장(예정) |
| 공사 부지 | 지도의 확장 슬롯 (연구동 부지 / 시설 부지) |
| 실험 | 실험 타입(`experiment_types`) + 설정값(`config`). 대표 시뮬레이터 = flagship |
| 조교 | RAG 질의응답 AI. 힌트 3단계(되묻기 → 개념 힌트 → 정답) |
| 지도교수 | 학습 에이전트. 오개념 재현 과제, 간격 반복 복습(SM-2) |
| 연구원 단말기 | 스마트폰 UI. 데스크톱은 오버레이, 모바일은 전체 화면 |
| 골든벨 | 대강당 실시간 CS 퀴즈 (게스트 참여 가능) |
| 공용 영역 🔒 | 최재호 소유 경로. 다른 세션은 변경 요청만 |
| 작업 일지 | `docs/worklog/` 사람별 기록 |
