# ECS Fargate 서비스 하나: 로그 그룹 + 태스크 정의 + 서비스
#
# 태스크 정의의 이미지는 Terraform과 deploy 워크플로가 나눠 맡는다.
# - Terraform: 환경 변수·비밀 참조·크기가 바뀌면 새 리비전을 등록한다 (이미지는 var.image 자리 표시)
# - deploy 워크플로: 패밀리의 최신 리비전을 읽어 이미지만 바꾼 새 리비전을 등록하고 서비스를 갱신한다
# 그래서 서비스의 task_definition은 Terraform이 되돌리지 않도록 ignore_changes에 둔다.
# Terraform에서 환경 변수를 바꾼 뒤에는 deploy 워크플로를 한 번 돌려야 서비스에 반영된다.

terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

locals {
  port_name = "http"

  port_mappings = var.container_port == null ? [] : [
    {
      name          = local.port_name
      containerPort = var.container_port
      protocol      = "tcp"
      appProtocol   = "http"
    }
  ]

  container_base = {
    name      = var.container_name
    image     = var.image
    essential = true

    portMappings = local.port_mappings

    environment = [
      for key in sort(keys(var.environment)) : { name = key, value = var.environment[key] }
    ]

    secrets = [
      for key in sort(keys(var.secrets)) : { name = key, valueFrom = var.secrets[key] }
    ]

    stopTimeout = var.stop_timeout

    # Daphne WebSocket 1만 연결을 위해 파일 디스크립터 상한을 명시 (다른 서비스도 같은 값)
    ulimits = [
      { name = "nofile", softLimit = 65535, hardLimit = 65535 }
    ]

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.this.name
        awslogs-region        = var.region
        awslogs-stream-prefix = var.container_name
        # 로그 전송이 막혀도 앱이 멈추지 않게
        mode            = "non-blocking"
        max-buffer-size = "25m"
      }
    }
  }

  # command: null이면 이미지 CMD. health_command: ALB가 없는 서비스(ai)의 컨테이너 상태 검사
  container = merge(
    local.container_base,
    var.command == null ? {} : { command = var.command },
    var.health_command == null ? {} : {
      healthCheck = {
        command     = var.health_command
        interval    = 15
        timeout     = 5
        retries     = 3
        startPeriod = 20
      }
    },
  )
}

resource "aws_cloudwatch_log_group" "this" {
  name              = "/ecs/${var.name}"
  retention_in_days = var.log_retention_days
}

resource "aws_ecs_task_definition" "this" {
  family                   = var.name
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = tostring(var.cpu)
  memory                   = tostring(var.memory)
  execution_role_arn       = var.execution_role_arn
  task_role_arn            = var.task_role_arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = var.cpu_architecture
  }

  container_definitions = jsonencode([local.container])

  # 새 리비전을 등록해도 이전 리비전을 INACTIVE로 만들지 않는다 (배포 롤백·회로 차단기가 쓸 수 있게)
  skip_destroy = true
}

resource "aws_ecs_service" "this" {
  name                   = var.name
  cluster                = var.cluster_arn
  task_definition        = aws_ecs_task_definition.this.arn
  desired_count          = var.desired_count
  launch_type            = "FARGATE"
  platform_version       = "LATEST"
  enable_execute_command = var.enable_execute_command
  propagate_tags         = "SERVICE"

  deployment_minimum_healthy_percent = var.deployment_minimum_healthy_percent
  deployment_maximum_percent         = var.deployment_maximum_percent

  # 새 태스크가 계속 실패하면 배포를 멈추고 이전 리비전으로 되돌린다
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  health_check_grace_period_seconds = var.target_group_arn == null ? null : var.health_check_grace_period_seconds

  network_configuration {
    subnets          = var.subnet_ids
    security_groups  = var.security_group_ids
    assign_public_ip = var.assign_public_ip
  }

  dynamic "load_balancer" {
    for_each = var.target_group_arn == null ? [] : [var.target_group_arn]
    content {
      target_group_arn = load_balancer.value
      container_name   = var.container_name
      container_port   = var.container_port
    }
  }

  dynamic "service_connect_configuration" {
    for_each = var.service_connect_namespace_arn == null ? [] : [var.service_connect_namespace_arn]
    content {
      enabled   = true
      namespace = service_connect_configuration.value

      dynamic "service" {
        for_each = var.service_connect_server == null ? [] : [var.service_connect_server]
        content {
          port_name      = local.port_name
          discovery_name = service.value.discovery_name

          client_alias {
            port     = var.container_port
            dns_name = service.value.discovery_name
          }

          # HTTP 모드 기본 요청 제한(15초)은 지도교수 실행·임베딩 같은 긴 내부 호출을 끊는다
          timeout {
            per_request_timeout_seconds = service.value.per_request_timeout_seconds
            idle_timeout_seconds        = service.value.idle_timeout_seconds
          }
        }
      }

      log_configuration {
        log_driver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.this.name
          awslogs-region        = var.region
          awslogs-stream-prefix = "service-connect"
        }
      }
    }
  }

  lifecycle {
    # 이미지는 deploy 워크플로가 바꾼다 (모듈 상단 주석)
    ignore_changes = [task_definition]
  }
}
