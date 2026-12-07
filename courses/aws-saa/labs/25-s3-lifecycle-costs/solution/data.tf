# The reporting database's data volume. gp3 gives 3,000 IOPS and 125 MB/s at any size, for
# about 20% less per GB than gp2, which gave this 500 GiB volume 1,500 IOPS. Changing the type
# modifies the volume in place, while it stays attached.
resource "aws_ebs_volume" "reports" {
  availability_zone = "us-east-1a"
  size              = 500
  type              = "gp3"
  iops              = 3000
  throughput        = 125

  tags = {
    Name = "saa-orders-reports"
  }
}

# Audit records: written once, read a few times a month, kept for years. Storage dominates the
# cost, so the Standard-IA table class fits.
resource "aws_dynamodb_table" "audit" {
  name         = "saa-orders-audit"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "record_id"
  table_class  = "STANDARD_INFREQUENT_ACCESS"

  attribute {
    name = "record_id"
    type = "S"
  }
}
