variable "name" {
  description = "ECS 서비스·태스크 정의 패밀리 이름 (예: campus-prod-web)"
  type        = string
}

variable "container_name" {
  description = "앱 컨테이너 이름 (배포 워크플로가 이 이름으로 이미지를 바꾼다)"
  type        = string
}

variable "image" {
  description = "Terraform이 등록하는 태스크 정의의 이미지. 실제 배포 이미지는 deploy 워크플로가 새 리비전으로 바꾼다"
  type        = string
}

variable "cluster_arn" {
  type = string
}

variable "region" {
  type = string
}

variable "cpu" {
  description = "태스크 CPU 단위 (256 = 0.25 vCPU)"
  type        = number
}

variable "memory" {
  description = "태스크 메모리 MiB (Fargate CPU별 허용 조합만)"
  type        = number
}

variable "desired_count" {
  type = number
}

variable "container_port" {
  description = "앱이 듣는 포트. null이면 포트 매핑 없음(Worker)"
  type        = number
  default     = null
}

variable "environment" {
  description = "비밀이 아닌 환경 변수"
  type        = map(string)
  default     = {}
}

variable "secrets" {
  description = "환경 변수 이름 → SSM 파라미터 ARN (값은 Terraform이 읽지 않는다)"
  type        = map(string)
  default     = {}
}

variable "execution_role_arn" {
  type = string
}

variable "task_role_arn" {
  type = string
}

variable "log_retention_days" {
  type = number
}

variable "subnet_ids" {
  type = list(string)
}

variable "security_group_ids" {
  type = list(string)
}

variable "assign_public_ip" {
  description = "NAT 없이 ECR·외부 API에 나가려면 true (퍼블릭 서브넷)"
  type        = bool
  default     = true
}

variable "target_group_arn" {
  description = "ALB 대상 그룹. null이면 로드 밸런서 없음"
  type        = string
  default     = null
}

variable "health_check_grace_period_seconds" {
  type    = number
  default = 60
}

variable "stop_timeout" {
  description = "SIGTERM 뒤 SIGKILL까지 기다리는 초 (Fargate 최대 120)"
  type        = number
}

variable "service_connect_namespace_arn" {
  description = "Service Connect 네임스페이스. null이면 Service Connect를 켜지 않는다"
  type        = string
  default     = null
}

variable "service_connect_server" {
  description = "이 서비스를 Service Connect 서버로 노출할 때 (discovery_name = 내부 DNS 이름)"
  type = object({
    discovery_name              = string
    per_request_timeout_seconds = number
    idle_timeout_seconds        = number
  })
  default = null
}

variable "enable_execute_command" {
  type    = bool
  default = false
}

variable "cpu_architecture" {
  type    = string
  default = "X86_64"
}

variable "command" {
  description = "컨테이너 명령 (null이면 이미지 CMD). 같은 backend 이미지로 web·worker·beat를 나눈다"
  type        = list(string)
  default     = null
}

variable "health_command" {
  description = "컨테이너 상태 검사 명령 (ECS healthCheck, [\"CMD\", ...]). null이면 없음"
  type        = list(string)
  default     = null
}

variable "deployment_minimum_healthy_percent" {
  description = "배포 중 유지할 최소 비율. 겹쳐 돌면 안 되는 서비스(beat)는 0"
  type        = number
  default     = 100
}

variable "deployment_maximum_percent" {
  description = "배포 중 최대 비율. 겹쳐 돌면 안 되는 서비스(beat)는 100 (옛 태스크를 먼저 멈춘다)"
  type        = number
  default     = 200
}
