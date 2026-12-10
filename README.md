# [서비스 이름] — AI 기반 인터랙티브 CS 실험 캠퍼스

> 시뮬레이터로 직접 실험하고, AI 조교와 지도교수가 이해를 이끄는 CS 학습 플랫폼
> RAG·AI 에이전트와 대규모 트래픽을 고려한 실시간 백엔드로 구현

SSAFY 최종 관통 프로젝트 (2인: 최재호 조장 · 최기영) · 발표 준비 완료: **2026-12-24 오전**

## 문서 지도 (새 세션은 이 순서로 읽는다)

| 순서 | 문서 | 내용 |
|---|---|---|
| 1 | `CLAUDE.md` | 모든 에이전트 공통 규칙 |
| 2 | `docs/ownership.md` | 경로별 담당 (누가 무엇을 고칠 수 있는지) |
| 3 | `docs/handoff-checklist.md` | 시작 전 체크리스트, 주의사항, 아직 안 정한 것 |
| 4 | `docs/spec/00-overview.md` | 프로젝트 요약, 확정 결정 목록 (D01~D34) |
| 5 | `docs/spec/01-scope.md` | 연구동·시설·실험·기능 범위 |
| 6 | `docs/spec/02-architecture.md` | 서비스 구조, 로컬 개발 환경, 기술 선택 기록(ADR) |
| 7 | `docs/spec/03-database.md` | DB 스키마, Redis 키 |
| 8 | `docs/spec/03-database-erd.md` | ERD (테이블 관계도) |
| 9 | `docs/spec/04-api.md` | API 명세 (공통 규칙, 엔드포인트, WebSocket, 골든벨 진행) |
| 10 | `docs/spec/05-screens.md` | 화면 목록 (화면 ID ↔ API) |
| 11 | `docs/spec/06-ai.md` | 조교(RAG), 지도교수(에이전트), 목업 모드·GMS 점검 |
| 12 | `docs/spec/07-design-guide.md` | 시각 언어, 색, 실험 비유, 이미지 생성 규칙 |
| 13 | `docs/spec/08-performance.md` | 성능 목표, 부하 테스트, 시연 시나리오 |
| 14 | `docs/spec/09-conventions.md` | 코드·Git·PR·리뷰·시간·완료 기준 |
| 15 | `docs/spec/10-roles-schedule.md` | 역할 분담(확정), 일정 |
| 16 | `docs/spec/11-experiment-types.md` | 실험 타입별 설정 형식 (시뮬레이터·콘텐츠·지도교수 공용 계약) |

각 디렉토리(`apps/web`, `services/*`, `packages/common`, `content`, `infra`, `loadtest`)에는 그 영역 전용 `CLAUDE.md`가 있다.

- Orca 첫 세션 시작 프롬프트: `docs/first-session-prompts.md`
- 작업 일지 (사람별): `docs/worklog/`
- 이미지·영상 생성 기록: `docs/design/prompts.md`
- 실험 콘텐츠 형식: `content/_template.md`
- 새 worktree 설정: `scripts/setup-worktree.sh <메인 경로> <슬롯 1~9>`

## 디자인 시안
핵심 장면 3종(S10 지도, S13 실험, G7 골든벨 호스트)과 지도 시안 6종
- 저장소 보관본(소스): `docs/design/mockups/` — 읽는 법은 그 폴더의 README
- 원본 캔버스(보기용, 비공개): https://claude.ai/artifact/6m7ruF1F42gahTHvHiga6Z
