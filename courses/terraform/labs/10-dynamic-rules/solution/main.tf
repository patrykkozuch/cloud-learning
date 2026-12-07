locals {
  is_prod = var.environment == "prod"

  # SSH is for dev only: in prod the "ssh" entry produces no rule.
  ingress_rules = { for name, rule in var.ingress_rules : name => rule if !(local.is_prod && name == "ssh") }
}

resource "aws_security_group" "web" {
  name        = "dynamic-web-${var.environment}"
  description = "Web servers in ${var.environment}"

  dynamic "ingress" {
    for_each = local.ingress_rules

    content {
      description = ingress.key
      from_port   = ingress.value.port
      to_port     = ingress.value.port
      protocol    = "tcp"
      cidr_blocks = ingress.value.cidr_blocks
    }
  }
}

# Production keeps an audit log for a year; dev has none.
resource "aws_cloudwatch_log_group" "audit" {
  count = local.is_prod ? 1 : 0

  name              = "/dynamic-web/${var.environment}/audit"
  retention_in_days = 365
}
