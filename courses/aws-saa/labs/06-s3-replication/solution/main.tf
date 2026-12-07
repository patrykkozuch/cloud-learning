# Order exports land in the primary bucket, in us-east-1.
resource "aws_s3_bucket" "primary" {
  bucket = "saa-orders-primary"

  # Lab only: lets Destroy delete the bucket even if it still holds objects.
  force_destroy = true
}

resource "aws_s3_bucket_versioning" "primary" {
  bucket = aws_s3_bucket.primary.id

  versioning_configuration {
    status = "Enabled"
  }
}

# 1. The disaster recovery bucket, in us-west-2. `provider = aws.dr` picks the second
#    provider configuration in providers.tf. A bucket cannot move between Regions later:
#    changing this means a new bucket.
resource "aws_s3_bucket" "dr" {
  provider      = aws.dr
  bucket        = "saa-orders-dr"
  force_destroy = true
}

# 2. Replication needs versioning on the destination bucket too.
resource "aws_s3_bucket_versioning" "dr" {
  provider = aws.dr
  bucket   = aws_s3_bucket.dr.id

  versioning_configuration {
    status = "Enabled"
  }
}

# 3. The role that S3 assumes to copy objects.
data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["s3.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "replication" {
  name               = "saa-orders-replication"
  assume_role_policy = data.aws_iam_policy_document.trust.json
}

data "aws_iam_policy_document" "replication" {
  # Read the replication rules and list the source bucket.
  statement {
    actions   = ["s3:GetReplicationConfiguration", "s3:ListBucket"]
    resources = [aws_s3_bucket.primary.arn]
  }

  # Read every version of the source objects, with their ACLs and tags.
  statement {
    actions = [
      "s3:GetObjectVersionForReplication",
      "s3:GetObjectVersionAcl",
      "s3:GetObjectVersionTagging",
    ]
    resources = ["${aws_s3_bucket.primary.arn}/*"]
  }

  # Write copies, delete markers and tags into the DR bucket's objects.
  statement {
    actions   = ["s3:ReplicateObject", "s3:ReplicateDelete", "s3:ReplicateTags"]
    resources = ["${aws_s3_bucket.dr.arn}/*"]
  }
}

resource "aws_iam_role_policy" "replication" {
  name   = "replicate-orders"
  role   = aws_iam_role.replication.id
  policy = data.aws_iam_policy_document.replication.json
}

# 4. The replication rule, on the source bucket.
resource "aws_s3_bucket_replication_configuration" "orders" {
  bucket = aws_s3_bucket.primary.id
  role   = aws_iam_role.replication.arn

  rule {
    id       = "exports-to-dr"
    status   = "Enabled"
    priority = 1

    filter {
      prefix = "exports/"
    }

    delete_marker_replication {
      status = "Enabled"
    }

    destination {
      bucket        = aws_s3_bucket.dr.arn
      storage_class = "STANDARD_IA"

      replication_time {
        status = "Enabled"
        time {
          minutes = 15
        }
      }

      metrics {
        status = "Enabled"
        event_threshold {
          minutes = 15
        }
      }
    }
  }

  # Replication can only be configured once both buckets are versioned.
  depends_on = [aws_s3_bucket_versioning.primary, aws_s3_bucket_versioning.dr]
}
