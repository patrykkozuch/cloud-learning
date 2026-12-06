# A worked example: read it top to bottom, then complete the two TODOs.

# A resource block: <type> "<local name>". The address of this one is aws_s3_bucket.first.
resource "aws_s3_bucket" "first" {
  bucket = "tf-first-bucket"

  tags = {
    Project = "cloudlearn"
    # TODO: add a tag ManagedBy with the value "terraform"
  }
}

# Outputs print values after apply, and other tools can read them with `terraform output`.
output "bucket_name" {
  # TODO: reference the bucket's name instead of the empty string,
  #       e.g. aws_s3_bucket.first.<attribute> (try Ctrl+Space after the dot)
  value = ""
}
