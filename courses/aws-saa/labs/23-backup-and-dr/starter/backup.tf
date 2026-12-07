# A first attempt at backups for the order service. Complete the TODOs (steps 1 to 6 in the
# README).

data "aws_caller_identity" "current" {}

# TODO (step 1): encrypt the vault with a customer managed KMS key of its own.
resource "aws_backup_vault" "orders" {
  name          = "saa-orders-vault"
  force_destroy = true # Lab only: lets Destroy delete the vault with its recovery points.
}

# TODO (step 2): a vault named saa-orders-dr in us-west-2 (provider = aws.dr), encrypted with a
# customer managed key in that Region.

resource "aws_backup_plan" "orders" {
  name = "saa-orders-daily"

  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.orders.name
    schedule          = "cron(0 5 ? * SUN *)" # TODO (step 3): every day at 05:00 UTC

    lifecycle {
      delete_after = 7 # TODO (step 3): keep recovery points for 35 days
    }

    # TODO (step 3): copy every recovery point to the saa-orders-dr vault, kept for 35 days.
  }
}

# The role AWS Backup uses to read the resources it backs up.
resource "aws_iam_role" "backup" {
  name = "saa-orders-backup"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "backup.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "backup" {
  role       = aws_iam_role.backup.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

resource "aws_backup_selection" "orders" {
  name         = "saa-orders-tagged"
  plan_id      = aws_backup_plan.orders.id
  iam_role_arn = aws_iam_role.backup.arn

  # TODO (step 4): select every resource tagged backup = daily instead of a fixed list.
  resources = [aws_dynamodb_table.sessions.arn]
}

# TODO (step 6): lock the vault, so recovery points are kept at least 7 and at most 365 days.
