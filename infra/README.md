# infra — AWS 배포 (F-INFRA)

Terraform으로 AWS(서울, `ap-northeast-2`)에 캠퍼스를 올리고, GitHub Actions `Deploy` 워크플로(수동 실행)로 이미지·웹을 배포한다.
`terraform apply/destroy`와 AWS 리소스 생성·삭제는 **사람이 직접** 한다 (`infra/CLAUDE.md`).

```
브라우저 ──▶ CloudFront (하나, 같은 출처)
              ├─ /                    → S3 (비공개 버킷 + OAC, SPA 라우팅 = CloudFront 함수)
              ├─ /ai/v1/internal/*    → 403 (CloudFront 함수 + ALB 규칙)
              └─ /api/* /ai/* /rt/*   → ALB (캐시 끔, 헤더·쿠키·쿼리 전달, WebSocket)
                                         │  보안 그룹 = CloudFront 엣지(관리형 접두사 목록)만
                                         ├─ /api/* → Core      ┐
                                         ├─ /ai/*  → AI        ├ ECS Fargate (퍼블릭 서브넷 + 퍼블릭 IP, NAT 없음)
                                         └─ /rt/*  → Realtime  ┘  Worker (LB 없음)
              Core·Worker ──Service Connect(http://ai:8001)──▶ AI 내부 API
              모든 서비스 ──▶ RDS PostgreSQL 16 · ElastiCache Redis 7 (프라이빗 서브넷, 서비스 SG만)
```

| 경로 | 내용 |
|---|---|
| `terraform/bootstrap/` | 상태 저장소: S3 버킷 + DynamoDB 잠금 테이블. 로컬 state로 **한 번만** apply |
| `terraform/prod/` | 본 구성 (S3 백엔드). 파일별: `network` `data_stores` `ecr` `alb` `ecs` `cdn` `dns` `github_oidc` `budgets` |
| `terraform/modules/ecs_service/` | 서비스 하나 = 로그 그룹 + 태스크 정의 + ECS 서비스 |
| `../.github/workflows/deploy.yml` | 수동 배포: 빌드·push → 마이그레이션 → 서비스 갱신 → 콘텐츠 반영 → 웹 → 확인 |

## 처음 배포 (사람이 할 일, 순서대로)

필요한 도구: Terraform ≥ 1.9, AWS CLI v2, `jq`, `gh`(GitHub CLI), `openssl`. 아래 명령은 저장소 루트 기준.

### 1. 계정·MFA·예산 (handoff-checklist §1)
- 루트 계정 MFA, 작업용 IAM 사용자(또는 IAM Identity Center) — Terraform을 돌릴 관리자 권한. 액세스 키는 로컬 `~/.aws`에만
- `aws configure --profile campus` (리전 `ap-northeast-2`) → 이후 셸에서 `export AWS_PROFILE=campus`
- 콘솔에서 Budgets 알림을 먼저 하나 만든다(리소스 만들기 전부터 보호). Terraform도 `budget_emails`를 적으면 월 예산 알림을 만든다

### 2. 상태 저장소 (bootstrap, 한 번만)
```bash
cd infra/terraform/bootstrap
terraform init
terraform apply                                   # S3 버킷 campus-tfstate-<계정 ID> + DynamoDB campus-tfstate-lock
terraform output -raw backend_hcl > ../prod/backend.hcl
```
`bootstrap/terraform.tfstate`(로컬)는 비밀값이 없지만 커밋하지 않는다. 버킷·테이블은 `prevent_destroy`.

### 3. 본 구성 첫 apply (`scale_profile = "off"`)
```bash
cd infra/terraform/prod
cp terraform.tfvars.example terraform.tfvars      # 값 채우기 (비밀값은 적지 않는다)
terraform init -backend-config=backend.hcl
terraform plan -out tfplan
terraform apply tfplan                            # 15~25분 (RDS·ElastiCache·CloudFront)
```
첫 apply는 `scale_profile = "off"`(태스크 0개)로 한다: ECR에 아직 이미지가 없다.
계정에 GitHub OIDC 공급자가 이미 있으면 `create_github_oidc_provider = false`.

### 4. 비밀값 넣기 (SSM Parameter Store SecureString)
Terraform은 비밀값을 만들거나 읽지 않는다(state에 남지 않게). 태스크 정의는 파라미터 **이름(ARN)만** 참조한다.
만들 이름 목록: `terraform output ssm_parameters_to_create` (`REDIS_URL`은 자격 증명 없는 주소라 Terraform이 만든다).

