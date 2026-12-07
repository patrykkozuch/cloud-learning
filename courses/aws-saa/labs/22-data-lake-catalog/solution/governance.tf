# Lake Formation: who administers the lake and who may use which part of it.

# The identity running Terraform, as a role ARN rather than a temporary session ARN.
data "aws_iam_session_context" "current" {
  arn = data.aws_caller_identity.current.arn
}

resource "aws_lakeformation_data_lake_settings" "this" {
  # Keep the identity running Terraform an administrator too: only administrators (and
  # principals holding grantable permissions) can grant the permissions below.
  admins = [aws_iam_role.lake_admin.arn, data.aws_iam_session_context.current.issuer_arn]

  # No create_database_default_permissions or create_table_default_permissions blocks.
  # Leaving them out clears the defaults that give IAM_ALLOWED_PRINCIPALS full access to
  # every new database and table, so Lake Formation permissions alone decide who can use
  # them.
}

# Lake Formation vends temporary credentials for this location to the analytics services
# that query it, so analysts don't need S3 permissions of their own.
resource "aws_lakeformation_resource" "lake" {
  arn = aws_s3_bucket.lake.arn
}

# The crawler may create and update tables in the sales database...
resource "aws_lakeformation_permissions" "crawler_database" {
  principal   = aws_iam_role.crawler.arn
  permissions = ["CREATE_TABLE", "ALTER", "DESCRIBE"]

  database {
    name = aws_glue_catalog_database.sales.name
  }
}

# ...whose data lives in the registered lake location.
resource "aws_lakeformation_permissions" "crawler_location" {
  principal   = aws_iam_role.crawler.arn
  permissions = ["DATA_LOCATION_ACCESS"]

  data_location {
    arn = aws_lakeformation_resource.lake.arn
  }

  depends_on = [aws_lakeformation_data_lake_settings.this]
}

# Analysts can find the sales database. Table and column permissions come next: see
# Explore in the README.
resource "aws_lakeformation_permissions" "analysts_database" {
  principal   = aws_iam_role.analysts.arn
  permissions = ["DESCRIBE"]

  database {
    name = aws_glue_catalog_database.sales.name
  }
}
