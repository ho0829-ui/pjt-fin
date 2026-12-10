# Orca로 넘어가기 전 체크리스트

✅ = 시작 전 필수 · ⚠️ = 놓치면 크게 터지는 것 · 💡 = 하면 좋은 것

---

## 1. 계정·키·비용 (사람이 직접)

### AWS
- [ ] ✅ 루트 계정 MFA 설정, 루트로는 작업하지 않기
- [ ] ✅ 작업용 IAM 사용자(또는 SSO) 생성, 액세스 키는 로컬 `~/.aws`에만
- [ ] ✅ **AWS Budgets 예산 알림** 설정 (예: 월 예산의 50%, 80%, 100%에 메일)
- [ ] ✅ 리전 고정: `ap-northeast-2` (서울)
- [ ] ⚠️ **NAT Gateway 만들지 않기** — 켜두기만 해도 시간당 과금. Fargate는 퍼블릭 서브넷 + 보안 그룹으로 시작
- [ ] ⚠️ RDS·ElastiCache를 쓴다면 최소 사양, 쓰지 않을 땐 중지. 처음엔 Postgres·Redis를 컨테이너로 운영하는 것도 선택지
- [ ] ⚠️ CloudWatch 로그 보존 기간 설정 (기본값 "무기한" 금지)
- [ ] ⚠️ 부하 테스트용으로 키운 인프라는 **끝나자마자 축소** (Terraform 변수로 크기 조절)
- [ ] 💡 Terraform 상태 파일은 S3 백엔드 + DynamoDB 잠금 (로컬 상태 파일 커밋 금지: 비밀값 포함)

### 도메인·HTTPS
- [ ] ✅ 도메인 결정 (Route 53 구매 또는 무료 도메인)
- [ ] ✅ ACM 인증서 (CloudFront용은 `us-east-1`에서 발급해야 함)
- [ ] ⚠️ **프론트와 API를 같은 도메인으로**: CloudFront 하나에서 `/` → S3, `/api` `/ai` `/rt` → ALB로 경로 분기. CORS·쿠키(SameSite) 문제를 원천 차단

### Google 로그인
- [ ] ✅ Google Cloud Console에서 OAuth 클라이언트 생성
- [ ] ⚠️ 리디렉션 URI를 **로컬(`http://localhost:...`)과 운영 둘 다** 등록. 하나라도 틀리면 `redirect_uri_mismatch`
- [ ] ✅ OAuth 동의 화면: 테스트 사용자 등록 (게시 전에는 등록된 계정만 로그인 가능)

### 메일 (AWS SES)
- [ ] ✅ 발신 도메인(또는 주소) 인증
- [ ] ⚠️ **SES 샌드박스**: 등록된 주소로만 발송됨. 운영 전환 신청(심사 시간 걸림) 또는 시연 계정 주소를 미리 등록

### AI
- [ ] ⏳ GMS 키 수령 → 지원 모델, OpenAI 호환 여부, 사용량 한도 확인. **그 전까지 AI는 목업 모드** (`LLM_MODE=mock`, 06-ai.md §0)
- [ ] ⏳ 키 수령 즉시: `LLM_MODE=live` + GMS 연결 점검(`uv run python -m app.llm.check`) → 콘텐츠 재임베딩
- [x] ✅ **벡터 차원 1536 확정** (D33). 임베딩 모델은 키 수령 후 고르고, 1536이 아니면 `dimensions=1536`으로 맞춘다
- [ ] ✅ 일일 예산 상한(`AI_DAILY_BUDGET_TOKENS`) 및 사용자당 일일 질문 한도(`AI_USER_DAILY_LIMIT`, 기본 30) 수치 조정 (GMS 한도 기준, 키 수령 후)

### GitHub
- [x] ✅ 저장소 생성: `ho0829-ui/pjt-fin` (public — 무료 계정은 public이어야 브랜치 보호를 쓸 수 있다. 그래서 gitleaks 필수)
- [ ] ✅ 최기영을 협업자(write)로 초대 — 명세 PR 머지 후
- [x] ✅ main ruleset: PR 필수, 승인 1명, CI 통과 필수, force push·삭제 금지, **우회 = 저장소 관리자(최재호)** → 최기영 PR은 최재호 승인, 최재호 PR은 CI 후 직접 머지 (D22)
  - 필수 체크는 집계 job `ci` 하나. 머지 전에 브랜치가 main 최신이어야 한다(뒤처지면 PR의 "Update branch")
