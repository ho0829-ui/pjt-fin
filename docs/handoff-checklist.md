# 시작 전 체크리스트 (v2)

✅ = 시작 전 필수 · ⚠️ = 놓치면 크게 터지는 것 · 💡 = 하면 좋은 것
> v1(FastAPI 4서비스 + React) 전용 완료 항목은 `(v1)`로 표시했다. v1 첫 세션 프롬프트는 [`docs/v1/first-session-prompts.md`](v1/first-session-prompts.md)에 보관되어 있다.

---

## 0. v2 전환 시 사람이 먼저 확인할 항목 (2026-12-11 추가)
- [ ] ✅ **강사 확인 (미결 1)**: `Celery`, `Django Channels`, `TresJS`가 "Django·Vue 외 프레임워크 불가" 조건에 걸리는지 확인
  - 불가 시 대안: Celery → Django 관리 명령 + Redis 소비자, TresJS → Three.js 직접 사용
- [ ] ✅ **GitLab `13-pjt` 저장소 준비 (D48)**: 팀 대표 계정으로 저장소 생성, 담당 강사 Maintainer 등록, 매일 09:00 KST GitHub `main`·태그 동기화 설정 *(GitLab `main`은 조장 동기화 전용, 팀원 push 권한은 제출 요건용으로 직접 push 금지)*
- [ ] ✅ **GMS 접속 정보 확인 (미결 2)**: GMS base URL, 채팅·임베딩 모델명, 일일 크레딧 한도 확인 → `AI_DAILY_BUDGET_TOKENS`·`EMBED_DIM` 확정
- [ ] ✅ **Google OAuth 리디렉션 URI 갱신**: `{DOMAIN}/auth/google/done` (로컬 `http://localhost:5173/auth/google/done` 및 운영 도메인, S06 — D58)을 Google Cloud Console에 등록
- [ ] ✅ **YouTube Data API v3 키 발급 (미결 4)**: API 키 발급·일일 할당량 확인(`search.list` = 100 unit/회, 기본 10,000 unit/일 → 실험 연계 개념 60~100개 우선 수집 — D57) → `.env`에 서버 전용 키로 등록(프론트 `VITE_` 금지)
- [ ] ✅ **메인 `.env` DB 이름 변경**: 메인 체크아웃 `.env`의 `DATABASE_URL`을 v1 `campus`에서 **`campus_v2`** 로 변경(v1 DB와 충돌 방지)
- [ ] ✅ **학습 데이터 500개 출처·라이선스 확인 (미결 3)**: 위키백과 CS 문서 CC BY-SA 4.0 표기 방식 확정

---

## 1. 계정·키·비용 (사람이 직접)

### AWS (F1305 선택)
- [ ] ✅ 루트 계정 MFA 설정, 루트로는 작업하지 않기
- [ ] ✅ 작업용 IAM 사용자(또는 SSO) 생성, 액세스 키는 로컬 `~/.aws`에만
- [ ] ✅ **AWS Budgets 예산 알림** 설정 (월 예산 50%·80%·100%)
- [ ] ✅ 리전 고정: `ap-northeast-2` (서울)
- [ ] ⚠️ **NAT Gateway 만들지 않기** — 켜두기만 해도 시간당 과금
- [ ] ⚠️ RDS·ElastiCache는 최소 사양, 발표 끝나면 즉시 축소·정리
- [ ] ⚠️ CloudWatch 로그 보존 기간 설정 (무기한 금지)
- [ ] 💡 Terraform 상태 파일은 S3 백엔드 + DynamoDB 잠금 (`.tfstate` 커밋 금지)

### 도메인·HTTPS
- [ ] ✅ 도메인 결정 (연 단위 결제이므로 사전 합의)
- [ ] ✅ ACM 인증서 (CloudFront용은 `us-east-1`)
- [ ] ⚠️ **프론트와 API를 같은 도메인으로**: CloudFront에서 `/` → S3(Vue 빌드), `/api/*`·`/ws/*` → ALB/Nginx → Django ASGI. CORS·SameSite 문제 차단
- [ ] ⚠️ **ALB 접근 제한 및 프록시 홉 (M5)**: 운영은 `TRUSTED_PROXY_HOPS=2`(CloudFront → ALB)와 `JWT_SECRET`(32바이트 이상, `DJANGO_SECRET_KEY`와 분리)을 필수로 설정하고, **ALB 보안 그룹은 CloudFront 관리형 prefix list만 허용**해 `X-Forwarded-For` 직접 위조를 차단한다

