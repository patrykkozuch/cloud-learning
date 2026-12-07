# The application the pipeline deploys: a security group and the release number.

variable "release" {
  description = "The release this pipeline deploys"
  type        = string
}

variable "public_ports" {
  description = "Ports open to the whole internet"
  type        = list(number)
  default     = [80, 443]
}

resource "aws_security_group" "web" {
  name        = "pipeline-web"
  description = "Web servers, deployed by the pipeline"
}

resource "aws_vpc_security_group_ingress_rule" "public" {
  for_each = toset([for port in var.public_ports : tostring(port)])

  security_group_id = aws_security_group.web.id
  description       = "Public traffic on port ${each.value}"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = tonumber(each.value)
  to_port           = tonumber(each.value)
}

resource "aws_ssm_parameter" "release" {
  name  = "/pipeline/release"
  type  = "String"
  value = var.release
}