먼저 DB 비밀번호를 정한다. RDS는 처음에 임의 비밀번호(Secrets Manager 관리형)로 만들어졌으므로 직접 정한 값으로 바꾼다
(관리형 비밀번호는 7일마다 바뀌어 `DATABASE_URL`과 어긋난다):
```bash
P=/campus/prod
RDS_ID=$(terraform output -raw rds_instance_id)
RDS_HOST=$(terraform output -raw rds_endpoint)

DB_PASSWORD=$(openssl rand -hex 24)               # URL에 그대로 넣을 수 있는 16진수
aws rds modify-db-instance --db-instance-identifier "$RDS_ID" \
  --no-manage-master-user-password --master-user-password "$DB_PASSWORD" --apply-immediately
aws rds wait db-instance-available --db-instance-identifier "$RDS_ID"

aws ssm put-parameter --name "$P/DATABASE_URL" --type SecureString \
  --value "postgresql+asyncpg://campus:${DB_PASSWORD}@${RDS_HOST}:5432/campus"
aws ssm put-parameter --name "$P/JWT_SECRET"         --type SecureString --value "$(openssl rand -hex 32)"
aws ssm put-parameter --name "$P/INTERNAL_API_TOKEN" --type SecureString --value "$(openssl rand -hex 32)"
unset DB_PASSWORD
```
선택 값 — 해당 변수를 켰을 때만 필요하다(없으면 그 서비스 태스크가 시작하지 못한다):
```bash
# google_client_id를 적었을 때 (Core)
read -rs GOOGLE_SECRET   # 화면·셸 기록에 남기지 않고 입력: <Google OAuth 클라이언트 보안 비밀>
aws ssm put-parameter --name "$P/GOOGLE_CLIENT_SECRET" --type SecureString --value "$GOOGLE_SECRET"; unset GOOGLE_SECRET

# llm_mode = "live"일 때 (AI)
read -rs LLM_KEY         # <GMS API 키>
aws ssm put-parameter --name "$P/LLM_API_KEY" --type SecureString --value "$LLM_KEY"; unset LLM_KEY
```
값을 바꿀 때는 `--overwrite`를 붙이고, 도는 태스크에 반영하려면 Deploy(`image_tag = current`)를 실행한다.
`JWT_SECRET`을 바꾸면 모든 사용자가 로그아웃된다.

### 5. Google 로그인 (선택)
Google Cloud Console의 OAuth 클라이언트에 `<site_url>/api/v1/auth/google/callback`을 승인된 리디렉션 URI로 추가한다
(`terraform output -raw site_url`). 로컬 `http://localhost:5173/...`도 그대로 둔다.

### 6. 메일 (SES)
- 도메인이 있으면 Terraform이 SES 도메인 인증(DKIM 레코드)을 만든다. 발신 주소 기본값 `noreply@<domain_name>`
- 도메인이 없으면 발신 주소를 직접 인증하고 `mail_from`에 적는다:
  `aws sesv2 create-email-identity --email-identity <noreply@example.com>` → 받은 메일의 링크 클릭
- **샌드박스**에서는 인증된 주소로만 보낸다. 청중 가입 메일이 필요하면 콘솔에서 운영 전환(production access)을 신청한다(심사 시간 걸림)
- ⚠️ Core의 SES 발송(`services/core/app/mail/ses.py`)은 아직 구현 전이다 → 그전까지 이메일 가입 인증 메일이 나가지 않는다

### 7. GitHub Variables 등록 (비밀값 아님)
```bash
terraform output -json github_variables \
  | jq -r 'to_entries[] | "\(.key)\t\(.value)"' \
  | while IFS=$'\t' read -r key value; do gh variable set "$key" --body "$value" --repo ho0829-ui/pjt-fin; done
```
등록되는 이름: `AWS_REGION` `AWS_DEPLOY_ROLE_ARN` `ECR_REGISTRY` `ECR_REPOSITORY_PREFIX` `ECS_CLUSTER` `ECS_SERVICE_PREFIX`
`WEB_BUCKET` `CLOUDFRONT_DISTRIBUTION_ID` `SITE_URL`. Secrets는 쓰지 않는다(OIDC로 역할 가정, 신뢰 조건 = 이 저장소의 `main`).

