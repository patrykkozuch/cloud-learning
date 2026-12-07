output "topic_arn" {
  value = aws_sns_topic.this.arn
}

output "queue_url" {
  value = aws_sqs_queue.this.url
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.url
}
