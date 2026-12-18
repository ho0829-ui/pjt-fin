# ─────────────────────────────────────────────────────────────
# 기본
# ─────────────────────────────────────────────────────────────
variable "region" {
  description = "AWS 리전 (서울 고정)"
  type        = string
  default     = "ap-northeast-2"
}

variable "project" {
  description = "리소스 이름 접두사"
  type        = string
  default     = "campus"
}

variable "environment" {
  description = "환경 이름 (리소스 이름 = <project>-<environment>)"
  type        = string
  default     = "prod"
}

variable "availability_zones" {
  description = "서브넷을 둘 AZ 2개. 서울에서 t4g 계열(RDS·ElastiCache)을 모두 지원하는 2a·2c 기본"
  type        = list(string)
  default     = ["ap-northeast-2a", "ap-northeast-2c"]

  validation {
    condition     = length(var.availability_zones) == 2
    error_message = "AZ는 정확히 2개 (ALB·RDS 서브넷 그룹 최소 조건)."
  }
}

variable "vpc_cidr" {
  type    = string
  default = "10.40.0.0/16"
}

# ─────────────────────────────────────────────────────────────
# 도메인 (선택)
# ─────────────────────────────────────────────────────────────
variable "domain_name" {
  description = "서비스 도메인 (예: campus.example.com). 비우면 CloudFront 기본 도메인(*.cloudfront.net)과 기본 인증서"
  type        = string
  default     = ""
}

variable "route53_zone_name" {
  description = "domain_name이 속한 Route 53 퍼블릭 호스티드 존 (비우면 domain_name과 같다고 본다)"
  type        = string
  default     = ""
}

variable "origin_subdomain" {
  description = "도메인이 있을 때 CloudFront → ALB(HTTPS) 오리진 이름: <origin_subdomain>.<domain_name>"
  type        = string
  default     = "origin"
}

# ─────────────────────────────────────────────────────────────
# 크기 (평소 min → 부하 테스트·발표 demo → 끝나면 바로 min, 밤에는 off)
# ─────────────────────────────────────────────────────────────
variable "scale_profile" {
  description = "off = 태스크 0개(첫 apply·야간), min = 서비스당 1개 최소 사양, demo = 부하 테스트·발표 (locals.tf scale_profiles). beat는 언제나 0~1개"
  type        = string
  default     = "min"

  validation {
    condition     = contains(["off", "min", "demo"], var.scale_profile)
    error_message = "scale_profile은 off, min, demo 중 하나."
  }
}

variable "services" {
  description = "서비스별 덮어쓰기: { web = { count = 6, cpu = 1024, memory = 2048 } }. 빠진 값은 scale_profile 값"
  type = map(object({
    count  = optional(number)
    cpu    = optional(number)
    memory = optional(number)
  }))
  default = {}

  validation {
    condition     = alltrue([for name in keys(var.services) : contains(["web", "worker", "beat", "ai"], name)])
    error_message = "services 키는 web, worker, beat, ai만."
  }

  validation {
    condition     = try(var.services["beat"].count, null) == null ? true : var.services["beat"].count <= 1
    error_message = "beat는 0 또는 1개 (두 개면 주기 작업이 두 번 돈다)."
  }
}

variable "cpu_architecture" {
  description = "Fargate CPU 아키텍처. ARM64로 바꾸면 deploy 워크플로도 arm64로 빌드해야 한다"
  type        = string
  default     = "X86_64"
}

# ─────────────────────────────────────────────────────────────
# DB·Redis (관리형, 프라이빗 서브넷)
# ─────────────────────────────────────────────────────────────
variable "db_instance_class" {
  type    = string
  default = "db.t4g.micro"
}

variable "db_engine_version" {
  description = "PostgreSQL 메이저 버전 (마이너는 RDS 기본값, 자동 마이너 업그레이드)"
  type        = string
  default     = "16"
}

variable "db_allocated_storage" {
  description = "gp3 GiB"
  type        = number
  default     = 20
}

variable "db_backup_retention_days" {
  type    = number
  default = 1
}

