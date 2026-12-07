variable "environment" {
  description = "Deployment environment"
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "The environment must be dev, staging or prod."
  }
}

variable "queue_name" {
  description = "Name of the queue; the dead-letter queue adds -dlq"
  type        = string
  default     = "conditions-orders"

  validation {
    condition     = can(regex("^[a-z0-9-]{3,60}$", var.queue_name))
    error_message = "The queue name must be 3 to 60 lowercase letters, digits or hyphens."
  }
}

variable "retention_days" {
  description = "How long the queue keeps messages, in days"
  type        = number
  default     = 4

  validation {
    condition     = var.retention_days >= 1 && var.retention_days <= 14
    error_message = "SQS keeps messages for 1 to 14 days."
  }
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

  validation {
    condition     = var.visibility_timeout_seconds >= var.consumer_timeout_seconds
    error_message = "The visibility timeout must be at least the consumer timeout, or a slow message is processed twice."
  }
}

variable "allowed_account_id" {
  description = "The only AWS account this configuration may change"
  type        = string
  default     = "000000000000" # the emulator's account
}
