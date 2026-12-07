# The server half of the cluster, from the lesson. Read it, then finish the two TODOs in the
# Auto Scaling group once the target group exists in alb.tf.

data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

# Data sources look up infrastructure that Terraform does not manage: the default VPC and its subnets.
data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

locals {
  user_data = <<-EOT
    #!/bin/bash
    mkdir -p /srv/www && cd /srv/www
    echo "Hello from $(hostname)" > index.html
    nohup python3 -m http.server ${var.server_port} &
  EOT
}

# The servers accept traffic on server_port, but only from the load balancer's security group.
resource "aws_security_group" "instance" {
  name   = "web-cluster-instance"
  vpc_id = data.aws_vpc.default.id

  ingress {
    from_port       = var.server_port
    to_port         = var.server_port
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
}

resource "aws_launch_template" "web" {
  name_prefix            = "web-cluster-"
  image_id               = data.aws_ami.ubuntu.id
  instance_type          = "t3.micro"
  vpc_security_group_ids = [aws_security_group.instance.id]
  user_data              = base64encode(local.user_data)
}

resource "aws_autoscaling_group" "web" {
  name_prefix         = "web-cluster-"
  min_size            = 2
  max_size            = 4
  vpc_zone_identifier = data.aws_subnets.default.ids

  # TODO: register every instance in the target group from alb.tf (target_group_arns = [...])
  # TODO: replace instances that fail the load balancer's health check (health_check_type)

  launch_template {
    id      = aws_launch_template.web.id
    version = aws_launch_template.web.latest_version
  }

  tag {
    key                 = "Name"
    value               = "web-cluster"
    propagate_at_launch = true
  }
}
