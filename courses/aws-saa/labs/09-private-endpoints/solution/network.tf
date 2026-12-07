# A private-only VPC: two app subnets, no internet gateway, no NAT gateway (done for you).
locals {
  azs = {
    a = "us-east-1a"
    b = "us-east-1b"
  }

  private_cidrs = { a = "10.40.10.0/24", b = "10.40.11.0/24" }
}

resource "aws_vpc" "main" {
  cidr_block           = "10.40.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "saa-private-endpoints"
  }
}

resource "aws_subnet" "private" {
  for_each = local.azs

  vpc_id            = aws_vpc.main.id
  availability_zone = each.value
  cidr_block        = local.private_cidrs[each.key]

  tags = {
    Name = "saa-private-${each.key}"
    Tier = "app"
  }
}

# One route table per AZ, with nothing but the local route.
resource "aws_route_table" "private" {
  for_each = local.azs

  vpc_id = aws_vpc.main.id

  tags = {
    Name = "saa-private-${each.key}"
  }
}

resource "aws_route_table_association" "private" {
  for_each = local.azs

  subnet_id      = aws_subnet.private[each.key].id
  route_table_id = aws_route_table.private[each.key].id
}
