variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"

  # TODO: accept only dev, staging and prod
}

variable "queue_name" {
  description = "Name of the queue; the dead-letter queue adds -dlq"
  type        = string
  default     = "conditions-orders"

  # An example: can() turns the error of a failed regex() into false.
  validation {
    condition     = can(regex("^[a-z0-9-]{3,60}$", var.queue_name))
    error_message = "The queue name must be 3 to 60 lowercase letters, digits or hyphens."
  }
}

variable "retention_days" {
  description = "How long the queue keeps messages, in days"
  type        = number
  default     = 4

  # TODO: accept only 1 to 14 days, the range SQS supports
}

variable "consumer_timeout_seconds" {
  description = "The longest a consumer may take to process one message"
  type        = number
  default     = 30
}

variable "visibility_timeout_seconds" {
  description = "How long a received message stays hidden from other consumers"
  type        = number
  default     = 60

  # TODO: the visibility timeout must be at least consumer_timeout_seconds. Otherwise a message
  #       becomes visible again while its first consumer is still working on it.
}

variable "allowed_account_id" {
  description = "The only AWS account this configuration may change"
  type        = string
  default     = "000000000000" # the emulator's account
}
