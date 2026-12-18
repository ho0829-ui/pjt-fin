# 도메인 (선택): domain_name이 비면 이 파일의 리소스는 하나도 만들지 않는다.
# 있으면: 호스티드 존 조회 → ACM 2개(CloudFront용 us-east-1 = <domain>, ALB용 서울 = origin.<domain>, DNS 검증)
#        → 별칭 레코드(<domain> → CloudFront, origin.<domain> → ALB) → SES 도메인 인증(DKIM)
# origin.<domain>이 공개 DNS에 있어도 ALB 보안 그룹이 CloudFront 엣지 외에는 막는다.

data "aws_route53_zone" "this" {
  count = local.use_domain ? 1 : 0

  name         = local.zone_name
  private_zone = false
}

resource "aws_acm_certificate" "cloudfront" {
  count    = local.use_domain ? 1 : 0
  provider = aws.us_east_1

  domain_name       = var.domain_name
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

resource "aws_acm_certificate" "alb" {
  count = local.use_domain ? 1 : 0

  domain_name       = local.origin_host
  validation_method = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

locals {
  cert_validation_options = local.use_domain ? merge(
    { for dvo in aws_acm_certificate.cloudfront[0].domain_validation_options : "cloudfront:${dvo.domain_name}" => dvo },
    { for dvo in aws_acm_certificate.alb[0].domain_validation_options : "alb:${dvo.domain_name}" => dvo },
  ) : {}
}

resource "aws_route53_record" "cert_validation" {
  for_each = local.cert_validation_options

  zone_id         = data.aws_route53_zone.this[0].zone_id
  name            = each.value.resource_record_name
  type            = each.value.resource_record_type
  records         = [each.value.resource_record_value]
  ttl             = 60
  allow_overwrite = true
}

resource "aws_acm_certificate_validation" "cloudfront" {
  count    = local.use_domain ? 1 : 0
  provider = aws.us_east_1

  certificate_arn         = aws_acm_certificate.cloudfront[0].arn
  validation_record_fqdns = [for key, record in aws_route53_record.cert_validation : record.fqdn if startswith(key, "cloudfront:")]
}

resource "aws_acm_certificate_validation" "alb" {
  count = local.use_domain ? 1 : 0

  certificate_arn         = aws_acm_certificate.alb[0].arn
  validation_record_fqdns = [for key, record in aws_route53_record.cert_validation : record.fqdn if startswith(key, "alb:")]
}

resource "aws_route53_record" "site" {
  for_each = local.use_domain ? toset(["A", "AAAA"]) : toset([])

  zone_id = data.aws_route53_zone.this[0].zone_id
  name    = var.domain_name
  type    = each.value

  alias {
    name                   = aws_cloudfront_distribution.this.domain_name
    zone_id                = aws_cloudfront_distribution.this.hosted_zone_id
    evaluate_target_health = false
  }
}

resource "aws_route53_record" "origin" {
  count = local.use_domain ? 1 : 0

  zone_id = data.aws_route53_zone.this[0].zone_id
  name    = local.origin_host
  type    = "A"

  alias {
    name                   = aws_lb.this.dns_name
    zone_id                = aws_lb.this.zone_id
    evaluate_target_health = false
  }
}

# SES 발신 도메인 인증 (DKIM). 샌드박스 해제(운영 전환 신청)는 콘솔에서 사람이 한다: README
resource "aws_sesv2_email_identity" "domain" {
  count = local.use_domain ? 1 : 0

  email_identity = var.domain_name
}

resource "aws_route53_record" "ses_dkim" {
  count = local.use_domain ? 3 : 0

  zone_id = data.aws_route53_zone.this[0].zone_id
  name    = "${aws_sesv2_email_identity.domain[0].dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.domain_name}"
  type    = "CNAME"
  ttl     = 600
  records = ["${aws_sesv2_email_identity.domain[0].dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"]
}