### Google 로그인
- [ ] ✅ Google Cloud Console에서 OAuth 클라이언트 생성
- [ ] ⚠️ 리디렉션 URI를 **로컬(`http://localhost:5173/auth/google/done`)과 운영(`https://<도메인>/auth/google/done`) 둘 다** 등록 (D58)
- [ ] ✅ OAuth 동의 화면 테스트 사용자 등록

### 메일 (AWS SES)
- [ ] ✅ 발신 도메인(또는 주소) 인증
- [ ] ⚠️ **SES 샌드박스**: 운영 전환 신청 또는 시연 계정 주소 사전 등록

### AI (GMS)
- [ ] ⏳ GMS 키 수령 전까지 `ai-proxy/`는 **목업 모드** (`LLM_MODE=mock`, `06-ai.md` §0)
- [ ] ⏳ 키 수령 즉시: `LLM_MODE=live` + `GET /api/v1/admin/ai/check` 점검 → `python manage.py embed_content --all` 재임베딩 → 의미 캐시 비우기
- [ ] ✅ `AI_DAILY_BUDGET_TOKENS`·`AI_USER_DAILY_LIMIT`(기본 30)·`EMBED_DIM`(기본 1536) 최종 확정

### GitHub & GitLab (D48)
- [x] ✅ GitHub 저장소 생성: `ho0829-ui/pjt-fin` (public, gitleaks 필수)
- [x] ✅ GitHub `main` ruleset: PR 필수, 승인 1명, CI 필수, force push·삭제 금지, Squash
- [ ] ✅ 최기영 협업자(write) 초대 및 GitLab `13-pjt` 팀원 push·강사 Maintainer 권한 확인
- [ ] ✅ GitHub Actions Secrets 등록 (AWS OIDC 역할 등)

---

## 2. 로컬 개발 환경 (두 사람 모두, v2)

- [ ] Docker Desktop (메모리 4GB 이상 — 인프라 Postgres·Redis·Mailpit만 실행)
- [ ] `uv` + **Python 3.11** (`uv python install 3.11`)
- [ ] Node.js LTS (`pnpm` 권장 — worktree `node_modules` 디스크 절약)
- [ ] Windows라면 WSL2 안에서 저장소·도구 실행
- [ ] k6 (부하 테스트), Terraform·AWS CLI v2(배포 담당), Blender(에셋 담당)
- [ ] Orca (`stablyai/orca`), Claude Code / Antigravity CLI(`agy`) 로그인 확인
- [ ] git 사용자 이름·이메일·SSH 키 등록

---

## 3. 저장소 초기화 (F-BASE, 최재호)

### v2 초기화 (진행 중)
- [x] ✅ `AGENTS.md` (v2 에이전트 공용 규칙) 머지
- [ ] ✅ `docs/spec/` v2 반영 및 `docs/v1/` 아카이브
- [ ] ✅ `backend/` Django 5.2 + DRF + Channels + Celery 13앱 뼈대, `backend/pyproject.toml`·`requirements.txt` export CI 검사, 초기 마이그레이션
- [ ] ✅ `ai-proxy/` FastAPI 내부 전용 목업·GMS 프록시 뼈대
- [ ] ✅ `frontend/` Vue 3 + Vite + Pinia + Vue Router(43화면 등록) + Axios + Bootstrap 5.3 + 디자인 토큰 (B, F-SHELL)
- [ ] ✅ `backend/fixtures/` 500개 이상 실데이터 + 커뮤니티 샘플 `loaddata` 검증 (B, F-DATA)

### (v1 완료 기록 — 참고용)
- [x] (v1) `.gitignore`, `.env.example`, `docker-compose.yml`(`name: campus`, `campus-postgres`), pre-commit(`ruff`·`gitleaks`)
- [x] (v1) `docs/openapi/schemas/experiment-types/*.json` (v2에서도 공용 계약으로 유지)

### 운영 데이터 적재 순서 (F-TA-2 · D53)
새 DB(또는 운영 초기화)에 콘텐츠와 실데이터 fixture를 적재할 때는 반드시 아래 순서를 따른다.
1. **콘텐츠 동기화** (`buildings`, `experiment_types`, `origin=content` 개념, 실험, 콘텐츠 퀴즈):
   ```bash
   cd backend
   uv run python manage.py sync_content --dry-run
   uv run python manage.py sync_content
   ```
