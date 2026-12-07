---
title: From one server to a load-balanced cluster
minutes: 25
objectives:
  - Deploy a web server with user data and a security group
  - Make the configuration configurable with a variable and an output
  - Grow it into an Auto Scaling group behind an Application Load Balancer
  - Look up existing infrastructure with data sources
key_points:
  - "`user_data` runs a script on first boot; set `user_data_replace_on_change = true` so a changed script replaces the instance"
  - Terraform's `aws_security_group` removes AWS's default allow-all egress rule — declare egress yourself when you need it
  - Data sources such as `aws_vpc` and `aws_subnets` look up infrastructure Terraform does not manage, like the default VPC
  - A launch template describes each server; an Auto Scaling group runs between min and max copies across subnets and replaces unhealthy ones
  - "An ALB needs a listener (port and protocol), a target group (where to send traffic, with health checks) and listener rules; the ASG registers its instances in the target group"
pretest: [tf-cluster-default-vpc, tf-cluster-asg-tg]
labs: [web-cluster]
---

This lesson walks through a classic first project: start with a single web server, then turn
it into a cluster that survives the loss of a server and spreads traffic with a load balancer.
Each step adds one idea. Read the code closely — you will build the load-balancer half yourself
in the lab.

```mermaid
flowchart LR
  users((Users)) -->|HTTP :80| alb[Application Load Balancer]
  alb --> listener[Listener :80 + rules]
  listener --> tg[Target group :8080<br/>health checks]
  tg --> i1[Instance AZ a]
  tg --> i2[Instance AZ b]
  asg[Auto Scaling group<br/>min 2, max 10] -. launches from template .-> i1 & i2
```

## Step 1: one server

```hcl
data "aws_ami" "ubuntu" {
  most_recent = true
  owners      = ["099720109477"] # Canonical's AWS account

  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_instance" "web" {
  ami           = data.aws_ami.ubuntu.id
  instance_type = "t3.micro"

  tags = {
    Name = "web"
  }
}
```

AMI IDs differ between regions and change with every image release, so the `aws_ami` data source
finds the newest Ubuntu image instead of hard-coding an ID. `terraform apply` launches the
instance; change the `Name` tag and apply again, and the plan shows an in-place update (`~`).

## Step 2: a web server

An instance that serves something needs a start-up script and a firewall rule:

```hcl
resource "aws_security_group" "web" {
  name = "web-instance"

  ingress {
    from_port   = 8080
    to_port     = 8080
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "web" {
  ami                         = data.aws_ami.ubuntu.id
  instance_type               = "t3.micro"
  vpc_security_group_ids      = [aws_security_group.web.id]
  user_data_replace_on_change = true

  user_data = <<-EOT
    #!/bin/bash
    mkdir -p /srv/www && cd /srv/www
    echo "Hello from Terraform" > index.html
    nohup python3 -m http.server 8080 &
  EOT

  tags = {
    Name = "web"
  }
}
```

- `user_data` runs once, on the first boot. Changing it does nothing to a running instance
  unless `user_data_replace_on_change = true`, which makes Terraform replace the instance.
- `<<-EOT ... EOT` is a **heredoc**, a multi-line string; the `-` strips the common indentation.
- The server listens on 8080 because ports below 1024 need root privileges.
- `aws_security_group.web.id` is a reference, so Terraform creates the security group first.

:::warning Egress rules
AWS gives every new security group an "allow all outbound" rule, but Terraform's
`aws_security_group` **removes** it, so you control egress explicitly. Add an `egress` block
when instances need outbound access — to install packages, for example.
:::

```question
id: tf-cluster-user-data
prompt: You edit the `user_data` script of an `aws_instance` that is already running and apply. The resource does not set `user_data_replace_on_change`. What happens?
choices:
  - text: The new script is stored on the instance but does not run, because user data runs only on the first boot
    correct: true
  - text: The new script runs immediately on the running instance
    why: Cloud-init runs user data at first boot; it does not re-run on changes.
  - text: Terraform always replaces the instance when user data changes
    why: That happens only with `user_data_replace_on_change = true`.
  - text: The apply fails because user data cannot be changed
explanation: "With `user_data_replace_on_change = true`, the plan shows `-/+` and the new instance boots with the new script — the immutable way to roll out a change."
```

## Step 3: configurable

Hard-coded values become **input variables**, and values you want to see after apply become
**outputs**:

```hcl
variable "server_port" {
  description = "Port the web servers listen on"
  type        = number
  default     = 8080
}

output "public_ip" {
  description = "Public IP address of the web server"
  value       = aws_instance.web.public_ip
}
```

Replace both `8080`s with `var.server_port`, inside the heredoc as `${var.server_port}`. Set a
different value with `terraform apply -var server_port=9090` or in a `terraform.tfvars` file.
After apply, `terraform output public_ip` prints the address; `curl http://<ip>:8080` says hello.

## Step 4: a cluster

