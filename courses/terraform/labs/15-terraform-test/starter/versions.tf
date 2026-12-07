# A reusable module declares the providers it needs, but has no provider blocks: the caller, or
# the test file, configures them.
terraform {
  required_version = ">= 1.7"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}
