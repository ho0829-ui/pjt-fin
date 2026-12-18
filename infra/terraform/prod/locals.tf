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

  # 브라우저가 보는 주소: DOMAIN(CORS·WebSocket Origin 검사), Google 리디렉션 URI의 기준
  site_host = local.use_domain ? var.domain_name : aws_cloudfront_distribution.this.domain_name
  site_url  = "https://${local.site_host}"

  # CloudFront는 Host를 오리진 이름으로 바꿔 보낸다(AllViewerExceptHostHeader) → Django가 보는 Host
  alb_origin_host = local.use_domain ? local.origin_host : aws_lb.this.dns_name

  ssm_prefix = var.ssm_prefix != "" ? var.ssm_prefix : "/${var.project}/${var.environment}"

  # ── 이미지 (v2: 2개) ──────────────────────────────────────
  # backend = Django ASGI·Celery worker·beat가 같은 이미지(명령만 다름), ai-proxy = 내부 GMS 프록시
  images = toset(["backend", "ai-proxy"])

  # ── 크기 프로필 ────────────────────────────────────────────
  # cpu 256 = 0.25 vCPU. Fargate 조합: 256 → 512~2048 MiB, 512 → 1024~4096, 1024 → 2048~8192
  # beat는 언제나 0 또는 1 (두 개면 주기 작업이 두 번 돈다)
  # demo: WebSocket 1만 연결 목표(08-performance.md). Daphne 태스크당 약 2,500 연결을 가정해 4개
  scale_profiles = {
    off = {
      web    = { count = 0, cpu = 256, memory = 512 }
      worker = { count = 0, cpu = 256, memory = 512 }
      beat   = { count = 0, cpu = 256, memory = 512 }
      ai     = { count = 0, cpu = 256, memory = 512 }
    }
    min = {
      web    = { count = 1, cpu = 512, memory = 1024 }
      worker = { count = 1, cpu = 256, memory = 1024 }
      beat   = { count = 1, cpu = 256, memory = 512 }
      ai     = { count = 1, cpu = 256, memory = 512 }
    }
    demo = {
      web    = { count = 4, cpu = 1024, memory = 2048 }
      worker = { count = 2, cpu = 512, memory = 1024 }
      beat   = { count = 1, cpu = 256, memory = 512 }
      ai     = { count = 2, cpu = 512, memory = 1024 }
    }
  }

  scale = {
    for svc, preset in local.scale_profiles[var.scale_profile] : svc => {
      count  = coalesce(try(var.services[svc].count, null), preset.count)
      cpu    = coalesce(try(var.services[svc].cpu, null), preset.cpu)
      memory = coalesce(try(var.services[svc].memory, null), preset.memory)
    }
  }

  # ── 비밀값 이름 (SSM SecureString, 사람이 put-parameter로 넣는다) ──────
  # prod.py 필수: DJANGO_SECRET_KEY, JWT_SECRET(32바이트+), DATABASE_URL. live면 INTERNAL_API_TOKEN도 필수
  django_secrets = concat(
    ["DJANGO_SECRET_KEY", "JWT_SECRET", "DATABASE_URL", "REDIS_URL", "INTERNAL_API_TOKEN"],
    var.google_client_id != "" ? ["GOOGLE_CLIENT_SECRET"] : [],
    var.mail_backend == "smtp" ? ["SMTP_USER", "SMTP_PASSWORD"] : [],
  )
  ai_secrets = concat(
    ["REDIS_URL", "INTERNAL_API_TOKEN"],
    var.llm_mode == "live" ? ["LLM_API_KEY"] : [],
  )

  # ── 서비스 정의 ────────────────────────────────────────────
  # command: null이면 Dockerfile CMD (backend = python -m config.daphne_server, ai-proxy = uvicorn)
  # paths: ALB·CloudFront로 받는 경로 (null = 인터넷에 열지 않음). ai-proxy는 내부 전용(D47)
  # stop_timeout: SIGTERM 뒤 강제 종료까지. web = RT_DRAIN_TIMEOUT_SEC(10) + 여유, worker = 진행 중 작업 마무리
  # service_connect: server = 내부 주소 제공(ai), client = 내부 주소 사용(web·worker → ai)
  service_defs = {
    web = {
      image           = "backend"
      command         = null
      port            = 8000
      health_path     = "/api/v1/health"
      health_command  = null
      paths           = ["/api/*", "/ws/*", "/django-admin/*", "/static/*"]
      rule_priority   = 20
      stop_timeout    = 30
      service_connect = "client"
      secrets         = local.django_secrets
      environment     = local.django_environment
      task_role       = "app"
    }
    worker = {
      image           = "backend"
      command         = ["celery", "-A", "config", "worker", "--concurrency", tostring(var.celery_concurrency)]
      port            = null
      health_path     = null
      health_command  = null
      paths           = null
      rule_priority   = null
      stop_timeout    = 60
      service_connect = "client"
      secrets         = local.django_secrets
      environment     = local.django_environment
      task_role       = "app"
    }
    beat = {
      image           = "backend"
      command         = ["celery", "-A", "config", "beat"]
      port            = null
      health_path     = null
      health_command  = null
      paths           = null
      rule_priority   = null
      stop_timeout    = 30
      service_connect = "none"
      secrets         = ["DJANGO_SECRET_KEY", "JWT_SECRET", "DATABASE_URL", "REDIS_URL", "INTERNAL_API_TOKEN"]
      environment     = local.django_environment
      task_role       = "app"
    }
    ai = {
      image           = "ai-proxy"
      command         = null
      port            = 8001
      health_path     = null
      health_command  = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health')"]
      paths           = null
      rule_priority   = null
      stop_timeout    = 60
      service_connect = "server"
      secrets         = local.ai_secrets
      environment     = local.ai_environment
      task_role       = "app"
    }
  }

  alb_services = { for svc, def in local.service_defs : svc => def if def.paths != null }

  # ai-proxy 내부 주소 (Service Connect client alias). Django·Celery의 AI_PROXY_URL
  ai_proxy_url = "http://ai:${local.service_defs.ai.port}"

  secret_names = distinct(flatten([for def in local.service_defs : def.secrets]))
  # REDIS_URL만 Terraform이 만든다(자격 증명 없는 내부 주소라 state에 남아도 된다: data_stores.tf)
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

  # Django·ai-proxy가 같은 값을 써야 하는 것 (예산·모드 — D61). REDIS_KEY_PREFIX는 둘 다 기본값(빈 값)
  shared_environment = {
    SERVICE_TZ             = "Asia/Seoul"
    LOG_LEVEL              = var.log_level
    LLM_MODE               = var.llm_mode
    AI_DAILY_BUDGET_TOKENS = var.ai_daily_budget_tokens
  }

  django_environment_all = merge(
    local.shared_environment,
    {
      DOMAIN                 = local.site_url
      DJANGO_ALLOWED_HOSTS   = local.alb_origin_host
      TRUSTED_PROXY_HOPS     = tostring(var.trusted_proxy_hops)
      AI_PROXY_URL           = local.ai_proxy_url
      AI_USER_RPM            = var.ai_user_rpm
      AI_USER_DAILY_LIMIT    = tostring(var.ai_user_daily_limit)
      GOOGLE_CLIENT_ID       = var.google_client_id
      MAIL_BACKEND           = var.mail_backend
      MAIL_FROM              = local.mail_from
      SMTP_HOST              = var.mail_backend == "smtp" ? "email-smtp.${var.region}.amazonaws.com" : ""
      SMTP_PORT              = var.mail_backend == "smtp" ? "587" : ""
      SMTP_USE_TLS           = var.mail_backend == "smtp" ? "1" : ""
      GB_ANSWER_GRACE_MS     = tostring(var.gb_answer_grace_ms)
      API_DOCS_ENABLED       = var.api_docs_enabled ? "1" : "0"
      CELERY_BEAT_SCHEDULE_FILENAME = "/tmp/celerybeat-schedule"
    },
    var.demo_mode ? local.demo_settings : local.normal_settings,
    var.extra_environment,
  )

  ai_environment_all = merge(
    local.shared_environment,
    {
      LLM_BASE_URL         = var.llm_base_url
      LLM_MODEL            = var.llm_model
      EMBED_MODEL          = var.embed_model
      LLM_REASONING_EFFORT = var.llm_reasoning_effort
    },
  )

  # 빈 값은 넣지 않는다 (앱 기본값 사용)
  django_environment = { for key, value in local.django_environment_all : key => value if value != "" }
  ai_environment     = { for key, value in local.ai_environment_all : key => value if value != "" }
}
