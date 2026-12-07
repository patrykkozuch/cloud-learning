# The bucket for the audit trail's log files exists already.
resource "aws_s3_bucket" "audit" {
  bucket        = "saa-orders-audit-logs"
  force_destroy = true # Lab only: lets Destroy delete the log files too.
}

resource "aws_s3_bucket_public_access_block" "audit" {
  bucket                  = aws_s3_bucket.audit.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# TODO (step 6): the bucket policy that lets CloudTrail write here, and the trail.