variable "db_deletion_protection" {
  description = "true면 destroy·삭제가 막힌다. 정말 지울 때만 false로 apply한 뒤 destroy"
  type        = bool
  default     = true
}

variable "db_skip_final_snapshot" {
  description = "false면 삭제 때 최종 스냅숏(<name>-final)을 남긴다"
  type        = bool
  default     = false
}

variable "db_name" {
  type    = string
  default = "campus"
}

variable "db_username" {
  description = "마스터 사용자 이름 (비밀번호는 Terraform 밖에서 설정: README 4단계)"
  type        = string
  default     = "campus"
}

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.micro"
}

variable "redis_engine_version" {
  type    = string
  default = "7.1"
}

# ─────────────────────────────────────────────────────────────
# ALB·CloudFront
# ─────────────────────────────────────────────────────────────
variable "alb_idle_timeout" {
  description = "ALB 유휴 타임아웃(초). WebSocket 유휴 75초(ping 25초)보다 길어야 한다"
  type        = number
  default     = 120

  validation {
    condition     = var.alb_idle_timeout >= 90
    error_message = "WebSocket 유휴 75초보다 넉넉히 길게 (90초 이상)."
  }
}

variable "cloudfront_origin_read_timeout" {
  description = "CloudFront가 오리진의 첫 바이트·다음 바이트를 기다리는 초. 60 초과는 서비스 할당량 증가 신청 후에만"
  type        = number
  default     = 60
}

variable "cloudfront_price_class" {
  description = "PriceClass_200 = 한국·일본 등 아시아 엣지 포함"
  type        = string
  default     = "PriceClass_200"
}

variable "deregistration_delay_seconds" {
  description = "web ALB 대상 등록 해제 시간. ECS는 이 시간이 끝난 뒤 SIGTERM을 보내고, 끝날 때 ALB가 남은 WebSocket을 끊는다"
  type        = number
  default     = 15
}

variable "service_connect_timeout_seconds" {
  description = "Service Connect(web·worker → ai-proxy) 요청 제한·유휴 제한. 기본 15초는 조교 SSE·지도교수·임베딩에 짧다"
  type        = number
  default     = 300
}

# ─────────────────────────────────────────────────────────────
# 앱 설정 (비밀 아님 → 태스크 정의 환경 변수. django = web·worker·beat, ai = ai-proxy: locals.tf)
# ─────────────────────────────────────────────────────────────
variable "demo_mode" {
  description = <<-EOT
    발표·부하 테스트용 한 번에 바꾸기 (locals.tf demo_settings):
    게스트 발급·비로그인 채점·도서관 검색 IP당 한도를 크게, WebSocket IP당 연결 상한 해제(0), CONTROL_ROOM_DEMO=1.
    강당 Wi-Fi는 청중이 공인 IP 하나를 공유한다. 끝나면 false.
  EOT
  type        = bool
  default     = false
}

variable "trusted_proxy_hops" {
  description = "X-Forwarded-For에서 믿을 프록시 수. CloudFront → ALB = 2"
  type        = number
  default     = 2
}

variable "llm_mode" {
  description = "mock | live (GMS 키 수령 전 mock). live면 SSM LLM_API_KEY가 있어야 태스크가 뜬다"
  type        = string
  default     = "mock"

  validation {
    condition     = contains(["mock", "live"], var.llm_mode)
    error_message = "llm_mode는 mock 또는 live."
  }
}

variable "llm_base_url" {
  type    = string
  default = ""
}

variable "llm_model" {
  type    = string
  default = ""
}

variable "embed_model" {
  type    = string
  default = ""
}

variable "llm_reasoning_effort" {
  description = "ai-proxy LLM_REASONING_EFFORT (비우면 앱 기본 none)"
  type        = string
  default     = ""
}

variable "ai_daily_budget_tokens" {
  description = "AI 일일 예산 토큰. 빈 문자열이면 설정하지 않음(앱 기본). Django·ai-proxy에 같은 값 (D61)"
  type        = string
  default     = ""
}

