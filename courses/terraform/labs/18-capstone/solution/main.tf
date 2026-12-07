# One copy of the event pipeline per environment.
module "events" {
  source   = "./modules/events"
  for_each = var.environments

  name        = var.name
  environment = each.key
  release     = var.release
}
