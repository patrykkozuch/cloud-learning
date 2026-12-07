resource "aws_s3_bucket" "lake" {
  bucket        = "saa-clickstream-lake"
  force_destroy = true # Lab only: lets Destroy delete the bucket with its objects.
}

# On-demand capacity follows the traffic; records stay 7 days for replays.
resource "aws_kinesis_stream" "clicks" {
  name             = "saa-clicks"
  retention_period = 168
  encryption_type  = "KMS"
  kms_key_id       = "alias/aws/kinesis"

  stream_mode_details {
    stream_mode = "ON_DEMAND"
  }
}

resource "aws_iam_role" "firehose" {
  name = "saa-clicks-firehose"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "firehose.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "firehose" {
  name = "read-stream-write-lake"
  role = aws_iam_role.firehose.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadClicks"
        Effect   = "Allow"
        Action   = ["kinesis:DescribeStream", "kinesis:GetShardIterator", "kinesis:GetRecords", "kinesis:ListShards"]
        Resource = aws_kinesis_stream.clicks.arn
      },
      {
        Sid      = "DecryptClicks"
        Effect   = "Allow"
        Action   = "kms:Decrypt"
        Resource = "*"
        Condition = {
          StringEquals = { "kms:ViaService" = "kinesis.us-east-1.amazonaws.com" }
        }
      },
      {
        Sid      = "WriteLake"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:AbortMultipartUpload", "s3:GetBucketLocation", "s3:ListBucket"]
        Resource = [aws_s3_bucket.lake.arn, "${aws_s3_bucket.lake.arn}/*"]
      },
    ]
  })
}

resource "aws_kinesis_firehose_delivery_stream" "clicks" {
  name        = "saa-clicks-to-lake"
  destination = "extended_s3"

  kinesis_source_configuration {
    kinesis_stream_arn = aws_kinesis_stream.clicks.arn
    role_arn           = aws_iam_role.firehose.arn
  }

  extended_s3_configuration {
    role_arn   = aws_iam_role.firehose.arn
    bucket_arn = aws_s3_bucket.lake.arn

    # Hive-style date partitions, so query engines can skip the days they don't need.
    prefix              = "raw/clicks/year=!{timestamp:yyyy}/month=!{timestamp:MM}/day=!{timestamp:dd}/"
    error_output_prefix = "errors/clicks/!{firehose:error-output-type}/"

    buffering_interval = 10 # seconds: the dashboard needs events within 15 seconds
    buffering_size     = 64 # MiB: bursts are written as larger files
    compression_format = "GZIP"
  }
}
