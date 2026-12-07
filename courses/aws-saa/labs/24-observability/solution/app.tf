# Existing resources. You don't need to change this file.
#
# The order API (not part of this lab) writes one JSON line per request to the log group
# /saa/orders-api, for example:
#
#   {"level":"INFO","method":"POST","path":"/orders","status":201,"latency_ms":182}
#   {"level":"ERROR","method":"POST","path":"/orders","status":502,"latency_ms":2140,"error":"payment provider timeout"}

# The on-call team's paging tool picks up alerts from this queue.
resource "aws_sqs_queue" "pages" {
  name                    = "saa-oncall-pages"
  sqs_managed_sse_enabled = true
}

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
}
