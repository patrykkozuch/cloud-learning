# Version 1, as it was first written and deployed. Apply it unchanged, then follow the
# instructions to refactor it without replacing anything.

# Records when version 1 was deployed. The checks use it as evidence: leave it alone.
resource "time_static" "deployed" {}

resource "aws_sqs_queue" "q1" {
  name = "refactor-orders"
}

resource "aws_sqs_queue" "q2" {
  name = "refactor-payments"
}

locals {
  services = ["orders", "payments"]
}

# Publishes each queue's URL for the services that use it.
resource "aws_ssm_parameter" "url" {
  count = length(local.services)

  name  = "/refactor/${local.services[count.index]}/queue-url"
  type  = "String"
  value = [aws_sqs_queue.q1.url, aws_sqs_queue.q2.url][count.index]
}

# Old reports. The reporting team will manage this bucket from now on.
resource "aws_s3_bucket" "legacy" {
  bucket = "refactor-legacy-reports"
}
