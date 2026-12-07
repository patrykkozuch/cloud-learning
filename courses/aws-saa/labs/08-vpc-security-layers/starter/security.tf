# ---------------------------------------------------------------- 1. security groups

# Load balancer: HTTPS from the internet, and only to the app servers (done for you).
resource "aws_security_group" "alb" {
  name        = "saa-alb"
  description = "Load balancer - HTTPS from the internet"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_ingress_rule" "alb_https" {
  security_group_id = aws_security_group.alb.id
  description       = "HTTPS from anywhere"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "alb_to_app" {
  security_group_id            = aws_security_group.alb.id
  description                  = "To the app servers"
  ip_protocol                  = "tcp"
  from_port                    = 8080
  to_port                      = 8080
  referenced_security_group_id = aws_security_group.app.id
}

# App servers.
resource "aws_security_group" "app" {
  name        = "saa-app"
  description = "App servers - traffic from the load balancer"
  vpc_id      = aws_vpc.main.id
}

# TODO: port 8080 from the load balancer's security group (not from a CIDR block).

# Added during an incident last year, "temporarily".
resource "aws_vpc_security_group_ingress_rule" "app_ssh" {
  security_group_id = aws_security_group.app.id
  description       = "SSH for debugging"
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
  cidr_ipv4         = "0.0.0.0/0"
}

resource "aws_vpc_security_group_egress_rule" "app_to_db" {
  security_group_id            = aws_security_group.app.id
  description                  = "To the database"
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  referenced_security_group_id = aws_security_group.db.id
}

resource "aws_vpc_security_group_egress_rule" "app_https_out" {
  security_group_id = aws_security_group.app.id
  description       = "HTTPS to AWS APIs and package mirrors"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

# Database.
resource "aws_security_group" "db" {
  name        = "saa-db"
  description = "Database - PostgreSQL from the app servers"
  vpc_id      = aws_vpc.main.id
}

# TODO: PostgreSQL (5432) from the app servers only.

# Copied from the AWS default security group settings. Does a database need it?
resource "aws_vpc_security_group_egress_rule" "db_all_out" {
  security_group_id = aws_security_group.db.id
  description       = "All outbound traffic"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

# ---------------------------------------------------------------- 2. network ACL for the data tier

# A custom NACL denies everything until you add rules. Remember: it is stateless.
resource "aws_network_acl" "data" {
  vpc_id     = aws_vpc.main.id
  subnet_ids = [for subnet in aws_subnet.data : subnet.id]

  # TODO: ingress rules for PostgreSQL from each app subnet (local.app_cidrs).
  # TODO: egress rules for the replies, to each app subnet.

  tags = {
    Name = "saa-data"
  }
}

# ---------------------------------------------------------------- 3. flow logs

resource "aws_s3_bucket" "flow_logs" {
  bucket = "saa-vpc-flow-logs"

  # Lab only: lets Destroy delete the bucket even if it still holds logs.
  force_destroy = true
}

# TODO: a flow log for the whole VPC that records accepted and rejected traffic into the bucket.
