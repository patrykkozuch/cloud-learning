output "topic_arn" {
  value = aws_sns_topic.orders.arn
}

# TODO: an output "queue_urls": a map with the keys billing and shipping, and the queues' URLs
#       as values

# TODO: an output "account_id" with the AWS account ID, read from data.aws_caller_identity.current
