# 1. A customer managed KMS key for the records.
#    TODO: AWS should rotate the key material automatically every year.
resource "aws_kms_key" "records" {
  description             = "Encrypts the patient records bucket"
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

# TODO: manage versioning explicitly (aws_s3_bucket_versioning). Object Lock already
#       switched it on, but the lock and lifecycle settings below must depend on it.

# 3. Nothing public, no ACLs: only policies decide who gets in (done for you).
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

# 4. TODO: encrypt every new object with the records key (SSE-KMS), through an S3 Bucket Key.
#    Resource: aws_s3_bucket_server_side_encryption_configuration

# 5. Only TLS connections, for the bucket and for its objects.
data "aws_iam_policy_document" "records" {
  statement {
    sid    = "DenyInsecureTransport"
    effect = "Deny"
    # TODO: which actions, on which resources, for which principals, under which condition?
  }
}

resource "aws_s3_bucket_policy" "records" {
  bucket = aws_s3_bucket.records.id
  policy = data.aws_iam_policy_document.records.json

  # Block Public Access must be in place before the policy is evaluated.
  depends_on = [aws_s3_bucket_public_access_block.records]
}

# 6. TODO: new records cannot be deleted for 30 days, but the compliance officer may override.
#    Resource: aws_s3_bucket_object_lock_configuration (it needs versioning first).

# 7. TODO: old versions move to Glacier Flexible Retrieval ("GLACIER") after 30 days
#    and are deleted after 365 days. Resource: aws_s3_bucket_lifecycle_configuration.
