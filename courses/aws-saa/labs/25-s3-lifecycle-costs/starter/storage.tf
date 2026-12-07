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

# TODO (steps 1-3): a lifecycle configuration for the logs bucket.

# Customer documents (invoices, delivery notes): most are never opened again, some are
# downloaded years later, and nobody can say which.
resource "aws_s3_bucket" "documents" {
  bucket        = "saa-orders-documents"
  force_destroy = true # Lab only: lets Destroy delete the objects too.
}

# Someone turned on the archive tiers "to save money".
# TODO (step 4): customers must be able to download every document immediately.
resource "aws_s3_bucket_intelligent_tiering_configuration" "documents" {
  bucket = aws_s3_bucket.documents.id
  name   = "archive-everything"

  tiering {
    access_tier = "ARCHIVE_ACCESS"
    days        = 90
  }

  tiering {
    access_tier = "DEEP_ARCHIVE_ACCESS"
    days        = 180
  }
}
