terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

# Credentials and the emulator endpoint come from environment variables set in the lab
# terminal (AWS_ENDPOINT_URL, AWS_ACCESS_KEY_ID, ...). Path-style S3 URLs are needed
# because the emulator is not reachable through per-bucket DNS names.

# The default configuration: used by every resource that doesn't ask for another one.
provider "aws" {
  region            = "us-east-1"
  s3_use_path_style = true
}

# TODO: a second configuration of the aws provider, with the alias "eu", for eu-west-1
