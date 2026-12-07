# ---------------------------------------------------------------- 1. the file system

resource "aws_efs_file_system" "uploads" {
  creation_token   = "saa-uploads"
  performance_mode = "generalPurpose"
  throughput_mode  = "bursting"

  # TODO: encrypt the file system at rest.
  # TODO: the workload is spiky; switch to the throughput mode that scales with it and bills per use.
  # TODO: lifecycle policies - files unread for 30 days go to Infrequent Access, after 90 days
  #       to Archive, and back to Standard on the first access. (One lifecycle_policy block each.)

  tags = {
    Name = "saa-uploads"
  }
}

# Daily backups with AWS Backup's default plan (done for you).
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

# TODO: allow NFS only from the app servers' security group, not from the whole VPC.
resource "aws_vpc_security_group_ingress_rule" "nfs_from_app" {
  security_group_id = aws_security_group.efs.id
  description       = "NFS from the VPC"
  ip_protocol       = "tcp"
  from_port         = 2049
  to_port           = 2049
  cidr_ipv4         = aws_vpc.main.cidr_block
}

# TODO: one mount target per AZ. Servers in AZ b currently mount across AZs (and fail with AZ a).
resource "aws_efs_mount_target" "uploads" {
  file_system_id  = aws_efs_file_system.uploads.id
  subnet_id       = aws_subnet.app["a"].id
  security_groups = [aws_security_group.efs.id]
}

# ---------------------------------------------------------------- 3. application access

# TODO: an access point that puts the application in /uploads as user and group 1001, and
#       creates that directory (owner 1001:1001, permissions 750) if it does not exist.

# TODO: a file system policy that refuses connections without TLS, and lets clients mount and
#       write only through the access point (no root access).
