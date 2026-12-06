module "logs" {
  source = "./modules/private-bucket"
  name   = "challenge-logs"
}

module "assets" {
  source = "./modules/private-bucket"
  name   = "challenge-assets"
}

output "bucket_arns" {
  value = {
    logs   = module.logs.arn
    assets = module.assets.arn
  }
}
