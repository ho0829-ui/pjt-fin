data "aws_caller_identity" "current" {}

locals {
  name       = "${var.project}-${var.environment}"
  account_id = data.aws_caller_identity.current.account_id

  tags = {
    Project     = var.project
    Environment = var.environment
    ManagedBy   = "terraform"
  }

  use_domain  = var.domain_name != ""
  zone_name   = var.route53_zone_name != "" ? var.route53_zone_name : var.domain_name
  origin_host = "${var.origin_subdomain}.${var.domain_name}"

  # 브라우저가 보는 주소: DOMAIN(Realtime Origin 검사), Google 리디렉션 URI의 기준
  site_host = local.use_domain ? var.domain_name : aws_cloudfront_distribution.this.domain_name
  site_url  = "https://${local.site_host}"

  ssm_prefix = var.ssm_prefix != "" ? var.ssm_prefix : "/${var.project}/${var.environment}"

  # ── 크기 프로필 ────────────────────────────────────────────
  # cpu 256 = 0.25 vCPU. Fargate 조합: 256 → 512~2048 MiB, 512 → 1024~4096, 1024 → 2048~8192
  # min: 유휴 Core 컨테이너 RSS 약 75 MiB(로컬 측정) + Service Connect 프록시 → 512 MiB로 충분
  # demo: WebSocket 1만 연결 목표(08-performance.md). Realtime 태스크당 약 2,500 연결을 가정해 4개
  scale_profiles = {
    off = {
      core     = { count = 0, cpu = 256, memory = 512 }
      ai       = { count = 0, cpu = 256, memory = 512 }
      realtime = { count = 0, cpu = 256, memory = 512 }
      worker   = { count = 0, cpu = 256, memory = 512 }
    }
    min = {
      core     = { count = 1, cpu = 256, memory = 512 }
      ai       = { count = 1, cpu = 256, memory = 512 }
      realtime = { count = 1, cpu = 256, memory = 512 }
      worker   = { count = 1, cpu = 256, memory = 512 }
    }
    demo = {
      core     = { count = 2, cpu = 512, memory = 1024 }
      ai       = { count = 2, cpu = 512, memory = 1024 }
      realtime = { count = 4, cpu = 1024, memory = 2048 }
      worker   = { count = 2, cpu = 512, memory = 1024 }
    }
  }

  scale = {
    for svc, preset in local.scale_profiles[var.scale_profile] : svc => {
      count  = coalesce(try(var.services[svc].count, null), preset.count)
      cpu    = coalesce(try(var.services[svc].cpu, null), preset.cpu)
      memory = coalesce(try(var.services[svc].memory, null), preset.memory)
    }
  }

  # ── 서비스 정의 ────────────────────────────────────────────
  # health: 각 서비스의 create_app(health_path=...) 경로 (campus_common.app)
  # stop_timeout: SIGTERM 뒤 종료까지. Realtime 드레이닝 = 1012 분산 2초 + 최대 8초 대기 (04-api.md §3)
  # service_connect: server = 내부 주소 제공(AI), client = 내부 주소 사용(Core·Worker → AI)
  service_defs = {
    core = {
      port            = 8000
      health_path     = "/api/v1/health"
      path_pattern    = "/api/*"
      rule_priority   = 20
      stop_timeout    = 30
      service_connect = "client"
      secrets         = concat(["DATABASE_URL", "REDIS_URL", "JWT_SECRET", "INTERNAL_API_TOKEN"], var.google_client_id != "" ? ["GOOGLE_CLIENT_SECRET"] : [])
    }
    ai = {
      port            = 8001
      health_path     = "/ai/v1/health"
      path_pattern    = "/ai/*"
      rule_priority   = 30
      stop_timeout    = 60
      service_connect = "server"
      secrets         = concat(["DATABASE_URL", "REDIS_URL", "JWT_SECRET", "INTERNAL_API_TOKEN"], var.llm_mode == "live" ? ["LLM_API_KEY"] : [])
    }
    realtime = {
      port            = 8002
      health_path     = "/rt/v1/health"
      path_pattern    = "/rt/*"
      rule_priority   = 40
      stop_timeout    = 30
      service_connect = "none"
      secrets         = ["DATABASE_URL", "REDIS_URL"]
    }
    worker = {
      port            = null
      health_path     = null
      path_pattern    = null
      rule_priority   = null
      stop_timeout    = 60
      service_connect = "client"
      secrets         = ["DATABASE_URL", "REDIS_URL", "INTERNAL_API_TOKEN"]
    }
  }

  http_services = { for svc, def in local.service_defs : svc => def if def.port != null }

  # AI 내부 주소 (Service Connect client alias). Core·Worker의 AI_SERVICE_URL
  ai_service_url = "http://ai:${local.service_defs.ai.port}"

  # ── 비밀값 (SSM SecureString, 사람이 put-parameter로 넣는다) ──────
  # config.py의 SecretStr 전부: DATABASE_URL, REDIS_URL, JWT_SECRET, GOOGLE_CLIENT_SECRET, INTERNAL_API_TOKEN, LLM_API_KEY
  # REDIS_URL만 Terraform이 만든다(자격 증명 없는 엔드포인트 주소라 state에 남아도 된다: secrets.tf)
  secret_names       = distinct(flatten([for def in local.service_defs : def.secrets]))
  human_secret_names = [for name in local.secret_names : name if name != "REDIS_URL"]
  secret_arns = {
    for name in local.secret_names :
    name => "arn:aws:ssm:${var.region}:${local.account_id}:parameter${local.ssm_prefix}/${name}"
  }

  # ── 비밀 아닌 환경 변수 ────────────────────────────────────
  normal_settings = {
    GUEST_RATE_LIMIT_PER_MIN          = "60"
    QUIZ_ANON_RATE_LIMIT_PER_MIN      = "30"
    LIBRARY_SEARCH_RATE_LIMIT_PER_MIN = "30"
    RT_MAX_CONNECTIONS_PER_IP         = "200"
    CONTROL_ROOM_DEMO                 = "0"
  }

  # 발표장: 청중이 공인 IP 하나를 공유하고, k6는 한 머신에서 수천 연결을 연다
  demo_settings = {
    GUEST_RATE_LIMIT_PER_MIN          = "3000"
    QUIZ_ANON_RATE_LIMIT_PER_MIN      = "600"
    LIBRARY_SEARCH_RATE_LIMIT_PER_MIN = "600"
    RT_MAX_CONNECTIONS_PER_IP         = "0"
    CONTROL_ROOM_DEMO                 = "1"
  }

  mail_from = var.mail_from != "" ? var.mail_from : (local.use_domain ? "noreply@${var.domain_name}" : "")

  app_environment_all = merge(
    {
      ENV                     = "prod"
      SERVICE_TZ              = "Asia/Seoul"
      DOMAIN                  = local.site_url
      TRUSTED_PROXY_HOPS      = tostring(var.trusted_proxy_hops)
      AWS_REGION              = var.region
      AI_SERVICE_URL          = local.ai_service_url
      LLM_MODE                = var.llm_mode
      LLM_BASE_URL            = var.llm_base_url
      LLM_MODEL               = var.llm_model
      EMBED_MODEL             = var.embed_model
      EMBED_DIM               = "1536"
      AI_DAILY_BUDGET_TOKENS  = var.ai_daily_budget_tokens
      AI_USER_RPM             = var.ai_user_rpm
      AI_USER_DAILY_LIMIT     = tostring(var.ai_user_daily_limit)
      ADVISOR_USER_DAILY_RUNS = tostring(var.advisor_user_daily_runs)
      GOOGLE_CLIENT_ID        = var.google_client_id
      GOOGLE_REDIRECT_URI     = "${local.site_url}/api/v1/auth/google/callback"
      MAIL_BACKEND            = var.mail_backend
      MAIL_FROM               = local.mail_from
      GB_ANSWER_GRACE_MS      = tostring(var.gb_answer_grace_ms)
    },
    var.demo_mode ? local.demo_settings : local.normal_settings,
    var.extra_environment,
  )

  # 빈 값은 넣지 않는다 (앱 기본값 사용)
  app_environment = { for key, value in local.app_environment_all : key => value if value != "" }
}
