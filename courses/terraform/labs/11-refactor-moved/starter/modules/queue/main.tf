# A tiny module for the refactored version: one queue per call.

variable "name" {
  description = "Name of the queue"
  type        = string
}

resource "aws_sqs_queue" "this" {
  name = var.name
}

output "url" {
  value = aws_sqs_queue.this.url
}
