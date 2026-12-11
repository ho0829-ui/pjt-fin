# ALB: CloudFront만 받는다(보안 그룹 = CloudFront 관리형 접두사 목록).
# 경로 규칙 /api/* → Core, /ai/* → AI, /rt/* → Realtime. /ai/v1/internal/* 는 ALB에서도 403
# (CloudFront 함수가 1차로 막고, 다른 CloudFront 배포를 거쳐 들어와도 여기서 막힌다. D30 2겹째의 보강).

locals {
  alb_listener_port = local.use_domain ? 443 : 80

  json_error = {
    forbidden = jsonencode({ error = { code = "FORBIDDEN", message = "접근할 수 없는 경로예요.", details = {}, trace_id = "" } })
    not_found = jsonencode({ error = { code = "NOT_FOUND", message = "찾을 수 없어요.", details = {}, trace_id = "" } })
  }
}

resource "aws_lb" "this" {
  name               = local.name
  internal           = false
  load_balancer_type = "application"
  security_groups    = [aws_security_group.alb.id]
  subnets            = aws_subnet.public[*].id

  # WebSocket 유휴 75초(클라이언트 ping 25초)보다 길게
  idle_timeout = var.alb_idle_timeout

  drop_invalid_header_fields = true
  enable_http2               = true
  # CloudFront가 붙인 X-Forwarded-For 뒤에 CloudFront 엣지 IP를 덧붙인다 → TRUSTED_PROXY_HOPS = 2
  xff_header_processing_mode = "append"
}

resource "aws_lb_target_group" "this" {
  for_each = local.http_services

  name        = "${local.name}-${each.key}"
  port        = each.value.port
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.this.id

  # ECS는 이 시간이 끝난 뒤 SIGTERM을 보낸다. Realtime은 이 시간이 끝날 때 ALB가 남은 WebSocket을 끊는다
  # (README "WebSocket 끊김"). AI는 진행 중인 SSE 스트림이 끝날 시간을 준다
  deregistration_delay = var.deregistration_delay_seconds[each.key]

  health_check {
    path                = each.value.health_path
    matcher             = "200"
    interval            = 15
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

resource "aws_lb_listener" "this" {
  load_balancer_arn = aws_lb.this.arn
  port              = local.alb_listener_port
  protocol          = local.use_domain ? "HTTPS" : "HTTP"
  ssl_policy        = local.use_domain ? "ELBSecurityPolicy-TLS13-1-2-2021-06" : null
  certificate_arn   = local.use_domain ? aws_acm_certificate_validation.alb[0].certificate_arn : null

  default_action {
    type = "fixed-response"

    fixed_response {
      content_type = "application/json"
      message_body = local.json_error.not_found
      status_code  = "404"
    }
  }
}

resource "aws_lb_listener_rule" "block_internal" {
  listener_arn = aws_lb_listener.this.arn
  priority     = 10

  action {
    type = "fixed-response"

    fixed_response {
      content_type = "application/json"
      message_body = local.json_error.forbidden
      status_code  = "403"
    }
  }

  condition {
    path_pattern {
      values = ["/ai/v1/internal", "/ai/v1/internal/*"]
    }
  }
}

resource "aws_lb_listener_rule" "service" {
  for_each = local.http_services

  listener_arn = aws_lb_listener.this.arn
  priority     = each.value.rule_priority

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.this[each.key].arn
  }

  condition {
    path_pattern {
      values = [each.value.path_pattern]
    }
  }
}
