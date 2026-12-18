# RDS PostgreSQL 16 + ElastiCache Redis 7 — 프라이빗 서브넷, 서비스 보안 그룹에서만 접근
#
# DB 비밀번호가 Terraform state에 남지 않게 한다:
#   1) 처음 만들 때 manage_master_user_password = true → RDS가 임의 비밀번호를 Secrets Manager에 둔다
#      (Terraform은 값을 모른다)
#   2) 사람이 곧바로 `aws rds modify-db-instance --no-manage-master-user-password --master-user-password ...`로
#      직접 정한 비밀번호로 바꾸고, 같은 값으로 SSM DATABASE_URL을 만든다 (README 4단계).
#      RDS 관리형 비밀번호는 7일마다 자동 교체되어 DATABASE_URL(문자열 하나)과 어긋나므로 쓰지 않는다.
#   3) 이후 Terraform은 비밀번호 관련 속성을 무시한다(ignore_changes).
# pgvector·pg_trgm은 RDS PostgreSQL 16 기본 제공 확장이라 마이그레이션(0001)이 CREATE EXTENSION으로 만든다.

resource "aws_db_subnet_group" "this" {
  name       = local.name
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_instance" "this" {
  identifier = local.name

  engine                     = "postgres"
  engine_version             = var.db_engine_version
  auto_minor_version_upgrade = true
  instance_class             = var.db_instance_class

  storage_type          = "gp3"
  allocated_storage     = var.db_allocated_storage
  max_allocated_storage = 0
  storage_encrypted     = true

  db_name                     = var.db_name
  username                    = var.db_username
  manage_master_user_password = true
  port                        = 5432

  db_subnet_group_name   = aws_db_subnet_group.this.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = false
  multi_az               = false
  availability_zone      = var.availability_zones[0]

  backup_retention_period = var.db_backup_retention_days
  backup_window           = "18:00-18:30" # UTC = KST 03:00
  maintenance_window      = "sun:19:00-sun:19:30"
  copy_tags_to_snapshot   = true

  deletion_protection       = var.db_deletion_protection
  skip_final_snapshot       = var.db_skip_final_snapshot
  final_snapshot_identifier = "${local.name}-final"

  # 발표 전 확장·축소를 바로 반영 (단일 AZ라 몇 분 중단된다: README)
  apply_immediately = true

  performance_insights_enabled = false

  lifecycle {
    ignore_changes = [manage_master_user_password, password]
  }
}

resource "aws_elasticache_subnet_group" "this" {
  name       = local.name
  subnet_ids = aws_subnet.private[*].id
}

# 노드 1개 복제 그룹 (단일 aws_elasticache_cluster는 저장 암호화를 못 켠다)
resource "aws_elasticache_replication_group" "this" {
  replication_group_id = local.name
  description          = "${local.name} cache, rate limits, Channels layer, Celery broker"

  engine               = "redis"
  engine_version       = var.redis_engine_version
  node_type            = var.redis_node_type
  parameter_group_name = "default.redis7"
  port                 = 6379

  num_cache_clusters          = 1
  automatic_failover_enabled  = false
  multi_az_enabled            = false
  preferred_cache_cluster_azs = [var.availability_zones[0]]

  subnet_group_name  = aws_elasticache_subnet_group.this.name
  security_group_ids = [aws_security_group.redis.id]

  at_rest_encryption_enabled = true
  # 전송 암호화를 켜면 rediss:// + 인증서 검증이 필요하다. 프라이빗 서브넷·SG로 막으므로 1단계는 끈다
  transit_encryption_enabled = false

  snapshot_retention_limit = 0
  maintenance_window       = "sun:19:30-sun:20:30"
  apply_immediately        = true
}

# REDIS_URL: 자격 증명이 없는 내부 주소라 Terraform이 만든다 (나머지 비밀값은 사람이 넣는다)
resource "aws_ssm_parameter" "redis_url" {
  name        = "${local.ssm_prefix}/REDIS_URL"
  description = "ElastiCache primary endpoint (no credentials)"
  type        = "SecureString"
  value       = "redis://${aws_elasticache_replication_group.this.primary_endpoint_address}:6379/0"
}
