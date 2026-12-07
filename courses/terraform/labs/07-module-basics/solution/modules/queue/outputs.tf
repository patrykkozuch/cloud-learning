# The module's outputs: the only values a caller can read, as module.<NAME>.<OUTPUT>.

output "url" {
  description = "URL of the queue, for producers and consumers"
  value       = aws_sqs_queue.main.url
}

output "arn" {
  description = "ARN of the queue, for IAM policies"
  value       = aws_sqs_queue.main.arn
}

output "dlq_arn" {
  description = "ARN of the dead-letter queue, for alarms and redrives"
  value       = aws_sqs_queue.dlq.arn
}
