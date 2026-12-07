# Backups for the order service: daily, kept 35 days, copied to the recovery Region, and
# locked against early deletion.

data "aws_caller_identity" "current" {}

# --- Vaults and their keys -------------------------------------------------------------

resource "aws_kms_key" "backup" {
  description             = "Order service backups"
  enable_key_rotation     = true
  deletion_window_in_days = 7 # Lab only: the minimum. Production keys keep the default 30 days.
}

resource "aws_backup_vault" "orders" {
  name          = "saa-orders-vault"
  kms_key_arn   = aws_kms_key.backup.arn
  force_destroy = true # Lab only: lets Destroy delete the vault with its recovery points.
}

# The recovery Region gets its own key: a key never leaves its Region, and copies are
# re-encrypted with the destination vault's key.
resource "aws_kms_key" "backup_dr" {
  provider                = aws.dr
  description             = "Order service backups (recovery Region)"
  enable_key_rotation     = true
  deletion_window_in_days = 7
}

resource "aws_backup_vault" "orders_dr" {
  provider      = aws.dr
  name          = "saa-orders-dr"
  kms_key_arn   = aws_kms_key.backup_dr.arn
  force_destroy = true
}

# Governance-mode lock: nobody can delete a recovery point before it's 7 days old, and every
# retention must end within 365 days. Adding changeable_for_days would switch to compliance
# mode, which no one, not even the root user, can remove after the cooling-off period.
resource "aws_backup_vault_lock_configuration" "orders" {
  backup_vault_name  = aws_backup_vault.orders.name
  min_retention_days = 7
  max_retention_days = 365
}

# --- Plan and selection ----------------------------------------------------------------

resource "aws_backup_plan" "orders" {
  name = "saa-orders-daily"

  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.orders.name
    schedule          = "cron(0 5 * * ? *)" # every day at 05:00 UTC
    start_window      = 60
    completion_window = 180

    lifecycle {
      delete_after = 35
    }

    copy_action {
      destination_vault_arn = aws_backup_vault.orders_dr.arn

      lifecycle {
        delete_after = 35
      }
    }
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

# Every resource tagged backup = daily joins the plan, including ones created later.
resource "aws_backup_selection" "orders" {
  name         = "saa-orders-tagged"
  plan_id      = aws_backup_plan.orders.id
  iam_role_arn = aws_iam_role.backup.arn

  selection_tag {
    type  = "STRINGEQUALS"
    key   = "backup"
    value = "daily"
  }
}
