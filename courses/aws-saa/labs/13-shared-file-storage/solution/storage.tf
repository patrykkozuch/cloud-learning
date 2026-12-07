# ---------------------------------------------------------------- 1. the file system

resource "aws_efs_file_system" "uploads" {
  creation_token   = "saa-uploads"
  encrypted        = true
  performance_mode = "generalPurpose"
  throughput_mode  = "elastic"

  # Files nobody opened for 30 days move to Infrequent Access, after 90 days to Archive,
  # and back to Standard as soon as someone reads them again.
  lifecycle_policy {
    transition_to_ia = "AFTER_30_DAYS"
  }

  lifecycle_policy {
    transition_to_archive = "AFTER_90_DAYS"
  }

  lifecycle_policy {
    transition_to_primary_storage_class = "AFTER_1_ACCESS"
  }

  tags = {
    Name = "saa-uploads"
  }
}

# Daily backups with AWS Backup's default plan.
resource "aws_efs_backup_policy" "uploads" {
  file_system_id = aws_efs_file_system.uploads.id

  backup_policy {
    status = "ENABLED"
  }
}

# ---------------------------------------------------------------- 2. network access

resource "aws_security_group" "efs" {
  name        = "saa-files-efs"
  description = "EFS mount targets - NFS from the app servers"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "nfs_from_app" {
  security_group_id            = aws_security_group.efs.id
  description                  = "NFS from the app servers"
  ip_protocol                  = "tcp"
  from_port                    = 2049
  to_port                      = 2049
  referenced_security_group_id = aws_security_group.app.id
}

# One mount target per AZ, so each server mounts through its own AZ.
resource "aws_efs_mount_target" "uploads" {
  for_each = aws_subnet.app

  file_system_id  = aws_efs_file_system.uploads.id
  subnet_id       = each.value.id
  security_groups = [aws_security_group.efs.id]
}

# ---------------------------------------------------------------- 3. application access

# The application always enters at /uploads as user and group 1001, whatever its local user is.
resource "aws_efs_access_point" "app" {
  file_system_id = aws_efs_file_system.uploads.id

  posix_user {
    uid = 1001
    gid = 1001
  }

  root_directory {
    path = "/uploads"

    creation_info {
      owner_uid   = 1001
      owner_gid   = 1001
      permissions = "750"
    }
  }

  tags = {
    Name = "saa-uploads-app"
  }
}

# Clients must use TLS, and must come through the access point.
data "aws_iam_policy_document" "uploads" {
  statement {
    sid       = "DenyUnencryptedTransport"
    effect    = "Deny"
    actions   = ["*"]
    resources = [aws_efs_file_system.uploads.arn]

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }

  statement {
    sid       = "AllowAppThroughAccessPoint"
    effect    = "Allow"
    actions   = ["elasticfilesystem:ClientMount", "elasticfilesystem:ClientWrite"]
    resources = [aws_efs_file_system.uploads.arn]

    principals {
      type        = "AWS"
      identifiers = ["*"]
    }

    condition {
      test     = "StringEquals"
      variable = "elasticfilesystem:AccessPointArn"
      values   = [aws_efs_access_point.app.arn]
    }
  }
}

resource "aws_efs_file_system_policy" "uploads" {
  file_system_id = aws_efs_file_system.uploads.id
  policy         = data.aws_iam_policy_document.uploads.json
}
