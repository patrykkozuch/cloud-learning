variable "environment" {
  description = "Deployment environment: dev or prod"
  type        = string

  validation {
    condition     = contains(["dev", "prod"], var.environment)
    error_message = "The environment must be dev or prod."
  }
}

variable "ingress_rules" {
  description = "Inbound TCP rules, keyed by a short name"
  type = map(object({
    port        = number
    cidr_blocks = list(string)
  }))
}
