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
provider "aws" {
  region            = "us-east-1"
  s3_use_path_style = true

  # Tags every resource that supports tags, so the owner policy passes.
  default_tags {
    tags = {
      owner = "team-web"
    }
  }
}
