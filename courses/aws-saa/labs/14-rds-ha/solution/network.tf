# The order service's network, already in place: public subnets for the load balancer,
# app subnets for the application servers and data subnets for the database, in two AZs.

locals {
  azs = {
    a = "us-east-1a"
    b = "us-east-1b"
  }
  public_cidrs = { a = "10.80.0.0/24", b = "10.80.1.0/24" }
  app_cidrs    = { a = "10.80.10.0/24", b = "10.80.11.0/24" }
  data_cidrs   = { a = "10.80.20.0/24", b = "10.80.21.0/24" }
}

resource "aws_vpc" "orders" {
  cidr_block           = "10.80.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "saa-orders"
  }
}

resource "aws_internet_gateway" "orders" {
  vpc_id = aws_vpc.orders.id

  tags = {
    Name = "saa-orders"
  }
}

resource "aws_subnet" "public" {
  for_each          = local.azs
  vpc_id            = aws_vpc.orders.id
  cidr_block        = local.public_cidrs[each.key]
  availability_zone = each.value

  tags = {
    Name = "saa-orders-public-${each.key}"
    Tier = "public"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.orders.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.orders.id
  }

  tags = {
    Name = "saa-orders-public"
  }
}

resource "aws_route_table_association" "public" {
  for_each       = aws_subnet.public
  subnet_id      = each.value.id
  route_table_id = aws_route_table.public.id
}

resource "aws_subnet" "app" {
  for_each          = local.azs
  vpc_id            = aws_vpc.orders.id
  cidr_block        = local.app_cidrs[each.key]
  availability_zone = each.value

  tags = {
    Name = "saa-orders-app-${each.key}"
    Tier = "app"
  }
}

resource "aws_subnet" "data" {
  for_each          = local.azs
  vpc_id            = aws_vpc.orders.id
  cidr_block        = local.data_cidrs[each.key]
  availability_zone = each.value

  tags = {
    Name = "saa-orders-data-${each.key}"
    Tier = "data"
  }
}

# The application servers run with this security group.
resource "aws_security_group" "app" {
  name        = "saa-orders-app"
  description = "Order service application servers"
  vpc_id      = aws_vpc.orders.id
}

# RDS places the database (and its standby) in these subnets: one per AZ, no internet route.
resource "aws_db_subnet_group" "orders" {
  name        = "saa-orders-db"
  description = "Data subnets for the order database"
  subnet_ids  = [for subnet in aws_subnet.data : subnet.id]
}
