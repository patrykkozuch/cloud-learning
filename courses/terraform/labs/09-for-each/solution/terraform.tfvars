# The queues are data: adding one is a change here, not new code.
queues = {
  orders   = { dead_letter = true }
  invoices = { retention_days = 14, dead_letter = true }
  reports  = { retention_days = 1 }
  refunds  = { retention_days = 7, dead_letter = true }
}
