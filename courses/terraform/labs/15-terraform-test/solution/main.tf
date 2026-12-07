# The module under test: a queue with an optional dead-letter queue (DLQ).
# Don't change this file. The checks run your tests against deliberately broken copies of it.

variable "name" {
  description = "Name of the queue; the DLQ adds -dlq"
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]{3,40}$", var.name))
    error_message = "The name must be 3 to 40 lowercase letters, digits or hyphens."
  }
}

variable "dead_letter" {
  description = "Create a dead-letter queue for messages that keep failing"
  type        = bool
  default     = true
}

variable "max_receive_count" {
  description = "Receives before a message moves to the DLQ"
  type        = number
  default     = 5

  validation {
    condition     = var.max_receive_count >= 1 && var.max_receive_count <= 20
    error_message = "max_receive_count must be between 1 and 20."
  }
}

resource "aws_sqs_queue" "dlq" {
  count = var.dead_letter ? 1 : 0

  name                      = "${var.name}-dlq"
  message_retention_seconds = 1209600 # 14 days
}

resource "aws_sqs_queue" "this" {
  name = var.name

  redrive_policy = var.dead_letter ? jsonencode({
    deadLetterTargetArn = one(aws_sqs_queue.dlq[*].arn)
    maxReceiveCount     = var.max_receive_count
  }) : null
}

output "url" {
  value = aws_sqs_queue.this.url
}

output "dlq_arn" {
  description = "ARN of the dead-letter queue, or null when there is none"
  value       = one(aws_sqs_queue.dlq[*].arn)
}
