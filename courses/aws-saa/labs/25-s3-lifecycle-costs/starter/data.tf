# The reporting database's data volume, created years ago.
# TODO (step 5): move it to gp3.
resource "aws_ebs_volume" "reports" {
  availability_zone = "us-east-1a"
  size              = 500
  type              = "gp2"

  tags = {
    Name = "saa-orders-reports"
  }
}

# Audit records: written once, read a few times a month, kept for years.
# TODO (step 6): a table class for data that is stored much more than it is read.
resource "aws_dynamodb_table" "audit" {
  name         = "saa-orders-audit"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "record_id"

  attribute {
    name = "record_id"
    type = "S"
  }
}