- [ ] ✅ GitHub Actions Secrets 등록 (AWS 역할, 키 등). 가능하면 OIDC로 AWS 역할 연결 (장기 키 저장 안 함)
- [ ] 💡 이슈 템플릿: 기능(화면 ID), 버그, 명세 변경 요청

---

## 2. 로컬 개발 환경 (두 사람 모두)

- [ ] Docker Desktop (메모리 4GB 이상. 인프라만 컨테이너로 띄우므로 충분 — 02-architecture.md 로컬 개발 환경)
- [ ] `uv` → Python 3.12는 `uv python install 3.12`
- [ ] Node LTS, `pnpm`
- [ ] Windows라면 WSL2 안에서 저장소·도구를 모두 실행 (경로·줄바꿈·파일 감시 문제 방지)
- [ ] Terraform, AWS CLI v2
- [ ] k6
- [ ] Blender (에셋 담당)
- [ ] Orca (⚠️ **원본 저장소 `stablyai/orca`에서 설치** — 포크가 많음)
- [ ] Claude Code 로그인 확인, Antigravity CLI(`agy`) 로그인 확인
- [ ] git 사용자 이름·이메일 설정, SSH 키 등록

---

## 3. 저장소 초기화 (F-BASE, 최재호 — 병렬 개발 시작 전)

