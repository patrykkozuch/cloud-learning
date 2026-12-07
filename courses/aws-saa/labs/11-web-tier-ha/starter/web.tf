# ---------------------------------------------------------------- servers (done for you, except one TODO)

# The latest Amazon Linux 2023 AMI, looked up from AWS's public SSM parameter.
data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_security_group" "alb" {
  name        = "saa-web-alb"
  description = "Load balancer - HTTP from the internet"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "alb_http" {
  security_group_id = aws_security_group.alb.id
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "alb_to_app" {
  security_group_id            = aws_security_group.alb.id
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
  referenced_security_group_id = aws_security_group.app.id
}

resource "aws_security_group" "app" {
  name        = "saa-web-app"
  description = "Web servers - traffic from the load balancer"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "app_from_alb" {
  security_group_id            = aws_security_group.app.id
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
  referenced_security_group_id = aws_security_group.alb.id
}

resource "aws_launch_template" "web" {
  name          = "saa-web"
  image_id      = data.aws_ssm_parameter.al2023.value
  instance_type = "t3.small"

  network_interfaces {
    associate_public_ip_address = false
    security_groups             = [aws_security_group.app.id]
  }

  # TODO: accept only IMDSv2 (session tokens) for the instance metadata service.

  # The web application is baked into the AMI; user data only starts it.
  user_data = base64encode("#!/bin/bash\nsystemctl start shop-web\n")
}

# ---------------------------------------------------------------- 1. load balancer

# TODO: aws_lb "web" - an internet-facing Application Load Balancer named "saa-web" in both
#       public subnets, with the alb security group.

# TODO: aws_lb_target_group "web" named "saa-web" - HTTP on port 8080, health checks on /health,
#       and a 30-second deregistration delay (requests never take longer).

# TODO: aws_lb_listener "http" - port 80, forwarding to the target group.

# ---------------------------------------------------------------- 2. Auto Scaling group

resource "aws_autoscaling_group" "web" {
  name                = "saa-web"
  min_size            = 1
  max_size            = 2
  vpc_zone_identifier = [aws_subnet.app["a"].id]

  launch_template {
    id      = aws_launch_template.web.id
    version = aws_launch_template.web.latest_version
  }

  # TODO: both AZs, at least 2 and up to 6 instances, registered with the target group, and
  #       replaced when they fail the load balancer's health check (120-second grace period).
}

# ---------------------------------------------------------------- 3. scaling policy

# TODO: aws_autoscaling_policy - target tracking that keeps the group's average CPU at 50%.
