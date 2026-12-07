variable "queues" {
  description = "Queues to create, keyed by name"
  type = map(object({
    retention_days = optional(number, 4)
    dead_letter    = optional(bool, false)
  }))
}
