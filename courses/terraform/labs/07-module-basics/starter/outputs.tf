output "orders_dlq_arn" {
  value = module.orders.dlq_arn
}

# TODO: an output "queue_urls": a map with the keys orders and payments, whose values are the
#       modules' url outputs
