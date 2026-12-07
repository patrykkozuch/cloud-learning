# An order topic that fans out to queues: SNS copies every message published to the topic into
# each subscribed queue.

# Data sources read information; this one calls the STS API to learn who you are.
data "aws_caller_identity" "current" {}

resource "aws_sns_topic" "orders" {
  name = "fanout-orders"
}

# --------------------------------------------------------------------------- billing

resource "aws_sqs_queue" "billing" {
  name = "fanout-billing"
}

# This data source calls no API: it turns HCL into IAM policy JSON. The policy lets the orders
# topic, and only that topic, send messages to the queue.
data "aws_iam_policy_document" "billing" {
  statement {
    sid       = "AllowOrdersTopic"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.billing.arn]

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

resource "aws_sqs_queue_policy" "billing" {
  queue_url = aws_sqs_queue.billing.id
  policy    = data.aws_iam_policy_document.billing.json
}

resource "aws_sns_topic_subscription" "billing" {
  topic_arn            = aws_sns_topic.orders.arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.billing.arn
  raw_message_delivery = true # deliver the message as published, without the SNS envelope
}

# --------------------------------------------------------------------------- shipping

resource "aws_sqs_queue" "shipping" {
  name = "fanout-shipping"
}

data "aws_iam_policy_document" "shipping" {
  statement {
    sid       = "AllowOrdersTopic"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.shipping.arn]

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

resource "aws_sqs_queue_policy" "shipping" {
  queue_url = aws_sqs_queue.shipping.id
  policy    = data.aws_iam_policy_document.shipping.json
}

resource "aws_sns_topic_subscription" "shipping" {
  topic_arn            = aws_sns_topic.orders.arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.shipping.arn
  raw_message_delivery = true
}
