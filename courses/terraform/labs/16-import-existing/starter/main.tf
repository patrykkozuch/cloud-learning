# These resources were made by hand, before this team used Terraform. Click "Create hand-made
# resources" first. Then bring them under Terraform's control without recreating or changing
# them: the plan you apply should say "N to import, 0 to add, 0 to change, 0 to destroy".

# 1. The database endpoint parameter. Its import block is done, but the resource block doesn't
#    match what is in AWS yet. Plan, read what Terraform would change, and fix the resource block.
#    Don't apply until the plan shows only the import.
import {
  to = aws_ssm_parameter.db_host
  id = "/legacy/db-host"
}

resource "aws_ssm_parameter" "db_host" {
  name  = "/legacy/db-host"
  type  = "String"
  value = "db.internal:5432"
}

# 2. The legacy-alerts topic. Each resource type has its own import ID: for aws_sns_topic it is
#    the topic's ARN, not its name. Find it with: aws sns list-topics
# TODO: an import block for aws_sns_topic.alerts. Don't write the resource block yourself: run
#       terraform plan -generate-config-out=generated.tf
#       then tidy up the generated block and move it into this file.

# 3. The two buckets: one import block with for_each.
locals {
  legacy_buckets = {
    reports = "cloudlearn-legacy-reports"
    exports = "cloudlearn-legacy-exports"
  }
}

# TODO: an import block with for_each = local.legacy_buckets, to aws_s3_bucket.legacy[each.key]
# TODO: resource "aws_s3_bucket" "legacy" with the same for_each. Look at the buckets' tags too.