2. **실데이터·커뮤니티 fixture 적재** (`sync_content` 이후 실행):
   ```bash
   cd backend
   uv run python manage.py loaddata \
     fixtures/concepts.json \
     fixtures/concept_links.json \
     fixtures/videos.json \
     fixtures/community.json
   ```
   - 2026-12-23 임시 DB 확인: `Installed 2618 object(s) from 4 fixture(s)`(개념 579 + 출처 579, 선후 관계 925, 영상 354, 커뮤니티 181).
   - **`sync_content` 뒤인 이유**: `concept_links.json`(58개)·`videos.json`(71개)이 `sync_content`가 만드는 실험 연계 개념(`origin=content`)을 자연 키 `slug`로 참조한다. `community.json`의 학회 제출물은 `sync_content`가 만드는 실험 타입(`experiment_types`)을 참조한다(#62).
   - **`community.json`은 새 DB에 한 번만 적재한다** (#62 변경 요청). 다시 적재해도 행이 늘지는 않는다(사용자는 이메일 자연 키, 나머지는 pk `9001~`). 대신 샘플 행이 fixture 값으로 덮여 글·제출물의 `like_count`·`comment_count`가 되돌아가고, 그 사이 생긴 실제 좋아요·댓글 행과 어긋난다. 슬롯 1에서 좋아요 1개를 누른 뒤 다시 적재하자 `like_count` 1, 실제 좋아요 2가 됐다.
   - 샘플 사용자도 fixture로 넣는다. `loaddata`는 행마다 저장하므로(`bulk_create` 아님) `role`·`is_staff` DB 제약이 그대로 적용된다(#62).
   - `FIXTURE_DIRS` 설정이 없으므로 `fixtures/…` 경로를 그대로 쓴다.
3. **RAG 임베딩** (`ai-proxy` 기동 상태에서 published 실험 청크 + `collected` 개념 summary 청크 조정, **반드시 2단계 `loaddata` 뒤**):
   ```bash
   cd backend
   uv run python manage.py embed_content
   ```
   - **`loaddata` 뒤인 이유**: `embed_content`는 실험 청크와 함께 `collected` 개념 요약 청크(도서관 검색용, D57)도 조정한다. 개념 fixture보다 먼저 돌리면 개념 청크가 0개로 끝나고, 다시 돌려야 한다.
   - 2026-12-22 슬롯 1 확인(live): `[EMBED] model=text-embedding-3-large dim=1536 experiments=15 concepts=579 … created=649`, 약 14초. 공개 실험이 24개면 모두 694개다(2026-12-23 메인 DB: `kept=649 created=45`).
   - 지금 임베딩 모델(`mock` ↔ live)과 다른 청크는 지우고 다시 만든다. mock으로 돌린 DB를 live로 시연하려면 live 설정으로 다시 실행한다.
4. 시연 준비(계정·지도교수 과제·골든벨 배너)는 [`docs/demo-scenario.md`](demo-scenario.md) 2절을 따른다.

---

## 4. Orca·병렬 개발에서 조심할 것

### worktree 함정
- [ ] ⚠️ **`.env`는 worktree에 자동 복사되지 않는다** → 새 worktree마다 `scripts/setup-worktree.sh <메인 경로> <슬롯 1~9>`
- [ ] ⚠️ **포트 충돌**: 인프라(Postgres·Redis·Mailpit)는 메인에서만 띄우고, worktree는 앱만 실행(앱 포트 = 기본 + 슬롯×10)
- [ ] ⚠️ **DB는 worktree마다 따로** (`campus_<worktree 이름>`): 메인 DB(`campus` / `campus_v2`)는 절대 건드리지 않는다. 테스트는 `campus_test_*`만 생성 후 자기 것만 삭제
- [ ] ⚠️ Redis는 자기 슬롯 DB 번호만 사용(`FLUSHDB`·`FLUSHALL` 금지). Channels 레이어는 worktree별 `prefix`(`CHANNEL_LAYERS.CONFIG.prefix = "campus_<슬롯>"`)를 사용한다. 단, 원시 Pub/Sub(`gb:*:broadcast`)은 공유되므로 골든벨 실시간 기능은 한 worktree에서만 동시 실행
- [ ] ⚠️ Google 로그인은 메인(슬롯 0)에서만 (리디렉션 URI 포트 일치)

### 충돌 함정
- [ ] ⚠️ **Django 마이그레이션은 최재호(A) 지시서로만 생성** (`backend/apps/*/migrations/` 충돌 방지)
- [ ] ⚠️ 공용 영역(🔒, `AGENTS.md` §3) 수정은 최재호(A)의 작업 지시서에서만
- [ ] ⚠️ 루트 `backend/config/urls.py`와 `frontend/src/router/`는 뼈대 단계에서 전부 사전 등록 → 이후 자기 앱·뷰만 수정
- [ ] 💡 매일 저녁 `main` 병합, 아침에 각 worktree rebase

### 에이전트 행동 함정
- [ ] ⚠️ 위험 명령 자동 승인 금지 (`terraform apply/destroy`, `git push --force`, `rm -rf`, DB 초기화·삭제)
- [ ] ⚠️ 테스트를 지우거나 skip해 통과시키는 것 금지 → 검수(Claude Opus 5.5)에서 먼저 확인
- [ ] ⚠️ `VITE_` 변수나 코드·테스트에 비밀값 리터럴 금지(gitleaks가 모든 브랜치를 검사)

---

## 5. 기술적으로 조심할 것

| 영역 | 함정 | 대응 |
|---|---|---|
| WebSocket + ALB | 유휴 타임아웃(기본 60초)에 연결 끊김 | 클라이언트 `ping` 25초 주기, ALB 타임아웃 조정 |
| WebSocket 확장 | ASGI 서버 여러 대면 다른 서버 접속자에게 미전달 | `channels-redis` 레이어 + Redis `gb:{id}:broadcast` |
| 배포 중 연결 | 배포 시 WebSocket 끊김 | 드레이닝(1012) + 클라이언트 자동 재연결 + Redis `state` 복구 |
| 골든벨 시간·중복 | 시계 차이·중복 답안 | 마감은 **Redis `TIME`**, 답안은 `HSETNX` + `answer_id` |
| pgvector | 차원 변경 불가, HNSW 메모리 | GMS 임베딩 모델·차원 먼저 확정 후 인덱스 생성 |
| JWT / OAuth | Refresh 탈취, state 누락 | `simplejwt` Access 전용 + Redis 불투명 refresh 회전(10초 유예·재사용 전 세션 폐기) + `Origin` 검사 + PKCE `oauth_state` 쿠키·Redis 검증 (D58) |
| 시간대 | KST·UTC 혼용 | DB·API는 UTC, 날짜 경계는 `apps.common.time.service_date()`(KST) |
| 3D·큰 파일 | 거대한 glb·원본 영상 커밋 | Draco·KTX2로 압축한 웹용 모델만 `frontend/public/models/`에 커밋(이 폴더만 pre-commit 1MB 제한 예외). `.blend`·압축 전 원본·영상은 저장소 밖 |
| AI | 프롬프트 인젝션, 비용 폭주 | nonce 경계, Django 분당 제한·일일 한도 + `ai-proxy` 일일 예산 가드 (D52) |
| 실데이터 500+ | 저작권·출처 누락 | 실제 출처(위키백과 등) `ConceptSource`에 URL·라이선스 저장 |

---

## 6. 발표 대비 (미리 챙길 것)

- [ ] ✅ **기능 동결일**: **2026-12-20(일)** (이후 버그 수정만)
- [ ] ✅ 12/15(화) 체크포인트에서 필수 요건 1차 충족 점검 및 범위 재판단
- [ ] ✅ `loaddata` fixture(개념 500+·퀴즈 200+·커뮤니티 샘플) + 시연용 시드 데이터
- [ ] ✅ **시연 백업 영상** 녹화 — 대본·체크리스트: [`docs/demo-scenario.md`](demo-scenario.md)
- [ ] ✅ 제출용 `README.md` 필수 항목 전체 작성 + `django-extensions graph_models` ERD + 커밋 스크린샷
- [ ] 💡 골든벨 QR 접속 테스트 (현장 Wi-Fi·휴대폰 데이터)
- [ ] 💡 k6 부하 테스트 개선 전/후 그래프 `docs/perf/` 저장

---

## 7. 아직 안 정한 것

- [ ] 서비스 이름
- [ ] 강사 확인 결과 (Celery·Channels·TresJS 허용 여부 — 미결 1)
- [ ] GMS 모델·일일 예산·임베딩 차원 (미결 2)
- [ ] 학습 데이터 500개 종류·출처·CC BY-SA 표기 방식 (미결 3)
- [ ] YouTube Data API 키·일일 할당량 (미결 4)
- [ ] 도메인 및 배포 방식 확정 (ECS Fargate vs EC2 + Docker Compose)
- [ ] **발표 현장 조건 (보류, 최재호 결정)**
  - 강당 공용 Wi-Fi에서 게스트 발급 IP당 제한 조정 여부
  - 발표 중 k6 부하 테스트 인증 방식(`/auth/test-token`은 `ENV=test` 전용)
  - SES 운영 전환 신청 시점