### 8. 첫 배포
Actions → **Deploy** → Run workflow → 브랜치 `main`, `target = all`, `image_tag` 비움. 또는:
```bash
gh workflow run deploy.yml --repo ho0829-ui/pjt-fin --ref main -f target=all
```
태스크가 0개여도 이미지 push·마이그레이션(one-off)·콘텐츠 반영(one-off)·웹 업로드는 된다.

### 9. 태스크 켜기 (`scale_profile = "min"`)
`terraform.tfvars`에서 `scale_profile = "min"` → `terraform plan -out tfplan && terraform apply tfplan`.
서비스는 8단계에서 등록된 리비전(실제 이미지)으로 뜬다. Worker는 시작하면서 임베딩 조정(reconcile)을 한 번 한다.

### 10. 확인
```bash
SITE_URL=$(terraform output -raw site_url); echo "$SITE_URL"
curl -s "$SITE_URL/api/v1/health"; echo
curl -s "$SITE_URL/ai/v1/health"; echo        # llm_mode 표시
curl -s "$SITE_URL/rt/v1/health"; echo
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$SITE_URL/ai/v1/internal/search"   # 403
```
브라우저로 `$SITE_URL` → 캠퍼스 지도. Deploy 워크플로의 `Verify` 작업도 같은 검사를 한다.

## 이후 배포

| 하고 싶은 것 | 방법 |
|---|---|
| 평소 배포 | Deploy: `target = all`, `image_tag` 비움 (커밋 SHA 이미지가 ECR에 있으면 빌드 생략) |
| 서비스 하나만 | `target = core` 등. Core면 마이그레이션, Worker면 콘텐츠 반영이 같이 돈다(입력으로 끌 수 있음) |
| 웹만 | `target = web` |
| 롤백 | `image_tag = <이전 커밋 SHA>` (ECR에 최근 10개 유지), `run_migrations = false`. 마이그레이션은 되돌리지 않는다 |
| 설정만 반영 | Terraform에서 환경 변수·CPU·메모리를 바꾼 뒤 Deploy `target = services`, `image_tag = current`, 마이그레이션·콘텐츠 반영 끔 (지금 이미지 그대로 새 리비전) |
| 콘텐츠만 | `target = worker` (Worker 이미지에 `content/`가 들어 있다 → 빌드 → one-off `python -m app.content sync`) |

배포 순서와 실패 처리:
1. 이미지 빌드·push (태그 변경 불가, 이미 있으면 생략)
2. 태스크 정의 등록: 패밀리의 최신 리비전(Terraform이 정한 환경 변수·비밀 참조·크기)에서 **이미지만** 바꾼다
3. **마이그레이션**: Core 이미지 one-off 태스크 `alembic -c /app/packages/common/alembic.ini upgrade head`. 실패하면 여기서 멈춘다(서비스 그대로)
4. 서비스 갱신 → 안정화 대기 → 새 리비전이 PRIMARY로 완료됐는지 확인 (회로 차단기 롤백도 실패로 잡는다)
5. **콘텐츠 반영**: Worker 이미지 one-off `python -m app.content sync` → 성공하면 Worker를 한 번 더 시작해 새 콘텐츠를 바로 임베딩.
   **sync가 실패하면 배포를 실패로 표시하지만, 4에서 갱신한 서비스는 되돌리지 않는다.** 로그(워크플로 출력)를 보고 콘텐츠를 고쳐 다시 배포
6. 웹: `pnpm -C apps/web build` → S3 (`assets/`는 1년 immutable, 그 밖 5분, `index.html`은 no-cache) → CloudFront 무효화 `/*`
7. 확인: 내부 경로 403(실패 시 배포 실패), 헬스 체크(경고만)

Terraform과 배포의 역할 분담: ECS 서비스의 `task_definition`은 Terraform이 무시한다(`ignore_changes`). 개수(`desired_count`)는 Terraform이 바로 바꾸고,
환경 변수·CPU·메모리는 Terraform이 새 리비전을 등록 → 다음 Deploy(`image_tag = current`도 됨)가 서비스에 반영한다.

## 예상 월 비용 (서울, USD, 대략)

