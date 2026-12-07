# The load balancer half: complete the TODOs. Step 5 of the lesson shows every block.

# Users reach the load balancer on port 80; it reaches the servers on any port.
resource "aws_security_group" "alb" {
  name   = "web-cluster-alb"
  vpc_id = data.aws_vpc.default.id

  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_lb" "web" {
  name               = "web-cluster"
  load_balancer_type = "application"

  # TODO: put the load balancer in the default VPC's subnets (a data source in main.tf)
  # TODO: attach the security group above
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.web.arn

  # TODO: listen on port 80 with the HTTP protocol

  # Requests that no listener rule matches get a 404.
  default_action {
    type = "fixed-response"

    fixed_response {
      content_type = "text/plain"
      message_body = "404: page not found"
      status_code  = 404
    }
  }
}

# TODO: a target group named "web-cluster": HTTP to var.server_port in the default VPC,
#       with a health check on the path "/" that expects status 200.

# TODO: a listener rule on the listener above (priority 100) that forwards every path ("*")
#       to the target group.
