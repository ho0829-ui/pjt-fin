output "state_bucket" {
  description = "본 구성의 backend.hcl `bucket`"
  value       = aws_s3_bucket.state.bucket
}

output "lock_table" {
  description = "본 구성의 backend.hcl `dynamodb_table`"
  value       = aws_dynamodb_table.lock.name
}

output "backend_hcl" {
  description = "infra/terraform/prod/backend.hcl 에 그대로 붙여 넣을 내용"
  value       = <<-EOT
    bucket         = "${aws_s3_bucket.state.bucket}"
    key            = "prod/terraform.tfstate"
    region         = "${var.region}"
    dynamodb_table = "${aws_dynamodb_table.lock.name}"
    encrypt        = true
  EOT
}
