resource "aws_s3_bucket" "data" {
  bucket = "app-${var.environment}-data"

  tags = {
    Environment = var.environment
  }
}
