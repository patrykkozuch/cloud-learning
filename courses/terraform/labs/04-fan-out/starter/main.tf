# An order topic that fans out to queues: SNS copies every message published to the topic into
# each subscribed queue. The billing queue is nearly complete; shipping is yours.

# Data sources read information; this one calls the STS API to learn who you are.
data "aws_caller_identity" "current" {}

resource "aws_sns_topic" "orders" {
  name = "fanout-orders"
}

# --------------------------------------------------------------------------- billing

resource "aws_sqs_queue" "billing" {
  name = "fanout-billing"
}

# This data source calls no API: it turns HCL into IAM policy JSON. The policy must let the
# orders topic, and only that topic, send messages to the queue.
data "aws_iam_policy_document" "billing" {
  statement {
    sid       = "AllowOrdersTopic"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.billing.arn]

    # TODO: a principals block: type "Service", identifiers ["sns.amazonaws.com"]
    # TODO: a condition block: test "ArnEquals", variable "aws:SourceArn", values = the topic's ARN
  }
}

# TODO: an aws_sqs_queue_policy that attaches the document's JSON to the billing queue
#       (queue_url = the queue's id or url, policy = data.aws_iam_policy_document.billing.json)

resource "aws_sns_topic_subscription" "billing" {
  topic_arn            = aws_sns_topic.orders.arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.billing.arn
  raw_message_delivery = true # deliver the message as published, without the SNS envelope
}

# --------------------------------------------------------------------------- shipping

# TODO: a second queue named "fanout-shipping", with its own policy document, queue policy and
#       subscription, following the billing pattern above. (The Loops module shows how to stop
#       repeating yourself.)
