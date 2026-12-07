# Any number of queues from one block of code.

resource "aws_sqs_queue" "this" {
  # TODO: one instance per entry in var.queues

  name = "loops-${each.key}"

  # TODO: keep messages for the queue's retention_days. SQS counts in seconds: days * 86400.
}

# TODO: dead-letter queues, only for the queues with dead_letter = true: an aws_sqs_queue "dlq"
#       whose for_each filters var.queues with an `if` clause. Name each "loops-<key>-dlq" and
#       keep its messages for 14 days (1209600 seconds).

# Connect each queue to its DLQ. Looping over the DLQs themselves gives exactly the right keys.
resource "aws_sqs_queue_redrive_policy" "this" {
  for_each = aws_sqs_queue.dlq

  queue_url = aws_sqs_queue.this[each.key].id
  redrive_policy = jsonencode({
    deadLetterTargetArn = each.value.arn
    maxReceiveCount     = 5
  })
}
