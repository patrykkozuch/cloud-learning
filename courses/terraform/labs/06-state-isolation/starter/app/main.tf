# The app: changes often, so it has its own folder and state. It cannot reference resources in
# the network folder; it reads the network's outputs from the network's state instead.

# TODO: a terraform_remote_state data source named "network" that reads the network's local
#       state file:
#         backend = "local"
#         config  = { path = "../network/terraform.tfstate" }

locals {
  # TODO: replace the empty strings with the network's outputs, for example
  #       data.terraform_remote_state.network.outputs.vpc_id
  vpc_id   = ""
  vpc_cidr = ""
}

resource "aws_security_group" "app" {
  # terraform.workspace is the current CLI workspace: "default" until you create another.
  name   = "isolation-app-${terraform.workspace}"
  vpc_id = local.vpc_id

  ingress {
    from_port   = 8080
    to_port     = 8080
    protocol    = "tcp"
    cidr_blocks = [local.vpc_cidr]
  }
}

output "security_group_id" {
  value = aws_security_group.app.id
}
