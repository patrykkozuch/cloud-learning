# ---------------------------------------------------------------- orders table

resource "aws_dynamodb_table" "orders" {
  name         = "saa-orders"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "order_id"

  attribute {
    name = "order_id"
    type = "S"
  }
}

# ---------------------------------------------------------------- receipts bucket

resource "aws_s3_bucket" "receipts" {
  bucket        = "saa-orders-receipts"
  force_destroy = true # Lab only: lets Destroy delete the objects too.
}

# Turned off in March so the marketing site could link to sample receipts. The site has kept
# its own copies since April; nobody turned this back on.
resource "aws_s3_bucket_public_access_block" "receipts" {
  bucket                  = aws_s3_bucket.receipts.id
  block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false
}

resource "aws_s3_bucket_policy" "receipts" {
  bucket = aws_s3_bucket.receipts.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "MarketingSamples"
      Effect    = "Allow"
      Principal = "*"
      Action    = "s3:GetObject"
      Resource  = "${aws_s3_bucket.receipts.arn}/samples/*"
    }]
  })

  depends_on = [aws_s3_bucket_public_access_block.receipts]
}

# ---------------------------------------------------------------- jobs queue

resource "aws_sqs_queue" "jobs" {
  name                       = "saa-orders-jobs"
  visibility_timeout_seconds = 120
}
