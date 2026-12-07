# Order events fan out from one SNS topic to a queue per consumer. Each queue has a
# dead-letter queue for messages that keep failing.

locals {
  consumers = toset(["billing", "shipping"])
}

resource "aws_sns_topic" "orders" {
  name = "saa-order-events"
}

resource "aws_sqs_queue" "dlq" {
  for_each = local.consumers

  name                      = "saa-${each.key}-dlq"
  message_retention_seconds = 1209600 # 14 days, the maximum: time to investigate failures
}

resource "aws_sqs_queue" "work" {
  for_each = local.consumers

  name                       = "saa-${each.key}"
  visibility_timeout_seconds = 120 # longer than the slowest message takes to process (90 seconds)
  receive_wait_time_seconds  = 20  # long polling: fewer empty receives, lower cost

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq[each.key].arn
    maxReceiveCount     = 5
  })
}

# Only the order events topic may send messages to the work queues.
data "aws_iam_policy_document" "from_topic" {
  for_each = local.consumers

  statement {
    sid       = "AllowOrderEventsTopic"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.work[each.key].arn]

    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_sns_topic.orders.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "work" {
  for_each = local.consumers

  queue_url = aws_sqs_queue.work[each.key].id
  policy    = data.aws_iam_policy_document.from_topic[each.key].json
}

# Billing needs every order event.
resource "aws_sns_topic_subscription" "billing" {
  topic_arn            = aws_sns_topic.orders.arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.work["billing"].arn
  raw_message_delivery = true
}

# Shipping only needs new orders.
resource "aws_sns_topic_subscription" "shipping" {
  topic_arn            = aws_sns_topic.orders.arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.work["shipping"].arn
  raw_message_delivery = true

  filter_policy = jsonencode({
    event_type = ["order_placed"]
  })
}
