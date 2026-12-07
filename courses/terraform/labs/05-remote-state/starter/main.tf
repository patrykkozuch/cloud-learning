# Step 1: the bucket that will hold Terraform state. Apply it with local state first.

resource "aws_s3_bucket" "state" {
  bucket = "cloudlearn-tf-state"

  # A stray `terraform destroy` must never delete the state of every configuration in the bucket.
  lifecycle {
    prevent_destroy = true
  }
}

# Versioning keeps every earlier state, so you can recover from a bad write.
resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  versioning_configuration {
    status = "Enabled"
  }
}

# TODO: encrypt objects by default: an aws_s3_bucket_server_side_encryption_configuration whose
#       rule has an apply_server_side_encryption_by_default block with sse_algorithm = "AES256"

# TODO: block all public access: an aws_s3_bucket_public_access_block with all four settings true
