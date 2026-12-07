# The network from the previous lab, trimmed down: three tiers in two AZs (done for you).
locals {
  azs = {
    a = "us-east-1a"
    b = "us-east-1b"
  }

  public_cidrs = { a = "10.30.0.0/24", b = "10.30.1.0/24" }
  app_cidrs    = { a = "10.30.10.0/24", b = "10.30.11.0/24" }
  data_cidrs   = { a = "10.30.20.0/24", b = "10.30.21.0/24" }
}

resource "aws_vpc" "main" {
  cidr_block           = "10.30.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "saa-security-layers"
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
    Name = "saa-sec-public-${each.key}"
    Tier = "public"
  }
}

resource "aws_subnet" "app" {
  for_each = local.azs

  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = local.app_cidrs[each.key]

  tags = {
    Name = "saa-sec-app-${each.key}"
    Tier = "app"
  }
}

resource "aws_subnet" "data" {
  for_each = local.azs

  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = local.data_cidrs[each.key]

  tags = {
    Name = "saa-sec-data-${each.key}"
    Tier = "data"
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