AWS 공개 가격 기준 추정. 정확한 값은 [AWS Pricing Calculator](https://calculator.aws/)로 확인하고, Budgets 알림을 믿는다.

| 항목 | `min` (평소) | `off` (태스크 0) | `demo` (발표·부하 테스트) |
|---|---|---|---|
| Fargate (vCPU $0.04656/h, GB $0.00511/h) | 4태스크 × 0.25 vCPU·0.5 GB ≈ **$41** | $0 | 10태스크, 7 vCPU·14 GB ≈ **$0.40/시간** |
| 퍼블릭 IPv4 ($0.005/h/개: 태스크 + ALB 2개) | 6개 ≈ **$22** | 2개 ≈ $7 | 12개 ≈ $0.06/시간 |
| ALB (시간 + LCU) | ≈ **$19** | ≈ $17 | ≈ $0.05/시간 (WebSocket 1만 ≈ 3~4 LCU) |
| RDS db.t4g.micro + gp3 20 GB (단일 AZ, 백업 1일) | ≈ **$21** | ≈ $21 (중지하면 ≈ $3) | 같음 |
| ElastiCache cache.t4g.micro × 1 | ≈ **$18** | ≈ $18 | 같음 |
| CloudWatch Logs (7일 보존), ECR(이미지 40개), S3, DynamoDB, SSM | ≈ $3~5 | ≈ $2 | 로그 양에 비례 |
| CloudFront | 무료 사용량(월 1 TB·1천만 요청) 안 ≈ $0 | $0 | ≈ $0 |
| Route 53 (도메인 있을 때) | $0.5 + 도메인 등록비 | 같음 | 같음 |
| **합계** | **≈ $125/월 ≈ $4/일** | **≈ $65/월 ≈ $2/일** | **≈ $0.56/시간 ≈ $13/일** |

- 12/12~12/24 평소 크기 ≈ $50 + 발표 전날~당일 `demo` 하루 ≈ $15 → 12월 ≈ **$65~80**. 기본 `monthly_budget_usd = 150`
- NAT Gateway 없음(있으면 월 $40+). 대신 태스크마다 퍼블릭 IPv4 요금이 붙는다
- 더 아끼기: 밤에는 `scale_profile = "off"`, RDS 중지(`aws rds stop-db-instance`, 7일 뒤 자동 시작), Graviton(ARM64, Fargate 약 20% 저렴 — 이미지도 arm64로 빌드해야 함)

## 확장·축소

```bash
cd infra/terraform/prod

# 발표·부하 테스트 전: 크기 키우기 + 발표장 설정 (IP당 한도 완화, CONTROL_ROOM_DEMO=1)
terraform apply -var scale_profile=demo -var demo_mode=true
gh workflow run deploy.yml --repo ho0829-ui/pjt-fin --ref main -f target=services -f image_tag=current \
  -f run_migrations=false -f content_sync=false
#   개수는 apply에서 바로, CPU·메모리·환경 변수는 Deploy(current)로 반영된다

# 특정 서비스만 더: 개수만 바꾸면 apply로 끝
terraform apply -var scale_profile=demo -var 'services={realtime={count=6}}'

# 끝나자마자 축소
terraform apply -var scale_profile=min -var demo_mode=false
gh workflow run deploy.yml --repo ho0829-ui/pjt-fin --ref main -f target=services -f image_tag=current \
  -f run_migrations=false -f content_sync=false

# 밤·주말: 태스크 0개 (+ 원하면 RDS 중지)
terraform apply -var scale_profile=off
```
- `-var`로 준 값은 다음 apply에서 `terraform.tfvars` 값으로 돌아간다. 오래 유지할 값은 `terraform.tfvars`에 적는다
- DB·Redis 크기(`db_instance_class`, `redis_node_type`)도 변수다. 단일 AZ라 바꾸는 동안 몇 분 끊긴다 → 발표 하루 전까지만
- 발표 순서표(handoff §6): 전날 확장 → 리허설 → 발표 → 바로 축소

## 문제 해결

### WebSocket이 끊긴다
- 유휴: 서버는 75초 동안 아무것도 못 받으면 닫는다(클라이언트 `ping` 25초). ALB 유휴 타임아웃은 120초(`alb_idle_timeout`), CloudFront WebSocket 유휴 한도는 그보다 길다
- 배포 중: ECS는 ALB 등록 해제(드레이닝, Realtime 15초)가 끝난 **뒤에** SIGTERM을 보낸다. 그 순간 ALB가 남은 연결을 끊으므로
  클라이언트에는 1012가 아니라 **1006**(비정상 종료)으로 보인다 → 클라이언트는 1006도 무작위 지연 후 재접속해야 한다. 골든벨 중에는 Realtime을 배포하지 않는다
- 핸드셰이크 403(브라우저엔 1006): `Origin`이 `DOMAIN`(= `site_url`)과 다르다. 도메인을 바꿨으면 apply 후 Deploy(`current`)
- 연결 확인 (101이면 정상):
  ```bash
  curl -i -N --max-time 5 -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" \
    -H "Sec-WebSocket-Key: $(openssl rand -base64 16)" -H "Origin: $SITE_URL" "$SITE_URL/rt/v1/campus"
  ```
- `4429 too_many_connections`: 한 IP(발표장 Wi-Fi·k6 머신)에서 연결이 많다 → `demo_mode = true`(IP당 상한 0)

### SSE(조교 채팅)가 한꺼번에 오거나 중간에 끊긴다
- `/ai/*`는 캐시 끔 + 압축 끔(`Managed-CachingDisabled`) → CloudFront가 모아 두지 않는다. AI는 `Cache-Control: no-cache`, `X-Accel-Buffering: no`를 보낸다
- 확인 (토큰 이벤트가 한 줄씩 흘러야 한다):
  ```bash
  curl -N "$SITE_URL/ai/v1/ta/chat" -H "Authorization: Bearer <access 토큰>" -H "Content-Type: application/json" \
    -d '{"experiment_slug":"<실험 slug>","conversation_id":null,"message":"<질문>","hint_level":1}'
  ```
- 60초 넘게 아무 바이트도 안 오면 CloudFront가 504로 끊는다(`cloudfront_origin_read_timeout`, 60 초과는 할당량 증가 신청 후). AI 쪽 LLM 대기가 길면 SSE 주석(`: ping`)을 주기적으로 보내야 한다
- 내부 호출(Core·Worker → AI)은 Service Connect 요청 제한 300초(`service_connect_timeout_seconds`)

### `/ai/v1/internal/*` 403 확인 (D30)
```bash
for p in /ai/v1/internal/search "/ai/v1/internal%2Fsearch" /ai//v1/internal/search; do
  printf '%s → ' "$p"; curl -s -o /dev/null -w '%{http_code}\n' -X POST "$SITE_URL$p"     # 모두 403
done
curl -s -o /dev/null -w '%{http_code}\n' --max-time 5 "http://$(terraform output -raw alb_dns_name)/api/v1/health"  # 000 (ALB 직접 접근 차단)
```

### 태스크가 뜨지 않는다
```bash
aws ecs describe-services --cluster campus-prod --services campus-prod-core --query 'services[0].events[:5].message'
aws logs tail /ecs/campus-prod-core --since 30m
```
- `ResourceNotFoundException ... parameter`: SSM 비밀값이 없다(4단계). `google_client_id`·`llm_mode = live`를 켰으면 그 값도 필요하다
- `CannotPullContainerError ... :initial`: 아직 배포 전이다 → Deploy 실행
- 대상 그룹 unhealthy: `aws elbv2 describe-target-health --target-group-arn <ARN>` (헬스 경로 `/api/v1/health` `/ai/v1/health` `/rt/v1/health`)
- 컨테이너 안에서 보기: `enable_execute_command = true`로 apply → Deploy(`current`) → `aws ecs execute-command --cluster campus-prod --task <ID> --container core --interactive --command sh`

### 마이그레이션·콘텐츠 반영 실패
워크플로 로그에 one-off 태스크의 마지막 로그가 찍힌다. 다시 보려면 `aws logs tail /ecs/campus-prod-core --since 1h`(Worker는 `-worker`).

## 지우기
`terraform destroy`는 사람만 한다. 순서: `db_deletion_protection = false`로 apply → ECR 이미지·웹 버킷 비우기 → `terraform destroy`
(최종 DB 스냅숏 `campus-prod-final`이 남는다). bootstrap 버킷·잠금 테이블은 `prevent_destroy`라 마지막에 직접 지운다.

## 검사 (에이전트도 실행 가능)
```bash
docker run --rm -v "$PWD/infra/terraform:/w" -w /w hashicorp/terraform:1.9.8 fmt -check -recursive
for d in bootstrap prod; do
  docker run --rm -v "$PWD/infra/terraform:/w" -w /w/$d hashicorp/terraform:1.9.8 init -backend=false -input=false
  docker run --rm -v "$PWD/infra/terraform:/w" -w /w/$d hashicorp/terraform:1.9.8 validate
done
docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:latest .github/workflows/deploy.yml
```
`.terraform.lock.hcl`(공급자 버전·해시)은 커밋한다. 공급자를 올릴 때만 `terraform init -upgrade`.
