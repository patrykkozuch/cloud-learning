# Who are we? Stop before changing anything if the credentials belong to another account.
data "aws_caller_identity" "current" {
  lifecycle {
    # TODO: a postcondition: self.account_id must equal var.allowed_account_id. Include both
    #       account IDs in the error message.
  }
}

resource "aws_sqs_queue" "dlq" {
  name                      = "${var.queue_name}-dlq"
  message_retention_seconds = 1209600 # 14 days, the maximum
}

resource "aws_sqs_queue" "main" {
  name                       = var.queue_name
  message_retention_seconds  = var.retention_days * 86400
  visibility_timeout_seconds = var.visibility_timeout_seconds

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 5
  })

  tags = {
    Environment = var.environment
  }

  lifecycle {
    # TODO: a precondition: the dead-letter queue must keep messages longer than this queue
    #       does (compare aws_sqs_queue.dlq.message_retention_seconds with this queue's retention).
  }
}

# Monitoring, not a gate: the platform team keeps each service's on-call contact in Parameter
# Store. While it is missing, every plan and apply should warn, but nothing should be blocked.
# TODO: a check block "oncall_contact" with a scoped data source aws_ssm_parameter "oncall" that
#       reads "/conditions/oncall", and an assert that its insecure_value is not empty.
