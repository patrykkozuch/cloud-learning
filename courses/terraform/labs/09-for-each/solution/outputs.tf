output "queue_urls" {
  value = { for name, queue in aws_sqs_queue.this : name => queue.url }
}

output "dead_letter_queues" {
  value = [for queue in aws_sqs_queue.dlq : queue.name]
}
