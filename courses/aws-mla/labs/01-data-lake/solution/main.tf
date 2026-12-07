# A secure, cataloged data lake for ML training data.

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
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.data.arn
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket = aws_s3_bucket.lake.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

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

    transition {
      days          = 180
      storage_class = "GLACIER"
    }
  }

  # Versioning keeps every overwrite; delete old versions after a month.
  rule {
    id     = "expire-old-versions"
    status = "Enabled"

    filter {}

    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }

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

  partition_keys {
    name = "dt"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.lake.bucket}/curated/transactions/"
    input_format  = local.parquet_input
    output_format = local.parquet_output

    ser_de_info {
      serialization_library = local.parquet_serde
    }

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
    columns {
      name = "merchant_category"
      type = "string"
    }
    columns {
      name = "is_fraud"
      type = "int"
    }
  }
}

resource "aws_glue_partition" "day" {
  database_name    = aws_glue_catalog_database.lake.name
  table_name       = aws_glue_catalog_table.transactions.name
  partition_values = ["2026-12-01"]

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.lake.bucket}/curated/transactions/dt=2026-12-01/"
    input_format  = local.parquet_input
    output_format = local.parquet_output

    ser_de_info {
      serialization_library = local.parquet_serde
    }
  }
}

# --------------------------------------------------------------------------- quality

resource "aws_glue_data_quality_ruleset" "transactions" {
  name        = "transactions-quality"
  description = "Gate for the daily training extract"

  ruleset = <<-EOT
    Rules = [
      RowCount > 0,
      IsComplete "transaction_id",
      IsUnique "transaction_id",
      Completeness "customer_id" > 0.99,
      ColumnValues "amount" >= 0,
      ColumnValues "merchant_category" in ["grocery", "travel", "electronics", "other"]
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