variable "ai_user_rpm" {
  type    = string
  default = ""
}

variable "ai_user_daily_limit" {
  type    = number
  default = 30
}

variable "google_client_id" {
  description = "Google OAuth 클라이언트 ID. 비우면 Google 로그인 끔(GOOGLE_CLIENT_SECRET을 참조하지 않는다)"
  type        = string
  default     = ""
}

variable "mail_backend" {
  description = "smtp = SES SMTP(ap-northeast-2, 587 STARTTLS. SSM SMTP_USER·SMTP_PASSWORD 필요) | console = 메일을 로그로만(SES 준비 전 임시)"
  type        = string
  default     = "smtp"

  validation {
    condition     = contains(["smtp", "console"], var.mail_backend)
    error_message = "mail_backend는 smtp 또는 console."
  }
}

variable "mail_from" {
  description = "발신 주소. 비우면 도메인이 있을 때 noreply@<domain_name>. SES에서 인증된 주소·도메인이어야 한다"
  type        = string
  default     = ""
}

variable "gb_answer_grace_ms" {
  type    = number
  default = 500
}

variable "celery_concurrency" {
  description = "Celery worker 프로세스 수 (태스크당)"
  type        = number
  default     = 2
}

variable "log_level" {
  description = "Django·Celery·ai-proxy LOG_LEVEL"
  type        = string
  default     = "INFO"
}

variable "api_docs_enabled" {
  description = "운영에서 /api/schema/·/api/docs/ 열기 (발표 때만)"
  type        = bool
  default     = false
}

variable "extra_environment" {
  description = "그 밖의 Django 환경 변수 덮어쓰기 (예: { GUEST_RATE_LIMIT_PER_MIN = \"300\" }). 비밀값 금지"
  type        = map(string)
  default     = {}
}

# ─────────────────────────────────────────────────────────────
# 운영
# ─────────────────────────────────────────────────────────────
variable "log_retention_days" {
  description = "CloudWatch 로그 보존 일수"
  type        = number
  default     = 7
}

variable "ecr_keep_images" {
  description = "ECR 저장소별로 남길 최근 이미지 수 (롤백 여유)"
  type        = number
  default     = 10
}

variable "initial_image_tag" {
  description = "Terraform이 등록하는 태스크 정의의 자리 표시 태그. 실제 이미지는 deploy 워크플로가 넣는다"
  type        = string
  default     = "initial"
}

variable "enable_execute_command" {
  description = "ECS Exec(aws ecs execute-command)로 컨테이너에 들어가기. 문제 해결 때만 true"
  type        = bool
  default     = false
}

variable "container_insights" {
  description = "ECS Container Insights (CloudWatch 지표 추가 과금)"
  type        = bool
  default     = false
}

variable "ssm_prefix" {
  description = "비밀값 SSM 파라미터 경로 접두사. 비우면 /<project>/<environment>"
  type        = string
  default     = ""
}

# ─────────────────────────────────────────────────────────────
# GitHub Actions 배포 (OIDC)
# ─────────────────────────────────────────────────────────────
variable "github_repository" {
  description = "owner/repo"
  type        = string
  default     = "ho0829-ui/pjt-fin"
}

variable "github_oidc_subjects" {
  description = "배포 역할을 가정할 수 있는 OIDC sub. 비우면 이 저장소의 main 브랜치만"
  type        = list(string)
  default     = []
}

variable "create_github_oidc_provider" {
  description = "계정에 GitHub OIDC 공급자가 이미 있으면 false (계정당 URL 하나만 만들 수 있다)"
  type        = bool
  default     = true
}

# ─────────────────────────────────────────────────────────────
# 비용 알림
# ─────────────────────────────────────────────────────────────
variable "monthly_budget_usd" {
  description = "월 예산(USD). 50·80·100% 실제 비용과 100% 예상 비용에 메일"
  type        = number
  default     = 150
}

variable "budget_emails" {
  description = "예산 알림 받을 이메일 (비우면 Budgets를 만들지 않는다). tfvars에만 적는다"
  type        = list(string)
  default     = []
}
