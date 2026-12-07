# The module's outputs: the only values a caller can read, as module.<NAME>.<OUTPUT>.

output "url" {
  description = "URL of the queue, for producers and consumers"
  value       = aws_sqs_queue.main.url
}

output "arn" {
  description = "ARN of the queue, for IAM policies"
  value       = aws_sqs_queue.main.arn
}

# TODO: an output "dlq_arn" with the dead-letter queue's ARN
