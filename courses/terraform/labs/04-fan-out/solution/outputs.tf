output "topic_arn" {
  value = aws_sns_topic.orders.arn
}

output "queue_urls" {
  value = {
    billing  = aws_sqs_queue.billing.url
    shipping = aws_sqs_queue.shipping.url
  }
}

output "account_id" {
  value = data.aws_caller_identity.current.account_id
}
