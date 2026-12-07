# The sales data lake (done for you).

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
}

# One bucket, two zones. raw/ holds the order exports exactly as the shop systems send
# them, one folder per export day. curated/ holds the cleaned Parquet files that a nightly
# ETL job writes, one folder per order day: curated/orders/order_date=2026-12-01/...
resource "aws_s3_bucket" "lake" {
  bucket        = "saa-sales-lake"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket = aws_s3_bucket.lake.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_object" "raw_export" {
  bucket       = aws_s3_bucket.lake.id
  key          = "raw/orders/ingest_date=2026-12-01/orders-0001.csv"
  content_type = "text/csv"
  content      = <<-CSV
    order_id,customer_email,country,total,order_ts
    o-1001,ana@example.com,PL,129.90,2026-12-01T08:12:44Z
    o-1002,ben@example.com,DE,42.00,2026-12-01T09:03:10Z
    o-1003,chloe@example.com,FR,310.25,2026-12-01T11:47:02Z
  CSV
}

# Data analysts query the lake with Athena through this role.
resource "aws_iam_role" "analysts" {
  name = "saa-analysts"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = "arn:aws:iam::${local.account_id}:root" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# The data platform team administers the lake through this role.
resource "aws_iam_role" "lake_admin" {
  name = "saa-lake-admin"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = "arn:aws:iam::${local.account_id}:root" }
      Action    = "sts:AssumeRole"
    }]
  })
}
