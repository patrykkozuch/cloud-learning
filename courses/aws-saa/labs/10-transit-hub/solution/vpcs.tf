# Three VPCs with two subnets each (done for you). The map key names the VPC everywhere below.
locals {
  vpcs = {
    prod   = "10.50.0.0/16"
    dev    = "10.51.0.0/16"
    shared = "10.52.0.0/16"
  }

  azs = {
    a = "us-east-1a"
    b = "us-east-1b"
  }

  # One subnet per VPC per AZ: keys like "prod-a", "shared-b".
  subnets = {
    for pair in setproduct(keys(local.vpcs), keys(local.azs)) :
    "${pair[0]}-${pair[1]}" => {
      vpc  = pair[0]
      az   = local.azs[pair[1]]
      cidr = cidrsubnet(local.vpcs[pair[0]], 8, pair[1] == "a" ? 1 : 2)
    }
  }
}

resource "aws_vpc" "this" {
  for_each = local.vpcs

  cidr_block = each.value

  tags = {
    Name = "saa-${each.key}"
  }
}

resource "aws_subnet" "this" {
  for_each = local.subnets

  vpc_id            = aws_vpc.this[each.value.vpc].id
  availability_zone = each.value.az
  cidr_block        = each.value.cidr

  tags = {
    Name = "saa-${each.key}"
  }
}

resource "aws_route_table" "this" {
  for_each = local.vpcs

  vpc_id = aws_vpc.this[each.key].id

  tags = {
    Name = "saa-${each.key}"
  }
}

resource "aws_route_table_association" "this" {
  for_each = local.subnets

  subnet_id      = aws_subnet.this[each.key].id
  route_table_id = aws_route_table.this[each.value.vpc].id
}
