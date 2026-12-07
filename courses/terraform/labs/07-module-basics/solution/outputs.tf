output "orders_dlq_arn" {
  value = module.orders.dlq_arn
}

output "queue_urls" {
  value = {
    orders   = module.orders.url
    payments = module.payments.url
  }
}