- [x] ✅ `docs/spec/` 전체 커밋 → 이 시점부터 명세는 PR로만 수정
- [x] ✅ `.gitignore`: `.env*`(단 `.env.example` 제외), `*.tfstate*`, `.terraform/`, `node_modules/`, `__pycache__/`, `*.blend`, `*.blend1`, 원본 영상, `.claude/settings.local.json`
- [x] ✅ `.env.example` (모든 환경 변수 이름과 설명, 비밀값은 비움)
- [x] ✅ 각 디렉토리 `CLAUDE.md` 배치 (`packages/common`, `infra`, `loadtest` 포함), `docs/ownership.md`
- [x] ✅ 모노레포 뼈대 (`docs/spec/02-architecture.md`의 구조)
- [x] ✅ `docker-compose.yml`: 기본 = postgres(pgvector 이미지, `container_name: campus-postgres`)·redis·mailpit, `full` 프로필 = 각 서비스. 최상단 `name: campus`
- [ ] ✅ pre-commit: `ruff`, `ruff format`, **`gitleaks`(비밀값 커밋 차단)**, 프론트 `eslint`/`prettier`
  - `ruff`·`ruff format`·`gitleaks` 완료(PR #6). 프론트 `eslint`/`prettier`는 `apps/web`이 생긴 뒤 추가
- [x] ✅ CI: 린트 → 테스트 → 빌드 (서비스별 경로 필터)
- [x] ✅ `docs/openapi/*.yaml` 초안 (예시 응답 포함) + **Prism 목업 서버**(`pnpm mock`) → 프론트가 백엔드 없이 개발 가능. 1차는 최기영이 먼저 쓸 `/campus/map`, `/buildings/{slug}`, `/experiments/{slug}`
- [x] ✅ `docs/openapi/schemas/experiment-types/*.json` (11-experiment-types.md 기준)
- [x] ✅ `packages/common`: 설정, DB 세션, 모델, 에러 형식, 인증 의존성, `service_date()`
- [x] ✅ Core 도메인 라우터를 `docs/ownership.md` 표대로 빈 파일로 모두 등록 (이후 `main.py` 충돌 없음)
- [x] ✅ AI 목업 클라이언트 + GMS 연결 점검 (`services/ai/app/llm/`, CLI `uv run python -m app.llm.check`, `GET /ai/v1/admin/llm-check`) — Prometheus `ai_llm_up`은 F-CTRL

---

## 4. Orca·병렬 개발에서 조심할 것

### worktree 함정
- [ ] ⚠️ **`.env`는 worktree에 자동으로 복사되지 않는다** (git이 추적하지 않는 파일). 새 worktree마다 `scripts/setup-worktree.sh <메인 경로> <슬롯 1~9>`
- [ ] ⚠️ **포트 충돌**: 인프라(postgres·redis·mailpit)는 메인에서만 띄우고, worktree는 앱만 실행 (앱 포트 = 기본 + 슬롯×10)
- [ ] ⚠️ **DB는 worktree마다 따로** (`campus_<worktree 이름>`): 하나를 공유하면 브랜치마다 다른 마이그레이션 때문에 Alembic이 깨진다
- [ ] ⚠️ Redis Pub/Sub은 DB 번호와 무관하게 공유 → 골든벨·접속자 기능은 한 worktree에서만 동시에 실행
- [ ] ⚠️ Google 로그인은 메인(슬롯 0)에서만 (리디렉션 URI가 포트까지 일치해야 함)
- [ ] ⚠️ `node_modules`가 worktree마다 생겨 디스크를 많이 쓴다 → pnpm(공유 저장소) 사용
- [ ] 💡 worktree 이름 = 브랜치 이름 = 기능 ID로 통일 (대문자가 있어도 스크립트가 소문자로 바꾼다)

### 충돌 함정
- [ ] ⚠️ **DB 마이그레이션은 최재호만 생성** (Alembic head가 갈라지면 머지 지옥)
- [ ] ⚠️ **락 파일(`uv.lock`, `pnpm-lock.yaml`) 충돌**: 의존성 추가는 한 PR에 모아서, 머지 직전 rebase 후 다시 생성
- [ ] ⚠️ 공용 영역(🔒) 수정은 최재호의 작업 지시서에서만 → 다른 세션이 건드리면 PR 거절 (`docs/ownership.md`)
- [ ] ⚠️ 라우터 등록(`services/core/app/main.py`)·화면 라우트(`apps/web/src/routes.tsx`)는 뼈대 단계에서 전부 미리 등록 → 이후 각자 자기 파일만 수정
- [ ] 💡 매일 저녁 main 머지, 각 worktree는 아침에 main을 rebase

### 에이전트 행동 함정
- [ ] ⚠️ 위험 명령 자동 승인 금지 (`terraform apply/destroy`, `git push --force`, `rm -rf`, DB 삭제). Claude Code 설정의 거부 목록에 등록
- [ ] ⚠️ 에이전트가 **없는 API나 필드를 지어내는 것** → OpenAPI에서 생성한 타입을 쓰게 하고, 타입 체크를 CI에 포함
- [ ] ⚠️ 에이전트가 범위 밖 파일을 고치는 것 → PR에서 변경 파일 목록부터 확인
- [ ] ⚠️ 거대한 PR → "하나의 PR = 하나의 화면/기능" 지키기
- [ ] ⚠️ 테스트를 지워서 통과시키는 것 → 리뷰 시 테스트 파일 삭제·skip 여부 확인
- [ ] 💡 작업 지시는 항상 "화면 ID + 관련 API + 완료 기준" 세트로

### 사용량 한도
- [ ] 💡 Orca 사용량 표시로 Claude 한도 소모 속도 확인
- [ ] 💡 무거운 작업(설계, 큰 구현)은 한도가 초기화된 직후로
- [ ] 💡 Claude 한도가 찼을 때 할 일 목록을 미리 준비 (Antigravity로 콘텐츠·리뷰·테스트)
- [ ] 💡 개발 구간에 매일 막히면 Max 전환 검토

---

## 5. 기술적으로 조심할 것

| 영역 | 함정 | 대응 |
|---|---|---|
| WebSocket + ALB | 유휴 타임아웃(기본 60초)에 연결 끊김 | 클라이언트 `ping` 주기 < 타임아웃, 타임아웃 값 조정 |
| WebSocket 확장 | 서버 여러 대면 다른 서버에 붙은 사람에게 메시지가 안 감 | Redis Pub/Sub로 서버 간 전달 (명세대로) |
| 배포 중 연결 | 배포 때 WebSocket이 끊김 | 연결 종료 대기(드레이닝) 설정, 클라이언트 자동 재연결 + 상태 재동기화 |
| 골든벨 답안 | 재전송으로 중복 제출 | `answer_id`로 중복 제거 (명세대로) |
| 골든벨 시간 | 클라이언트 시계 차이 | 마감은 **서버 시간 기준**, 클라이언트 타이머는 표시용 |
| pgvector | 차원 변경 불가, HNSW 생성 시 메모리 | 모델 먼저 확정, 데이터 적재 후 인덱스 생성 |
| JWT | Refresh 토큰 탈취 | httpOnly + Secure + SameSite 쿠키, rotation, 재사용 감지 시 전체 폐기 |
| OAuth | state·PKCE 검증 누락 | 라이브러리 사용, 직접 구현 최소화 |
| 시간대 | 한국 시간·UTC 혼용 | 저장·API는 UTC, 표시만 KST |
| 3D 에셋 | 거대한 glb·텍스처로 로딩 지옥 | Draco·KTX2 압축, 에셋 용량 예산, CDN |
| 큰 파일 | 저장소 비대화 | `.blend`·원본 영상은 저장소 밖(S3·드라이브), 웹용 압축본만 커밋 또는 S3 |
| 게스트 | 닉네임 도배·욕설 | 닉네임 길이·필터, IP당 게스트 발급 수 제한 |
| AI | 프롬프트 인젝션, 비용 폭주 | 검색 자료는 데이터로만, 예산 상한·요청 수 제한 (명세대로) |
| 콘텐츠 | 저작권 | 직접 작성 + 위키백과(출처 표기). 블로그·교재 복사 금지 |
| 생성 이미지 | 장마다 스타일이 다름 | 스타일 기준 이미지 + 프롬프트를 저장소에 기록 (`docs/spec/07-design-guide.md`) |

---

## 6. 발표 대비 (미리 챙길 것)

- [ ] ✅ **기능 동결일** 정하기 (예: 12/20). 이후엔 버그 수정만
- [ ] ✅ 시연용 시드 데이터 (계정, 진척도, 지도교수 과제, 골든벨 회차)
- [ ] ✅ **시연 백업 영상** 녹화 (현장 네트워크·서버 장애 대비)
- [ ] ✅ 발표 전날 인프라 확장 → 리허설 → 발표 → 축소 순서표
- [ ] 💡 골든벨 QR 접속 테스트 (현장 Wi-Fi·휴대폰 데이터)
- [ ] 💡 부하 테스트 결과 스크린샷·그래프 미리 저장 (개선 전/후)

---

## 7. 아직 안 정한 것

- [ ] 서비스 이름
- [ ] GMS 모델·일일 예산 (임베딩 차원은 1536으로 확정 — D33)
- [ ] 도메인
- [x] ~~최기영 GitHub ID~~ → `kyzxyzxyz` (write 권한으로 초대)
- [ ] 최기영 OS (로컬 환경 안내에 반영)
- [x] ~~힌트 열람 기록 저장 위치~~ → 따로 저장하지 않고 채점 제출의 `quiz_attempts.hint_level`로 기록 (D37)
- [ ] Docker 이미지에서 마이그레이션 실행 경로 (F-INFRA)
- [ ] Worker 이미지에 `content/` 포함 (F-TA 콘텐츠 파이프라인)
- [x] ~~역할 분담 최종 확정~~ → D21
- [ ] **발표 현장 조건 (보류, 최재호가 추후 결정)**
  - 게스트 발급 IP당 제한: 강당 Wi-Fi는 공인 IP 하나를 공유해 청중 대부분이 막힐 수 있다
  - 발표 중 k6 부하의 인증: `/auth/test-token`은 `ENV=test` 전용이라 운영(발표) 환경에서는 쓸 수 없다
  - [x] ~~관제실 캐시 끄기의 "시연 환경"이 ENV 값(local/test/prod)에 없다~~ → `CONTROL_ROOM_DEMO=1` (D44(14))
  - [x] ~~가상 사용자·게스트의 지도교수 실행 제외, 실제 사용자의 실행 빈도 제한 (AI 비용)~~ → 부하 테스트는 이메일 미인증 토큰, 사용자당 하루 `ADVISOR_USER_DAILY_RUNS` (D44(10)·(11))
  - SES 운영 전환 신청 시점 (샌드박스에서는 청중이 가입해도 인증 메일을 못 받는다)
