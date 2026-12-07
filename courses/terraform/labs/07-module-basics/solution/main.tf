# The root module calls the queue module once per queue. After adding or changing a module
# block, run `terraform init` again so Terraform can install the module.

module "orders" {
  source = "./modules/queue"

  name = "modbasics-orders"
  tags = { Team = "shop" }
}

module "payments" {
  source = "./modules/queue"

  name              = "modbasics-payments"
  max_receive_count = 3 # payments are retried less
  tags              = { Team = "payments" }
}
