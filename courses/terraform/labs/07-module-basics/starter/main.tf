# The root module calls the queue module once per queue. After adding or changing a module
# block, run `terraform init` again so Terraform can install the module.

module "orders" {
  source = "./modules/queue"

  name = "modbasics-orders"
  tags = { Team = "shop" }
}

# TODO: a second module block, "payments", that creates the queue "modbasics-payments".
#       Payments are retried less: set max_receive_count to 3.
