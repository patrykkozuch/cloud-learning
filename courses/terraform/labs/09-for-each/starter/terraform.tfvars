# The queues are data: adding one is a change here, not new code.
queues = {
  orders   = { dead_letter = true }
  invoices = { retention_days = 14, dead_letter = true }
  reports  = { retention_days = 1 }
  # TODO: a fourth queue, refunds, that keeps messages for 7 days and has a dead-letter queue
}
