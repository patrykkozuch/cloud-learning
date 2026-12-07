# These resources were made by hand, before this team used Terraform. Click "Create hand-made
# resources" first. Then bring them under Terraform's control without recreating or changing
# them: the plan you apply should say "N to import, 0 to add, 0 to change, 0 to destroy".

# 1. The database endpoint parameter: description and tags added to match what is in AWS.
import {
  to = aws_ssm_parameter.db_host
  id = "/legacy/db-host"
}

resource "aws_ssm_parameter" "db_host" {
  name        = "/legacy/db-host"
  description = "Primary database endpoint"
  type        = "String"
  value       = "db.internal:5432"

  tags = {
    team = "data"
  }
}

# 2. The legacy-alerts topic, imported by its ARN. The resource block started in generated.tf:
#    the invalid id, maximum_message_size and signature_version are gone, and so are the
#    default values and the default access policy.
import {
  to = aws_sns_topic.alerts
  id = "arn:aws:sns:us-east-1:000000000000:legacy-alerts"
}

resource "aws_sns_topic" "alerts" {
  name         = "legacy-alerts"
  display_name = "Legacy alerts"

  tags = {
    team = "data"
  }
}

# 3. The two buckets: one import block with for_each.
locals {
  legacy_buckets = {
    reports = "cloudlearn-legacy-reports"
    exports = "cloudlearn-legacy-exports"
  }
}

import {
  for_each = local.legacy_buckets
  to       = aws_s3_bucket.legacy[each.key]
  id       = each.value
}

resource "aws_s3_bucket" "legacy" {
  for_each = local.legacy_buckets
  bucket   = each.value

  tags = {
    team = "data"
  }
}
