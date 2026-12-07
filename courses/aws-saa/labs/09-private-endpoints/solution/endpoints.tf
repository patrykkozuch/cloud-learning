# ---------------------------------------------------------------- 1. S3 through a gateway endpoint

resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.us-east-1.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [for table in aws_route_table.private : table.id]
  policy            = data.aws_iam_policy_document.s3_endpoint.json

  tags = {
    Name = "saa-s3"
  }
}

# Through this endpoint, only the artifacts bucket: no copying data to anyone else's bucket.
data "aws_iam_policy_document" "s3_endpoint" {
  statement {
    sid       = "OnlyTheArtifactsBucket"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:ListBucket"]
    resources = [aws_s3_bucket.artifacts.arn, "${aws_s3_bucket.artifacts.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }
  }
}

# ---------------------------------------------------------------- 2. objects only through the endpoint

# Deny object access that does not arrive through the endpoint. Bucket-level actions (such as
# reading or changing this policy) stay possible from outside, so administrators are not locked out.
data "aws_iam_policy_document" "artifacts" {
  statement {
    sid       = "ObjectsOnlyThroughTheEndpoint"
    effect    = "Deny"
    actions   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]
    resources = ["${aws_s3_bucket.artifacts.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "StringNotEquals"
      variable = "aws:SourceVpce"
      values   = [aws_vpc_endpoint.s3.id]
    }
  }
}

resource "aws_s3_bucket_policy" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  policy = data.aws_iam_policy_document.artifacts.json

  depends_on = [aws_s3_bucket_public_access_block.artifacts]
}

# ---------------------------------------------------------------- 3. interface endpoints

locals {
  # Secrets Manager for the database password; the three SSM services for Session Manager.
  interface_services = toset(["secretsmanager", "ssm", "ssmmessages", "ec2messages"])
}

resource "aws_security_group" "endpoints" {
  name        = "saa-endpoints"
  description = "Interface endpoints - HTTPS from the VPC"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "endpoints_https" {
  security_group_id = aws_security_group.endpoints.id
  description       = "HTTPS from inside the VPC"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = aws_vpc.main.cidr_block
}

resource "aws_vpc_endpoint" "interface" {
  for_each = local.interface_services

  vpc_id              = aws_vpc.main.id
  service_name        = "com.amazonaws.us-east-1.${each.key}"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = [for subnet in aws_subnet.private : subnet.id]
  security_group_ids  = [aws_security_group.endpoints.id]
  private_dns_enabled = true

  tags = {
    Name = "saa-${each.key}"
  }
}
