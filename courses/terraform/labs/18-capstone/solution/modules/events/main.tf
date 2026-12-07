locals {
  prefix = "${var.name}-${var.environment}"
  tags = {
    environment = var.environment
  }
  # Production keeps unprocessed messages for a week, staging for a day.
  retention_seconds = var.environment == "prod" ? 604800 : 86400
}

resource "aws_sns_topic" "this" {
  name = local.prefix
  tags = local.tags
}

resource "aws_sqs_queue" "dlq" {
  name                      = "${local.prefix}-dlq"
  message_retention_seconds = 1209600 # 14 days: longer than the queue keeps messages
  tags                      = local.tags
}

resource "aws_sqs_queue" "this" {
  name                      = local.prefix
  message_retention_seconds = local.retention_seconds
  tags                      = local.tags

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

data "aws_iam_policy_document" "queue" {
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.this.arn]

    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }

    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_sns_topic.this.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "this" {
  queue_url = aws_sqs_queue.this.id
  policy    = data.aws_iam_policy_document.queue.json
}

resource "aws_sns_topic_subscription" "queue" {
  topic_arn            = aws_sns_topic.this.arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.this.arn
  raw_message_delivery = true
}

# No resource publishes a message, so an escape hatch announces each new release. It runs again
# whenever var.release changes. depends_on: the queue must be subscribed and allowed to receive
# before the announcement goes out, or nobody hears it.
resource "terraform_data" "announce" {
  triggers_replace = var.release

  provisioner "local-exec" {
    command = "aws sns publish --topic-arn \"$TOPIC_ARN\" --message \"release $RELEASE\""
    environment = {
      TOPIC_ARN = aws_sns_topic.this.arn
      RELEASE   = var.release
    }
  }

  depends_on = [aws_sns_topic_subscription.queue, aws_sqs_queue_policy.this]
}
