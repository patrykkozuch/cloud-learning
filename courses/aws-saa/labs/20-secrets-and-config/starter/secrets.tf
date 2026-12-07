# The order service's configuration today: everything is a plain-text String parameter, and the
# database password is written in this file — so it is also in Git and in the Terraform state.

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
}

# TODO (step 1): a multi-Region customer managed KMS key with automatic rotation, the alias
# alias/saa-orders, and a replica of the key in us-west-2.

# TODO (step 2): move the password to a Secrets Manager secret, then delete this parameter.
resource "aws_ssm_parameter" "db_password" {
  name  = "/saa/orders/db-password"
  type  = "String"
  value = "Orders-2019-Launch!"
}

# TODO (step 3): a SecureString parameter, encrypted with the key, with a generated value.
resource "aws_ssm_parameter" "session_key" {
  name  = "/saa/orders/session-key"
  type  = "String"
  value = "change-me-please"
}

# Settings that aren't secret can stay plain String parameters.
resource "aws_ssm_parameter" "db_host" {
  name  = "/saa/orders/db-host"
  type  = "String"
  value = "orders-db.internal.example"
}

resource "aws_ssm_parameter" "log_level" {
  name  = "/saa/orders/log-level"
  type  = "String"
  value = "info"
}
