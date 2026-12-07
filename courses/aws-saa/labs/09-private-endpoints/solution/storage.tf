# The bucket the application reads build artifacts from and writes reports to (done for you).
resource "aws_s3_bucket" "artifacts" {
  bucket = "saa-app-artifacts"

  # Lab only: lets Destroy delete the bucket even if it still holds objects.
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}
