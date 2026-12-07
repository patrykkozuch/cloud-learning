variable "name" {
  description = "Name of the service; every resource name starts with it"
  type        = string
  default     = "orders"
}

variable "environments" {
  description = "Environments to deploy the service to"
  type        = set(string)
  default     = ["staging", "prod"]
}

variable "release" {
  description = "The release being deployed; each new value is announced on every topic"
  type        = string
}
