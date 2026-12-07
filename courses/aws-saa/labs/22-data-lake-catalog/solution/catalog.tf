# The Data Catalog: a database, a crawler for the raw zone, a defined table for the
# curated zone.

resource "aws_glue_catalog_database" "sales" {
  name        = "saa_sales"
  description = "Web shop orders: raw exports and curated Parquet"

  # Lake Formation's default permissions apply to databases created after the settings
  # change, so create the database after them.
  depends_on = [aws_lakeformation_data_lake_settings.this]
}

# --- Raw zone: discovered by a crawler -----------------------------------------------

resource "aws_iam_role" "crawler" {
  name = "saa-glue-crawler"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "glue.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

# What every crawler needs: the Data Catalog, CloudWatch Logs, and network interfaces for
# sources inside a VPC. It grants no access to the lake bucket.
resource "aws_iam_role_policy_attachment" "crawler_service" {
  role       = aws_iam_role.crawler.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole"
}

# What this crawler needs: read the raw order exports, and nothing else in the bucket.
resource "aws_iam_role_policy" "crawler_raw_orders" {
  name = "read-raw-orders"
  role = aws_iam_role.crawler.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadRawOrders"
        Effect   = "Allow"
        Action   = "s3:GetObject"
        Resource = "${aws_s3_bucket.lake.arn}/raw/orders/*"
      },
      {
        Sid       = "ListRawOrders"
        Effect    = "Allow"
        Action    = "s3:ListBucket"
        Resource  = aws_s3_bucket.lake.arn
        Condition = { StringLike = { "s3:prefix" = ["raw/orders", "raw/orders/*"] } }
      },
    ]
  })
}

resource "aws_glue_crawler" "raw_orders" {
  name          = "saa-raw-orders"
  role          = aws_iam_role.crawler.arn
  database_name = aws_glue_catalog_database.sales.name
  table_prefix  = "raw_"
  schedule      = "cron(0 2 * * ? *)" # 02:00 UTC every day

  s3_target {
    path = "s3://${aws_s3_bucket.lake.bucket}/raw/orders/"
  }

  # Each run reads only the folders added since the last run, not every file again.
  recrawl_policy {
    recrawl_behavior = "CRAWL_NEW_FOLDERS_ONLY"
  }

  # Incremental crawls require the crawler to log schema changes instead of applying them.
  schema_change_policy {
    update_behavior = "LOG"
    delete_behavior = "LOG"
  }
}

# --- Curated zone: a table you define, with partition projection -------------------

resource "aws_glue_catalog_table" "orders" {
  name          = "orders"
  database_name = aws_glue_catalog_database.sales.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    classification = "parquet"

    # Athena calculates the partitions from these settings instead of looking them up in
    # the catalog, so each new day's folder is queryable as soon as the ETL job writes it:
    # no crawler run, no MSCK REPAIR TABLE, no ALTER TABLE ADD PARTITION.
    "projection.enabled"           = "true"
    "projection.order_date.type"   = "date"
    "projection.order_date.range"  = "2024-01-01,NOW"
    "projection.order_date.format" = "yyyy-MM-dd"
    "storage.location.template"    = "s3://${aws_s3_bucket.lake.bucket}/curated/orders/order_date=$${order_date}/"
  }

  # The partition column is not one of the columns below: its value comes from the path.
  partition_keys {
    name = "order_date"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.lake.bucket}/curated/orders/"
    input_format  = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat"

    ser_de_info {
      serialization_library = "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
    }

    columns {
      name = "order_id"
      type = "string"
    }

    columns {
      name = "customer_email"
      type = "string"
    }

    columns {
      name = "country"
      type = "string"
    }

    columns {
      name = "total"
      type = "decimal(10,2)"
    }

    columns {
      name = "order_ts"
      type = "timestamp"
    }
  }
}
