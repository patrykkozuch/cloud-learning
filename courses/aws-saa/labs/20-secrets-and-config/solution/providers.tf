terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

# Credentials and the emulator endpoint come from environment variables set in the lab
# terminal (AWS_ENDPOINT_URL, AWS_ACCESS_KEY_ID, ...).
provider "aws" {
  region = "us-east-1"

  default_tags {
    tags = {
      Lab = "saa-orders-secrets"
    }
  }
}

# The disaster recovery Region.
provider "aws" {
  alias  = "dr"
  region = "us-west-2"

  default_tags {
    tags = {
      Lab = "saa-orders-secrets"
    }
  }
}
