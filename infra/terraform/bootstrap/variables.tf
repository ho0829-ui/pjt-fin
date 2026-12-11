variable "region" {
  description = "상태 저장소 리전 (본 구성과 같게)"
  type        = string
  default     = "ap-northeast-2"
}

variable "project" {
  description = "리소스 이름 접두사"
  type        = string
  default     = "campus"
}

variable "state_bucket_name" {
  description = "상태 버킷 이름. 비우면 <project>-tfstate-<계정 ID> (S3 버킷 이름은 전 세계에서 유일해야 한다)"
  type        = string
  default     = ""
}

variable "lock_table_name" {
  description = "DynamoDB 잠금 테이블 이름"
  type        = string
  default     = "campus-tfstate-lock"
}

variable "noncurrent_version_days" {
  description = "이전 state 버전을 보관할 일수 (잘못된 apply에서 되돌릴 여유)"
  type        = number
  default     = 90
}
