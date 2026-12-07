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

# The primary Region. Resources use this configuration unless they say otherwise.
provider "aws" {
  region            = "us-east-1"
  s3_use_path_style = true
}

# The disaster recovery Region. Resources opt in with `provider = aws.dr`.
provider "aws" {
  alias             = "dr"
  region            = "us-west-2"
  s3_use_path_style = true
}
