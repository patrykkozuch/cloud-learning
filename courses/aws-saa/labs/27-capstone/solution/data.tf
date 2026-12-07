# The team's own key for orders, receipts and jobs.
resource "aws_kms_key" "orders" {
  description             = "Order platform data"
  enable_key_rotation     = true
  deletion_window_in_days = 7 # Lab only: the minimum. Production keys keep the default 30 days.
}

resource "aws_kms_alias" "orders" {
  name          = "alias/saa-orders-data"
  target_key_id = aws_kms_key.orders.key_id
}

# ---------------------------------------------------------------- orders table

resource "aws_dynamodb_table" "orders" {
  name         = "saa-orders"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "order_id"

  attribute {
    name = "order_id"
    type = "S"
  }

  server_side_encryption {
    enabled     = true
    kms_key_arn = aws_kms_key.orders.arn
  }

  point_in_time_recovery {
    enabled = true
  }
}

# ---------------------------------------------------------------- receipts bucket

resource "aws_s3_bucket" "receipts" {
  bucket        = "saa-orders-receipts"
  force_destroy = true # Lab only: lets Destroy delete the objects too.
}

resource "aws_s3_bucket_public_access_block" "receipts" {
  bucket                  = aws_s3_bucket.receipts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "receipts" {
  bucket = aws_s3_bucket.receipts.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "receipts" {
  bucket = aws_s3_bucket.receipts.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.orders.arn
    }

    # One data key per bucket instead of one KMS call per object: far fewer KMS requests.
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_policy" "receipts" {
  bucket = aws_s3_bucket.receipts.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.receipts.arn, "${aws_s3_bucket.receipts.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })

  depends_on = [aws_s3_bucket_public_access_block.receipts]
}

resource "aws_s3_bucket_lifecycle_configuration" "receipts" {
  bucket = aws_s3_bucket.receipts.id

  rule {
    id     = "age-receipts"
    status = "Enabled"
    filter {}

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    noncurrent_version_expiration {
      noncurrent_days = 30
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  depends_on = [aws_s3_bucket_versioning.receipts]
}

# ---------------------------------------------------------------- jobs queue

resource "aws_sqs_queue" "jobs_dlq" {
  name                      = "saa-orders-jobs-dlq"
  message_retention_seconds = 1209600 # 14 days to investigate failed jobs
  kms_master_key_id         = aws_kms_key.orders.arn
}

resource "aws_sqs_queue" "jobs" {
  name                       = "saa-orders-jobs"
  visibility_timeout_seconds = 120
  kms_master_key_id          = aws_kms_key.orders.arn

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.jobs_dlq.arn
    maxReceiveCount     = 5
  })
}
