# The module's inputs: everything a caller may change.

variable "name" {
  description = "Name of the queue; the dead-letter queue gets the suffix -dlq"
  type        = string
}

variable "max_receive_count" {
  description = "How many times a message may be received before it moves to the dead-letter queue"
  type        = number
  default     = 5
}

variable "tags" {
  description = "Tags for both queues"
  type        = map(string)
  default     = {}
}
