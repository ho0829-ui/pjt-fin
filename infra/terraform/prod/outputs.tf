output "site_url" {
  description = "서비스 주소 (DOMAIN 환경 변수와 같음)"
  value       = local.site_url
}

output "cloudfront_domain_name" {
  value = aws_cloudfront_distribution.this.domain_name
}

output "cloudfront_distribution_id" {
  value = aws_cloudfront_distribution.this.id
}

output "alb_dns_name" {
  description = "직접 접근은 보안 그룹이 막는다 (CloudFront 엣지만 허용)"
  value       = aws_lb.this.dns_name
}

output "ecs_cluster" {
  value = aws_ecs_cluster.this.name
}

output "ecs_services" {
  value = { for svc, mod in module.service : svc => mod.service_name }
}

output "ecr_repositories" {
  value = { for image, repo in aws_ecr_repository.this : image => repo.repository_url }
}

output "web_bucket" {
  value = aws_s3_bucket.web.bucket
}

output "rds_instance_id" {
  value = aws_db_instance.this.identifier
}

output "rds_endpoint" {
  description = "DATABASE_URL 호스트 (프라이빗)"
  value       = aws_db_instance.this.address
}

output "redis_endpoint" {
  value = aws_elasticache_replication_group.this.primary_endpoint_address
}

output "database_url_template" {
  description = "SSM DATABASE_URL 값의 모양. <DB_PASSWORD>만 바꿔 넣는다 (README 4단계)"
  value       = "postgres://${var.db_username}:<DB_PASSWORD>@${aws_db_instance.this.address}:5432/${var.db_name}?sslmode=require"
}

output "ssm_parameters_to_create" {
  description = "사람이 aws ssm put-parameter로 만들어야 하는 SecureString 이름 (REDIS_URL은 Terraform이 만든다)"
  value       = [for name in local.human_secret_names : "${local.ssm_prefix}/${name}"]
}

output "scale" {
  description = "적용된 서비스 크기 (scale_profile + services 덮어쓰기)"
  value       = local.scale
}

output "app_environment" {
  description = "태스크 정의 환경 변수 (비밀 아님): django = web·worker·beat, ai = ai-proxy"
  value = {
    django = local.django_environment
    ai     = local.ai_environment
  }
}

output "github_deploy_role_arn" {
  value = aws_iam_role.github_deploy.arn
}

output "github_variables" {
  description = "GitHub 저장소 Variables(비밀 아님)로 등록할 값: README 7단계"
  value = {
    AWS_REGION                 = var.region
    AWS_DEPLOY_ROLE_ARN        = aws_iam_role.github_deploy.arn
    ECR_REGISTRY               = "${local.account_id}.dkr.ecr.${var.region}.amazonaws.com"
    ECR_REPOSITORY_PREFIX      = local.name
    ECS_CLUSTER                = aws_ecs_cluster.this.name
    ECS_SERVICE_PREFIX         = local.name
    WEB_BUCKET                 = aws_s3_bucket.web.bucket
    CLOUDFRONT_DISTRIBUTION_ID = aws_cloudfront_distribution.this.id
    SITE_URL                   = local.site_url
  }
}
