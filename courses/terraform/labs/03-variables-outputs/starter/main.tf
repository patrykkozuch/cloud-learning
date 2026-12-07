resource "aws_s3_bucket" "data" {
  # TODO: build the name from the variable: app-<environment>-data
  bucket = "app-data"

  tags = {
    Environment = var.environment
  }
}
