terraform {
  backend "s3" {
    bucket         = "capstone-tf-state"
    key            = "events/terraform.tfstate"
    region         = "us-east-1"
    encrypt        = true
    use_lockfile   = true
    use_path_style = true
  }
}
