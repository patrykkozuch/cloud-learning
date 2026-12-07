# A queue with a dead-letter queue (DLQ). A message that fails processing max_receive_count
# times moves to the DLQ, so it stops blocking the queue and someone can inspect it.

locals {
  # Merged into both queues' tags. Locals are private to the module: callers can't change them.
  common_tags = merge(var.tags, { Module = "queue" })
}

resource "aws_sqs_queue" "dlq" {
  name                      = "${var.name}-dlq"
  message_retention_seconds = 1209600 # 14 days, the maximum: time to investigate
  tags                      = local.common_tags
}

resource "aws_sqs_queue" "main" {
  name = var.name
  tags = local.common_tags

  # TODO: send failed messages to the DLQ. redrive_policy is a JSON string:
  #   redrive_policy = jsonencode({
  #     deadLetterTargetArn = <the DLQ's ARN>
  #     maxReceiveCount     = <the max_receive_count variable>
  #   })
}
