# Writes the same parameter to two places. The module has no provider blocks: the caller
# decides which regions (or accounts) "primary" and "replica" mean.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.0"
      # TODO: declare the two configurations this module expects: aws.primary and aws.replica
    }
  }
}

variable "name" {
  description = "Name of the parameter"
  type        = string
}

variable "value" {
  description = "Value of the parameter"
  type        = string
}

resource "aws_ssm_parameter" "primary" {
  provider = aws.primary

  name  = var.name
  type  = "String"
  value = var.value
}

resource "aws_ssm_parameter" "replica" {
  provider = aws.replica

  name  = var.name
  type  = "String"
  value = var.value
}

output "arns" {
  value = [aws_ssm_parameter.primary.arn, aws_ssm_parameter.replica.arn]
}
