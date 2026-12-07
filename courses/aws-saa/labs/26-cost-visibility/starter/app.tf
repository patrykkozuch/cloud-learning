# Existing resources. You don't need to change this file.

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
}

# Developers on the orders team work through this role.
resource "aws_iam_role" "developers" {
  name = "saa-developers"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = "arn:aws:iam::${local.account_id}:root" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# The guardrail for runaway spending: no new instances except small burstable ones.
resource "aws_iam_policy" "deny_expensive_launches" {
  name        = "saa-deny-expensive-launches"
  description = "Blocks launching EC2 instances other than small t3 and t4g instances"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "OnlySmallInstances"
      Effect   = "Deny"
      Action   = "ec2:RunInstances"
      Resource = "arn:aws:ec2:*:*:instance/*"
      Condition = {
        StringNotLike = {
          "ec2:InstanceType" = ["t3.micro", "t3.small", "t3.medium", "t4g.micro", "t4g.small", "t4g.medium"]
        }
      }
    }]
  })
}

# AWS Budgets assumes this role to run budget actions. It can attach and detach the guardrail
# policy on the developers role, and nothing else.
resource "aws_iam_role" "budgets_actions" {
  name = "saa-budgets-actions"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "budgets.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
    }]
  })
}

resource "aws_iam_role_policy" "budgets_actions" {
  name = "attach-the-guardrail"
  role = aws_iam_role.budgets_actions.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "AttachOnlyTheGuardrailToDevelopers"
      Effect    = "Allow"
      Action    = ["iam:AttachRolePolicy", "iam:DetachRolePolicy"]
      Resource  = aws_iam_role.developers.arn
      Condition = { ArnEquals = { "iam:PolicyARN" = aws_iam_policy.deny_expensive_launches.arn } }
    }]
  })
}
