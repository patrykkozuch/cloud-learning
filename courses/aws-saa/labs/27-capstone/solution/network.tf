# Two public subnets for the load balancer and two private subnets for the servers, one of each
# per Availability Zone.
locals {
  azs = {
    a = "us-east-1a"
    b = "us-east-1b"
  }

  public_cidrs = { a = "10.70.0.0/24", b = "10.70.1.0/24" }
  app_cidrs    = { a = "10.70.10.0/24", b = "10.70.11.0/24" }
}

resource "aws_vpc" "main" {
  cidr_block           = "10.70.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "saa-orders"
  }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}

resource "aws_subnet" "public" {
  for_each = local.azs

  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = local.public_cidrs[each.key]

  tags = {
    Name = "saa-orders-public-${each.key}"
  }
}

resource "aws_subnet" "app" {
  for_each = local.azs

  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = local.app_cidrs[each.key]

  tags = {
    Name = "saa-orders-app-${each.key}"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  for_each = aws_subnet.public

  subnet_id      = each.value.id
  route_table_id = aws_route_table.public.id
}

# The servers call AWS APIs through a NAT gateway. A NAT gateway lives in one AZ, so each AZ
# gets its own: losing one AZ doesn't cut the other off, and no traffic crosses AZs.
resource "aws_eip" "nat" {
  for_each = local.azs

  domain = "vpc"

  tags = {
    Name = "saa-orders-nat-${each.key}"
  }
}

resource "aws_nat_gateway" "main" {
  for_each = local.azs

  allocation_id = aws_eip.nat[each.key].id
  subnet_id     = aws_subnet.public[each.key].id

  tags = {
    Name = "saa-orders-nat-${each.key}"
  }

  depends_on = [aws_internet_gateway.main]
}

resource "aws_route_table" "app" {
  for_each = local.azs

  vpc_id = aws_vpc.main.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main[each.key].id
  }

  tags = {
    Name = "saa-orders-app-${each.key}"
  }
}

resource "aws_route_table_association" "app" {
  for_each = aws_subnet.app

  subnet_id      = each.value.id
  route_table_id = aws_route_table.app[each.key].id
}

# Gateway endpoints: private paths to S3 and DynamoDB from the app subnets. They cost nothing,
# and the bytes they carry no longer pass through the NAT gateways, which charge for every GB.
resource "aws_vpc_endpoint" "gateway" {
  for_each = toset(["s3", "dynamodb"])

  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.us-east-1.${each.key}"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [for table in aws_route_table.app : table.id]

  tags = {
    Name = "saa-orders-${each.key}"
  }
}
