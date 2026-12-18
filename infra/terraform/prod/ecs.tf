# ECS Fargate: 클러스터 + Service Connect 네임스페이스 + 서비스 4개 (web·worker·beat·ai, modules/ecs_service)

resource "aws_service_discovery_http_namespace" "this" {
  name        = "${local.name}.internal"
  description = "Service Connect: web/worker -> ai-proxy internal API"
}

resource "aws_ecs_cluster" "this" {
  name = local.name

  setting {
    name  = "containerInsights"
    value = var.container_insights ? "enabled" : "disabled"
  }

  service_connect_defaults {
    namespace = aws_service_discovery_http_namespace.this.arn
  }
}

# ─────────────────────────────────────────────────────────────
# IAM: 실행 역할(이미지 받기·로그·SSM 비밀 읽기) + 태스크 역할(앱이 쓰는 AWS API)
# ─────────────────────────────────────────────────────────────
data "aws_iam_policy_document" "ecs_tasks_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }

    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:ecs:${var.region}:${local.account_id}:*"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${local.name}-ecs-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

resource "aws_iam_role_policy_attachment" "execution_managed" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# SecureString은 AWS 관리형 키(alias/aws/ssm)로 암호화 → kms:Decrypt 권한은 따로 필요 없다
data "aws_iam_policy_document" "execution_ssm" {
  statement {
    sid       = "ReadAppSecrets"
    actions   = ["ssm:GetParameters"]
    resources = ["arn:aws:ssm:${var.region}:${local.account_id}:parameter${local.ssm_prefix}/*"]
  }
}

resource "aws_iam_role_policy" "execution_ssm" {
  name   = "read-app-secrets"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.execution_ssm.json
}

# 태스크 역할: 앱이 AWS API를 직접 쓰지 않는다(메일은 SES SMTP 자격 증명 = SSM 비밀값).
# ECS Exec을 켜면 ssmmessages만 추가한다
resource "aws_iam_role" "task_app" {
  name               = "${local.name}-task-app"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

data "aws_iam_policy_document" "ecs_exec" {
  statement {
    sid = "EcsExec"
    actions = [
      "ssmmessages:CreateControlChannel",
      "ssmmessages:CreateDataChannel",
      "ssmmessages:OpenControlChannel",
      "ssmmessages:OpenDataChannel",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "ecs_exec" {
  count = var.enable_execute_command ? 1 : 0

  name   = "ecs-exec"
  role   = aws_iam_role.task_app.id
  policy = data.aws_iam_policy_document.ecs_exec.json
}

# ─────────────────────────────────────────────────────────────
# 서비스
# ─────────────────────────────────────────────────────────────
module "service" {
  source   = "../modules/ecs_service"
  for_each = local.service_defs

  name           = "${local.name}-${each.key}"
  container_name = each.key
  image          = "${aws_ecr_repository.this[each.value.image].repository_url}:${var.initial_image_tag}"
  command        = each.value.command
  health_command = each.value.health_command
  cluster_arn    = aws_ecs_cluster.this.arn
  region         = var.region

  cpu              = local.scale[each.key].cpu
  memory           = local.scale[each.key].memory
  desired_count    = local.scale[each.key].count
  cpu_architecture = var.cpu_architecture

  container_port = each.value.port
  environment    = each.value.environment
  secrets        = { for name in each.value.secrets : name => local.secret_arns[name] }

  execution_role_arn = aws_iam_role.execution.arn
  task_role_arn      = aws_iam_role.task_app.arn
  log_retention_days = var.log_retention_days

  subnet_ids         = aws_subnet.public[*].id
  security_group_ids = [aws_security_group.services.id]
  assign_public_ip   = true

  target_group_arn = each.value.paths == null ? null : aws_lb_target_group.this[each.key].arn
  stop_timeout     = each.value.stop_timeout

  service_connect_namespace_arn = each.value.service_connect == "none" ? null : aws_service_discovery_http_namespace.this.arn
  service_connect_server = each.value.service_connect != "server" ? null : {
    discovery_name              = each.key
    per_request_timeout_seconds = var.service_connect_timeout_seconds
    idle_timeout_seconds        = var.service_connect_timeout_seconds
  }

  # beat는 겹쳐 돌면 주기 작업이 두 번 실행된다 → 배포 때 옛 태스크를 먼저 멈추고 새 태스크를 띄운다
  deployment_minimum_healthy_percent = each.key == "beat" ? 0 : 100
  deployment_maximum_percent         = each.key == "beat" ? 100 : 200

  enable_execute_command = var.enable_execute_command

  # 대상 그룹이 리스너 규칙에 붙은 뒤에 서비스를 만든다. REDIS_URL 파라미터가 있어야 태스크가 뜬다
  depends_on = [
    aws_lb_listener_rule.service,
    aws_iam_role_policy.execution_ssm,
    aws_iam_role_policy_attachment.execution_managed,
    aws_ssm_parameter.redis_url,
  ]
}
