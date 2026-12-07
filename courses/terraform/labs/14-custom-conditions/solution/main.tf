# Who are we? Stop before changing anything if the credentials belong to another account.
data "aws_caller_identity" "current" {
  lifecycle {
    postcondition {
      condition     = self.account_id == var.allowed_account_id
      error_message = "These credentials belong to account ${self.account_id}, but this configuration may only change ${var.allowed_account_id}."
    }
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
    precondition {
      condition     = aws_sqs_queue.dlq.message_retention_seconds > var.retention_days * 86400
      error_message = "The dead-letter queue must keep messages longer than ${var.queue_name} does (${var.retention_days} days), or failed messages expire before anyone looks at them."
    }
  }
}

# Monitoring, not a gate: the platform team keeps each service's on-call contact in Parameter
# Store. While it is missing, every plan and apply warns, but nothing is blocked.
check "oncall_contact" {
  data "aws_ssm_parameter" "oncall" {
    name = "/conditions/oncall"
  }

  assert {
    condition     = data.aws_ssm_parameter.oncall.insecure_value != ""
    error_message = "No on-call contact is set for ${var.queue_name}. Set the /conditions/oncall parameter."
  }
}
