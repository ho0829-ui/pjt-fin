# infra — 인프라 🔒

소유: A 최재호 (F-INFRA).
먼저 읽기: 루트 `CLAUDE.md`, `docs/spec/02-architecture.md`, `docs/handoff-checklist.md` §1·§5

## 규칙
- `terraform apply/destroy`, AWS 리소스 생성·삭제는 **사람이 직접** 실행한다. 에이전트는 `terraform fmt/validate/plan`까지만
- 상태 파일은 S3 백엔드 + DynamoDB 잠금. `*.tfstate`, `*.tfvars`는 커밋하지 않는다 (`*.tfvars.example`만)
- NAT Gateway를 만들지 않는다. Fargate는 퍼블릭 서브넷 + 보안 그룹 + 퍼블릭 IP로 ECR에서 이미지를 받는다
- 크기는 변수로 조절한다 (`task_count`, `cpu`, `memory`): 평소 최소, 부하 테스트·발표 때만 확장하고 끝나면 바로 축소
- CloudWatch 로그 보존 기간을 명시한다 (예: 7일)
- CloudFront: `/` → S3, `/api/*` `/ai/*` `/rt/*` → ALB (캐시 끔, Authorization 헤더·쿠키 전달). **`/ai/v1/internal/*`는 403**
- 서비스 간 호출(Worker → AI 내부 API)은 ECS Service Connect 내부 주소로 한다. ALB·CloudFront를 거치지 않는다
- ACM 인증서: CloudFront용은 `us-east-1`, ALB용은 `ap-northeast-2`
- 비밀값은 SSM Parameter Store 또는 Secrets Manager에 두고 태스크 정의에서 참조한다. 코드·tfvars에 넣지 않는다
