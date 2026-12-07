# 1. A customer managed KMS key for the records, rotated automatically.
resource "aws_kms_key" "records" {
  description             = "Encrypts the patient records bucket"
  enable_key_rotation     = true
  deletion_window_in_days = 7
}

resource "aws_kms_alias" "records" {
  name          = "alias/saa-records"
  target_key_id = aws_kms_key.records.key_id
}

# 2. The bucket. Object Lock is switched on when the bucket is created.
resource "aws_s3_bucket" "records" {
  bucket              = "saa-patient-records"
  object_lock_enabled = true

  # Lab only: lets Destroy empty the bucket, bypassing governance-mode locks.
  force_destroy = true
}

resource "aws_s3_bucket_versioning" "records" {
  bucket = aws_s3_bucket.records.id

  versioning_configuration {
    status = "Enabled"
  }
}

# 3. Nothing public, no ACLs: only policies decide who gets in.
resource "aws_s3_bucket_public_access_block" "records" {
  bucket                  = aws_s3_bucket.records.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "records" {
  bucket = aws_s3_bucket.records.id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

# 4. Every new object is encrypted with the records key, through an S3 Bucket Key.
resource "aws_s3_bucket_server_side_encryption_configuration" "records" {
  bucket = aws_s3_bucket.records.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.records.arn
    }
    bucket_key_enabled = true
  }
}

# 5. Only TLS connections, for the bucket and for its objects.
data "aws_iam_policy_document" "records" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.records.arn, "${aws_s3_bucket.records.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "records" {
  bucket = aws_s3_bucket.records.id
  policy = data.aws_iam_policy_document.records.json

  # Block Public Access must be in place before the policy is evaluated.
  depends_on = [aws_s3_bucket_public_access_block.records]
}

# 6. New records cannot be deleted for 30 days; the compliance officer may override.
resource "aws_s3_bucket_object_lock_configuration" "records" {
  bucket = aws_s3_bucket.records.id

  rule {
    default_retention {
      mode = "GOVERNANCE"
      days = 30
    }
  }

  depends_on = [aws_s3_bucket_versioning.records]
}

# 7. Old versions move to Glacier Flexible Retrieval after 30 days and are deleted after a year.
resource "aws_s3_bucket_lifecycle_configuration" "records" {
  bucket = aws_s3_bucket.records.id

  rule {
    id     = "old-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_transition {
      noncurrent_days = 30
      storage_class   = "GLACIER"
    }

    noncurrent_version_expiration {
      noncurrent_days = 365
    }
  }

  depends_on = [aws_s3_bucket_versioning.records]
}
