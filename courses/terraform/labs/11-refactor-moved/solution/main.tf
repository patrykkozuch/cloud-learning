# Version 2: the queues come from a module, everything loops over the services by name, and
# the legacy bucket has moved to the reporting team's configuration.

# Records when version 1 was deployed. The checks use it as evidence: leave it alone.
resource "time_static" "deployed" {}

locals {
  services = toset(["orders", "payments"])
}

module "queue" {
  source   = "./modules/queue"
  for_each = local.services

  name = "refactor-${each.key}"
}

# Publishes each queue's URL for the services that use it.
resource "aws_ssm_parameter" "url" {
  for_each = local.services

  name  = "/refactor/${each.key}/queue-url"
  type  = "String"
  value = module.queue[each.key].url
}