One server is a single point of failure. An **Auto Scaling group (ASG)** runs several identical
servers across Availability Zones, replaces unhealthy ones and can grow with load. Each server is
described by a **launch template**. The start-up script moves into a **local value** so it can be
reused:

```hcl
locals {
  user_data = <<-EOT
    #!/bin/bash
    mkdir -p /srv/www && cd /srv/www
    echo "Hello from $(hostname)" > index.html
    nohup python3 -m http.server ${var.server_port} &
  EOT
}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }
}

resource "aws_launch_template" "web" {
  name_prefix            = "web-"
  image_id               = data.aws_ami.ubuntu.id
  instance_type          = "t3.micro"
  vpc_security_group_ids = [aws_security_group.web.id]
  user_data              = base64encode(local.user_data) # launch templates expect base64
}

resource "aws_autoscaling_group" "web" {
  name_prefix         = "web-"
  min_size            = 2
  max_size            = 10
  vpc_zone_identifier = data.aws_subnets.default.ids
  target_group_arns   = [aws_lb_target_group.web.arn]
  health_check_type   = "ELB"

  launch_template {
    id      = aws_launch_template.web.id
    version = aws_launch_template.web.latest_version
  }

  tag {
    key                 = "Name"
    value               = "web"
    propagate_at_launch = true
  }
}
```

The two **data sources** look up the account's default VPC and its subnets — infrastructure
Terraform does not manage but needs to know about. `vpc_zone_identifier` spreads instances over
those subnets, and therefore over several Availability Zones.

:::note Launch configurations
Older examples use `aws_launch_configuration`. AWS has deprecated launch configurations in
favour of launch templates, which support versioning and newer instance features.
:::

## Step 5: a load balancer

Users need one address, not a list of servers. An **Application Load Balancer (ALB)** provides
it. It takes four resources, plus a security group:

```hcl
resource "aws_lb" "web" {
  name               = "web"
  load_balancer_type = "application"
  subnets            = data.aws_subnets.default.ids
  security_groups    = [aws_security_group.alb.id]
}

resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.web.arn
  port              = 80
  protocol          = "HTTP"

  default_action { # anything no rule matches gets a 404
    type = "fixed-response"

    fixed_response {
      content_type = "text/plain"
      message_body = "404: page not found"
      status_code  = 404
    }
  }
}

resource "aws_lb_target_group" "web" {
  name     = "web"
  port     = var.server_port
  protocol = "HTTP"
  vpc_id   = data.aws_vpc.default.id

  health_check {
    path    = "/"
    matcher = "200"
  }
}

resource "aws_lb_listener_rule" "web" {
  listener_arn = aws_lb_listener.http.arn
  priority     = 100

  condition {
    path_pattern {
      values = ["*"]
    }
  }

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.web.arn
  }
}

output "alb_dns_name" {
  value = aws_lb.web.dns_name
}
```

- The **listener** accepts traffic on port 80.
- The **target group** knows where to send it — port 8080 on registered instances — and health
  checks each instance. With `health_check_type = "ELB"`, the ASG replaces instances that fail
  the ALB's health check, not only those whose VM has died.
- The **listener rule** forwards every path to the target group.
- The ASG's `target_group_arns` registers each instance it launches.

The ALB's security group must allow inbound port 80 from anywhere and outbound traffic to the
instances. Ideally the instances then accept port 8080 **only from the ALB's security group**,
not from the whole internet.

```question
id: tf-cluster-tg-role
prompt: In this design, which resource decides which instances receive traffic and checks whether they are healthy?
choices:
  - text: "`aws_lb_target_group`"
    correct: true
  - text: "`aws_lb_listener`"
    why: The listener accepts connections on a port and hands them to rules and actions.
  - text: "`aws_launch_template`"
    why: The launch template describes how to launch an instance; it knows nothing about traffic.
  - text: "`aws_lb`"
    why: The load balancer itself has no health checks; target groups do.
explanation: The ASG registers instances in the target group, and the target group's health checks decide which ones get traffic.
```

## Step 6: clean up

`terraform destroy` removes everything in reverse dependency order — listener rule before
target group, ASG before launch template. In a real AWS account, do it as soon as you are done
experimenting: load balancers cost money every hour they exist.

```card
id: c-wf-alb-pieces
front: Which resources make up an ALB in front of an Auto Scaling group?
back: "`aws_lb`, `aws_lb_listener` (port and default action), `aws_lb_target_group` (port and health check), `aws_lb_listener_rule` (forward to the target group), security groups, and `target_group_arns` on the `aws_autoscaling_group`."
```

```reflect
id: r-wf-cluster
prompt: Why does the load-balanced cluster survive the loss of a server when the single instance does not? Name every component that plays a part.
answer: The ASG runs at least two instances in different Availability Zones and launches a replacement when one fails. The target group's health checks stop sending traffic to a failing instance, and, with `health_check_type = "ELB"`, tell the ASG to replace it. Users only know the ALB's DNS name, so nothing changes for them while instances come and go.
```
