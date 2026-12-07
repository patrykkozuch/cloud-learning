# Only the setting that is unique to this configuration. The rest comes from backend.hcl:
#   terraform init -backend-config=backend.hcl
terraform {
  backend "s3" {
    key = "bootstrap/terraform.tfstate"
  }
}
