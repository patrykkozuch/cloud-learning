# Any number of queues from one block of code.

resource "aws_sqs_queue" "this" {
  for_each = var.queues

  name                      = "loops-${each.key}"
  message_retention_seconds = each.value.retention_days * 86400
}

# Dead-letter queues, only for the queues with dead_letter = true.
resource "aws_sqs_queue" "dlq" {
  for_each = { for name, queue in var.queues : name => queue if queue.dead_letter }

  name                      = "loops-${each.key}-dlq"
  message_retention_seconds = 1209600 # 14 days
}

# Connect each queue to its DLQ. Looping over the DLQs themselves gives exactly the right keys.
resource "aws_sqs_queue_redrive_policy" "this" {
  for_each = aws_sqs_queue.dlq

  queue_url = aws_sqs_queue.this[each.key].id
  redrive_policy = jsonencode({
    deadLetterTargetArn = each.value.arn
    maxReceiveCount     = 5
  })
}
