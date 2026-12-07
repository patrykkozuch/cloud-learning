# Address plan: one /24 per tier per Availability Zone, keyed by the AZ's letter.
locals {
  azs = {
    a = "us-east-1a"
    b = "us-east-1b"
  }

  public_cidrs = { a = "10.20.0.0/24", b = "10.20.1.0/24" }
  app_cidrs    = { a = "10.20.10.0/24", b = "10.20.11.0/24" }
  data_cidrs   = { a = "10.20.20.0/24", b = "10.20.21.0/24" }
}

resource "aws_vpc" "main" {
  cidr_block           = "10.20.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "saa-three-tier"
  }
}

# ---------------------------------------------------------------- public tier (done for you)

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "saa-three-tier"
  }
}

# One public subnet per AZ: for_each creates aws_subnet.public["a"] and aws_subnet.public["b"].
resource "aws_subnet" "public" {
  for_each = local.azs

  vpc_id                  = aws_vpc.main.id
  availability_zone       = each.value
  cidr_block              = local.public_cidrs[each.key]
  map_public_ip_on_launch = true

  tags = {
    Name = "saa-public-${each.key}"
    Tier = "public"
  }
}

# What makes these subnets public: a default route to the internet gateway.
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = {
    Name = "saa-public"
  }
}

resource "aws_route_table_association" "public" {
  for_each = aws_subnet.public

  subnet_id      = each.value.id
  route_table_id = aws_route_table.public.id
}

# ---------------------------------------------------------------- application tier

# TODO (step 2): app subnets, one per AZ, from local.app_cidrs. No public IPs; tag Tier = "app".

# TODO (step 3): an Elastic IP and a NAT gateway per AZ, each in the public subnet of its AZ.

# TODO (step 4): a route table per AZ that sends 0.0.0.0/0 to the NAT gateway in the same AZ,
#                and associations that attach each app subnet to the route table of its AZ.

# ---------------------------------------------------------------- data tier

# TODO (step 5): data subnets, one per AZ, from local.data_cidrs; tag Tier = "data".
#                One route table with no routes of its own (only the local route), associated
#                with both data subnets.
