# A secure, cataloged data lake for ML training data.
# Complete every TODO, then Init, Apply and Run checks.

locals {
  bucket = "ml-data-lake"

  # Parquet table format, shared by the table and its partitions.
  parquet_input  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
  parquet_output = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"
  parquet_serde  = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
}

# --------------------------------------------------------------------------- storage

resource "aws_kms_key" "data" {
  description             = "Encrypts the ML data lake"
  deletion_window_in_days = 7
  enable_key_rotation     = true
}

resource "aws_kms_alias" "data" {
  name          = "alias/ml-data-lake"
  target_key_id = aws_kms_key.data.key_id
}

resource "aws_s3_bucket" "lake" {
  bucket        = local.bucket
  force_destroy = true
}

resource "aws_s3_bucket_versioning" "lake" {
  bucket = aws_s3_bucket.lake.id

  versioning_configuration {
    # TODO 1: keep every version of every object, so a bad overwrite of training data
    # can be undone.
    status = "Disabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id

  rule {
    # TODO 2: encrypt with the customer managed key above (aws:kms and its ARN) instead of
    # S3 managed keys, and enable S3 Bucket Keys to cut the number of KMS requests.
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

# TODO 3: block every form of public access to the bucket with an
# aws_s3_bucket_public_access_block resource (four settings, all true).

resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id

  # Raw data is read often while new, then rarely: move it to cheaper storage classes.
  rule {
    id     = "tier-raw-data"
    status = "Enabled"

    filter {
      prefix = "raw/"
    }

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    # TODO 4a: after 180 days, move raw data to GLACIER.
  }

  # TODO 4b: add a second rule, for every object (an empty filter {}), that deletes
  # noncurrent versions 30 days after they are replaced (noncurrent_version_expiration).

  depends_on = [aws_s3_bucket_versioning.lake]
}

# --------------------------------------------------------------------------- catalog

resource "aws_glue_catalog_database" "lake" {
  name = "ml_lake"
}

resource "aws_glue_catalog_table" "transactions" {
  name          = "transactions"
  database_name = aws_glue_catalog_database.lake.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    classification = "parquet"
  }

  # TODO 5a: partition the table by a string column named dt (one folder per day), so
  # queries that filter on a date read only that day's files.

  storage_descriptor {
    location = "s3://${aws_s3_bucket.lake.bucket}/curated/transactions/"

    # TODO 5b: declare the Parquet input format, output format and SerDe
    # (input_format, output_format and a ser_de_info block; see the locals above).

    columns {
      name = "transaction_id"
      type = "string"
    }
    columns {
      name = "customer_id"
      type = "string"
    }
    columns {
      name = "amount"
      type = "double"
    }
    # TODO 5c: add merchant_category (string) and is_fraud (int).
  }
}

# TODO 6: register the partition for 2026-12-01 with an aws_glue_partition resource.
# Its storage_descriptor needs the folder s3://ml-data-lake/curated/transactions/dt=2026-12-01/
# and the same Parquet formats and SerDe as the table.

# --------------------------------------------------------------------------- quality

resource "aws_glue_data_quality_ruleset" "transactions" {
  name        = "transactions-quality"
  description = "Gate for the daily training extract"

  # TODO 7: add the rules from the README to this DQDL ruleset.
  ruleset = <<-EOT
    Rules = [
      RowCount > 0
    ]
  EOT

  target_table {
    database_name = aws_glue_catalog_database.lake.name
    table_name    = aws_glue_catalog_table.transactions.name
  }
}

output "bucket_name" {
  value = aws_s3_bucket.lake.bucket
}

output "kms_key_arn" {
  value = aws_kms_key.data.arn
}
