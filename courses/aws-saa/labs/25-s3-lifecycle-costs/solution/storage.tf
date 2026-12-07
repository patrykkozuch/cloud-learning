# Application logs: written all day, read when troubleshooting, kept for the auditors.
resource "aws_s3_bucket" "logs" {
  bucket        = "saa-orders-logs"
  force_destroy = true # Lab only: lets Destroy delete the objects too.
}

resource "aws_s3_bucket_versioning" "logs" {
  bucket = aws_s3_bucket.logs.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "logs" {
  bucket = aws_s3_bucket.logs.id

  rule {
    id     = "tier-and-expire-logs"
    status = "Enabled"

    # An empty filter applies the rule to every object in the bucket.
    filter {}

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 90
      storage_class = "DEEP_ARCHIVE"
    }

    expiration {
      days = 730
    }

    noncurrent_version_expiration {
      noncurrent_days = 30
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }

  # Rules for noncurrent versions need versioning to be configured first.
  depends_on = [aws_s3_bucket_versioning.logs]
}

# Customer documents (invoices, delivery notes): most are never opened again, some are
# downloaded years later, and nobody can say which.
resource "aws_s3_bucket" "documents" {
  bucket        = "saa-orders-documents"
  force_destroy = true # Lab only: lets Destroy delete the objects too.
}

# Intelligent-Tiering from the first day. Without the optional archive tiers, every object stays
# downloadable in milliseconds.
resource "aws_s3_bucket_lifecycle_configuration" "documents" {
  bucket = aws_s3_bucket.documents.id

  rule {
    id     = "intelligent-tiering"
    status = "Enabled"
    filter {}

    transition {
      days          = 0
      storage_class = "INTELLIGENT_TIERING"
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}
