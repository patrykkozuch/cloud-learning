output "topic_arns" {
  description = "Topic ARN per environment"
  value       = { for env, events in module.events : env => events.topic_arn }
}

output "queue_urls" {
  description = "Queue URL per environment"
  value       = { for env, events in module.events : env => events.queue_url }
}

output "release" {
  description = "The release that was last announced"
  value       = var.release
}
