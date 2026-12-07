# Streaming ingestion for clickstream features: a Kinesis data stream for real-time
# consumers, and a Firehose delivery stream that lands cleaned events in S3.

resource "aws_kinesis_stream" "clicks" {
  name             = "clickstream"
  retention_period = 48 # hours: lets consumers replay two days after a bug fix

  stream_mode_details {
    stream_mode = "ON_DEMAND"
  }
}

resource "aws_s3_bucket" "landing" {
  bucket        = "ml-stream-landing"
  force_destroy = true
}

# Firehose writes to S3 with a role it assumes.
data "aws_iam_policy_document" "firehose_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["firehose.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "firehose_s3" {
  statement {
    actions   = ["s3:GetBucketLocation", "s3:ListBucket", "s3:ListBucketMultipartUploads"]
    resources = [aws_s3_bucket.landing.arn]
  }
  statement {
    actions   = ["s3:PutObject", "s3:AbortMultipartUpload", "s3:GetObject"]
    resources = ["${aws_s3_bucket.landing.arn}/*"]
  }
}

resource "aws_iam_role" "firehose" {
  name               = "clicks-firehose"
  assume_role_policy = data.aws_iam_policy_document.firehose_trust.json
}

resource "aws_iam_role_policy" "firehose_s3" {
  name   = "write-landing-bucket"
  role   = aws_iam_role.firehose.id
  policy = data.aws_iam_policy_document.firehose_s3.json
}

resource "aws_kinesis_firehose_delivery_stream" "clicks" {
  name        = "clicks-to-s3"
  destination = "extended_s3"

  extended_s3_configuration {
    role_arn   = aws_iam_role.firehose.arn
    bucket_arn = aws_s3_bucket.landing.arn

    # Hive-style date folders, so Glue and Athena can treat them as partitions.
    prefix              = "clicks/year=!{timestamp:yyyy}/month=!{timestamp:MM}/day=!{timestamp:dd}/"
    error_output_prefix = "errors/!{firehose:error-output-type}/year=!{timestamp:yyyy}/month=!{timestamp:MM}/day=!{timestamp:dd}/"

    compression_format = "GZIP"

    # Zero buffering delivers at once, which keeps the lab fast. In production, buffer for
    # 60 to 300 seconds or several MB to write fewer, larger files.
    buffering_interval = 0
    buffering_size     = 1
  }
}

output "stream_name" {
  value = aws_kinesis_stream.clicks.name
}

output "delivery_stream_name" {
  value = aws_kinesis_firehose_delivery_stream.clicks.name
}

output "landing_bucket" {
  value = aws_s3_bucket.landing.bucket
}
